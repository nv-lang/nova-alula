"""Single-owner service-call/2 host persistence bridge; no HTTP or secret discovery.

The host supplies authenticated encryption and authority. Public frames contain
only ledger metadata and opaque ciphertext. Receipts are returned only after
fsync. A failed commit poisons the handle: recovery requires reopening it.
"""
from __future__ import annotations
import copy
import hashlib
import hmac
import json
import os
import struct
import threading
import functools
import time
from pathlib import Path
from typing import Protocol

MAX_FRAME = 16 * 1024 * 1024
MAGIC = b'ALSC\x00\x00\x00\x02'

class Rejected(Exception):
    pass

class ProtectedStorage(Protocol):
    # Implemented by the host's key service, NEVER a plaintext/no-op codec.
    authenticated_encryption: bool
    def journal_checksum(self, packet: bytes) -> bytes: ...
    def seal(self, data: bytes, associated_data: bytes) -> bytes: ...
    def open(self, data: bytes, associated_data: bytes) -> bytes: ...


def frame(prefix: bytes, version: int, domains: list[tuple[str, bytes]]) -> bytes:
    parts = [prefix + b'\0', struct.pack('>I', version)]
    for name, data in domains:
        name_bytes = name.encode('ascii')
        if len(data) > MAX_FRAME:
            raise Rejected('byte_cap')
        parts += [struct.pack('>Q', len(name_bytes)), name_bytes,
                  struct.pack('>Q', len(data)), data]
    result = b''.join(parts)
    if len(result) > MAX_FRAME:
        raise Rejected('byte_cap')
    return result


def digest(data: bytes) -> str:
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def call_fingerprint(instance: str, request: str, typed: bytes, binding: str) -> str:
    # typed is the schema-aware Nova codec byte channel, NOT json.dumps(input).
    if len(binding) != 71 or not binding.startswith('sha256:') or any(
            c not in '0123456789abcdef' for c in binding[7:]):
        raise Rejected('binding_identity')
    return digest(frame(b'alula-service-call', 2, [
        ('instance_id', instance.encode('utf-8')), ('request_id', request.encode('utf-8')),
        ('input', typed), ('binding', binding.encode('ascii'))]))


def remote_key(instance: str, request: str) -> str:
    return 'alula-call/2:' + hashlib.sha256(frame(b'alula-remote-call', 2, [
        ('instance_id', instance.encode('utf-8')),
        ('request_id', request.encode('utf-8'))])).hexdigest()


def canonical(data) -> bytes:
    # Administrative ledger only: no f64/config/value codec here.
    return json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


class Store:
    def __init__(self, path: str | Path, protection: ProtectedStorage, authorize,
                 *, now: int, queue_cap: int, replay_ms: int, retention_ms: int,
                 fault=lambda point: None, monotonic=time.monotonic_ns):
        if not getattr(protection, 'authenticated_encryption', False):
            raise Rejected('protected_storage_unavailable')
        if queue_cap < 1 or replay_ms < 1 or retention_ms < replay_ms:
            raise Rejected('lifecycle_configuration')
        self.protection, self.authorize, self.fault = protection, authorize, fault
        self.cap, self.retention_ms = queue_cap, retention_ms
        self.failed = False
        self.mutex = threading.RLock()
        self.monotonic = monotonic
        self.budgets = {}
        self.path = Path(path)
        # Parent is deployment-owned; don't create or relax its permissions.
        self.lock = open(str(self.path) + '.owner', 'a+b')
        self.journal = None
        try:
            if os.name == 'nt':
                import msvcrt
                if self.lock.seek(0, 2) == 0:
                    self.lock.write(b'\0'); self.lock.flush()
                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fresh = not self.path.exists()
            self.journal = open(self.path, 'a+b', buffering=0)
            if fresh and os.name != 'nt':
                # Persist the directory entry before any admitted receipt.
                fd = os.open(self.path.parent, os.O_RDONLY)
                try: os.fsync(fd)
                finally: os.close(fd)
            self.data = {'version': 2, 'highwater': 0, 'instances': {}, 'calls': [], 'engines': {}}
            self._recover()
            self._clock(now)
            tick = self.monotonic()
            self.budgets = {(c['instance'], c['request']): tick + max(0, c['expires_at'] - now) * 1000000
                            for c in self.data['calls']}
            # Claims may have crossed I/O. No default remote replay, even if a
            # policy declaration exists: replay needs host result-recovery proof.
            draft = copy.deepcopy(self.data)
            active = [(c['instance'], c['request']) for c in draft['calls']
                      if c['state'] in ('Dispatching', 'AwaitingResponse')]
            for key in active:
                c = self._find(draft, *key)
                if c['state'] in ('Dispatching', 'AwaitingResponse'):
                    self._unknown(draft, c, 'restart_during_dispatch')
            self._commit(draft)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.journal is not None:
            self.journal.close(); self.journal = None
        if self.lock is not None:
            self.lock.close(); self.lock = None

    def _recover(self):
        self.journal.seek(0)
        good = 0
        while True:
            head = self.journal.read(16)
            if not head: break
            if len(head) < 16: break  # torn final header
            if head[:8] != MAGIC: raise Rejected('journal_version_or_corruption')
            size = struct.unpack('>Q', head[8:])[0]
            if size > MAX_FRAME: raise Rejected('journal_byte_cap')
            body = self.journal.read(size)
            checksum = self.journal.read(32)
            if len(body) != size or len(checksum) != 32: break
            if not hmac.compare_digest(self.protection.journal_checksum(head + body), checksum):
                # Complete corrupt frame isn't a torn tail: never discard it.
                raise Rejected('journal_checksum')
            data = json.loads(body)
            if canonical(data) != body or data.get('version') != 2:
                raise Rejected('journal_schema')
            self.data = data
            good = self.journal.tell()
        self.journal.seek(0, 2)
        if self.journal.tell() != good:
            self.journal.truncate(good); os.fsync(self.journal.fileno())

    def _commit(self, draft):
        if self.failed: raise Rejected('store_failed')
        body = canonical(draft)
        if len(body) > MAX_FRAME: raise Rejected('journal_byte_cap')
        head = MAGIC + struct.pack('>Q', len(body))
        packet = head + body + self.protection.journal_checksum(head + body)
        try:
            self.fault('before_commit')
            self.journal.seek(0, 2)
            view = memoryview(packet)
            while view:
                written = self.journal.write(view)
                if not written: raise OSError('write_zero')
                view = view[written:]
            self.fault('before_fsync')
            os.fsync(self.journal.fileno())
            self.data = draft
            self.fault('after_fsync')
        except BaseException:
            self.failed = True
            raise

    def _compact(self):
        # Retention must remove old protected frames, not merely clear the latest
        # dictionary. Owner lock lives in a separate inode/handle across replace.
        body = canonical(self.data)
        head = MAGIC + struct.pack('>Q', len(body))
        packet = head + body + self.protection.journal_checksum(head + body)
        temp = Path(str(self.path) + '.compact')
        try:
            with open(temp, 'wb', buffering=0) as out:
                view = memoryview(packet)
                while view:
                    n = out.write(view)
                    if not n: raise OSError('write_zero')
                    view = view[n:]
                os.fsync(out.fileno())
            self.fault('before_compaction_replace')
            self.journal.close(); self.journal = None
            if os.name == 'nt':
                import ctypes
                move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
                move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
                move.restype = ctypes.c_int
                if not move(str(temp), str(self.path), 1 | 8):
                    raise OSError('durable_replace_failed')
            else:
                os.replace(temp, self.path)
                fd = os.open(self.path.parent, os.O_RDONLY)
                try: os.fsync(fd)
                finally: os.close(fd)
            self.journal = open(self.path, 'a+b', buffering=0)
            self.fault('after_compaction_replace')
        except BaseException:
            self.failed = True
            raise

    def _clock(self, now):
        if self.failed: raise Rejected('store_failed')
        if type(now) is not int or now < self.data['highwater']:
            raise Rejected('clock_fault')
        if now > self.data['highwater']:
            draft = copy.deepcopy(self.data); draft['highwater'] = now
            self._commit(draft)

    @staticmethod
    def _find(data, instance, request):
        for c in data['calls']:
            if (c['instance'], c['request']) == (instance, request): return c
        raise Rejected('unknown_call')

    @staticmethod
    def _instance(data, instance):
        i = data['instances'].get(instance)
        if i is None: raise Rejected('unknown_instance')
        if i['fenced']: raise Rejected('instance_fenced')
        return i

    def register(self, instance: str):
        if not instance: raise Rejected('instance_identity')
        draft = copy.deepcopy(self.data)
        if instance in draft['instances']:
            self._instance(draft, instance); return
        draft['instances'][instance] = {'fenced': False, 'suspended': False}
        self._commit(draft)

    @staticmethod
    def _delivery(c, kind, receipt, *, supersede=False):
        if supersede:
            for event in c['deliveries']:
                if not event['acked']: event['superseded'] = True
        event = {'instance': c['instance'], 'request': c['request'],
                 'kind': kind, 'generation': c['generation'],
                 'fingerprint': c['fingerprint'], 'receipt': receipt,
                 'acked': False, 'superseded': False}
        c['deliveries'].append(event)
        return event

    def _unknown(self, draft, c, reason):
        c['state'] = 'EffectUnknown'; c['reason'] = reason; c['stop_requested'] = True
        self._delivery(c, 'effect_unknown', reason)
        draft['instances'][c['instance']]['suspended'] = True
        # Entire instance protected by this same commit, including other active
        # calls. Their possible external effects get independent UNKNOWNs.
        for other in draft['calls']:
            if other is not c and other['instance'] == c['instance'] and other['state'] in ('Dispatching', 'AwaitingResponse'):
                other['state'] = 'EffectUnknown'; other['reason'] = 'instance_suspended'
                other['stop_requested'] = True
                self._delivery(other, 'effect_unknown', 'instance_suspended')

    def enqueue(self, instance, request, typed: bytes, binding: str,
                *, now: int, total_ms: int, admitted_capability):
        self._clock(now)
        if type(total_ms) is not int or not 1 <= total_ms <= 2147483647 or now > 2**63 - 1 - total_ms:
            raise Rejected('deadline_bounds')
        fp = call_fingerprint(instance, request, typed, binding)
        self._instance(self.data, instance)
        try:
            c = self._find(self.data, instance, request)
        except Rejected: c = None
        if c is not None:
            if c['fingerprint'] != fp: raise Rejected('fingerprint_conflict')
            return self.receipt(c)
        if self.data['instances'][instance]['suspended']: raise Rejected('instance_suspended')
        if not self.authorize(admitted_capability, 'admit', (instance, request), binding):
            raise Rejected('unauthorized_binding')
        if sum(c['state'] == 'Queued' for c in self.data['calls']) >= self.cap:
            raise Rejected('queue_full')
        draft = copy.deepcopy(self.data)
        c = {'instance': instance, 'request': request, 'fingerprint': fp,
             'binding': binding, 'state': 'Queued', 'expectation': 'Open',
             'generation': 0, 'admitted_at': now, 'expires_at': now + total_ms,
             'stop_requested': False, 'private': {}, 'deliveries': [],
             'resolutions': [], 'details_expired': False}
        # Input can contain credentials/PII too. Never put it in open frames.
        c['private']['input'] = self._seal(c, 'input', typed)
        draft['calls'].append(c)
        self.budgets[(instance, request)] = self.monotonic() + total_ms * 1000000
        self.fault('before_enqueue'); self._commit(draft); self.fault('after_enqueue')
        return self.receipt(c)

    @staticmethod
    def receipt(c):
        return {k: copy.deepcopy(c[k]) for k in ('instance', 'request', 'fingerprint', 'state', 'generation', 'expectation')} | {
            'receipt': 'outcome_expired' if c['details_expired'] else c['state']}

    def _seal(self, c, domain, data):
        aad = frame(b'alula-service-private', 2, [('instance_id', c['instance'].encode()),
                    ('request_id', c['request'].encode()), ('domain', domain.encode()),
                    ('fingerprint', c['fingerprint'].encode())])
        sealed = self.protection.seal(data, aad)
        if not isinstance(sealed, bytes) or not sealed or sealed == data:
            raise Rejected('protected_storage_invalid')
        return sealed.hex()

    def private(self, instance, request, domain, capability):
        c = self._find(self.data, instance, request)
        if not self.authorize(capability, 'read_private', (instance, request), domain):
            raise Rejected('unauthorized')
        if domain not in c['private']: raise Rejected('outcome_expired')
        aad = frame(b'alula-service-private', 2, [('instance_id', instance.encode()),
                    ('request_id', request.encode()), ('domain', domain.encode()),
                    ('fingerprint', c['fingerprint'].encode())])
        return self.protection.open(bytes.fromhex(c['private'][domain]), aad)

    def result(self, instance, request, fp, generation, *, raw, capability):
        if type(raw) is not bool: raise Rejected('result_domain')
        draft, c = self._cas(instance, request, fp, generation,
                             ('OutcomeReady', 'EffectUnknown', 'Resolved', 'Acked'))
        return self.private(instance, request, 'raw' if raw else 'typed', capability)

    def _cas(self, instance, request, fingerprint, generation, states):
        draft = copy.deepcopy(self.data)
        self._instance(draft, instance)
        c = self._find(draft, instance, request)
        if c['fingerprint'] != fingerprint: raise Rejected('fingerprint_conflict')
        if c['generation'] != generation: raise Rejected('stale_generation')
        if c['state'] not in states: raise Rejected('invalid_state')
        return draft, c

    def claim(self, instance, request, fp, generation, *, now):
        self._clock(now)
        draft, c = self._cas(instance, request, fp, generation, ('Queued',))
        if c['expires_at'] <= now or self.monotonic() >= self.budgets[(instance, request)]:
            return self.cancel(instance, request, fp, generation, reason='deadline')
        if draft['instances'][instance]['suspended']: raise Rejected('instance_suspended')
        c['state'] = 'Dispatching'
        self._commit(draft); self.fault('after_claim')
        return self.receipt(c)  # host I/O may begin only NOW, under owner serialization

    def start_io(self, instance, request, fp, generation, *, now, begin):
        # begin starts bounded asynchronous host I/O and returns a handle; it
        # MUST NOT block waiting for the response. The same owner mutex resolves
        # begin/suspend races. Claim alone is never permission for direct I/O.
        self._clock(now)
        self.expire(now=now)
        draft, c = self._cas(instance, request, fp, generation, ('Dispatching',))
        if self.data['instances'][instance]['suspended']:
            raise Rejected('instance_suspended')
        if c.get('io_started', False): raise Rejected('invalid_state')
        c['io_started'] = True
        self._commit(draft)
        try:
            self.fault('before_network')
            handle = begin(remote_key(instance, request), c['expires_at'])
            self.fault('after_network')
            return handle
        except BaseException:
            self.unknown(instance, request, fp, generation, 'send_outcome_unconfirmed')
            raise

    def not_sent(self, instance, request, fp, generation, *, typed_failure: bytes):
        # Host must provide a transport proof of no write; the host adapter, not
        # an HTTP callback, owns this operation. A definitive failure isn't UNKNOWN.
        draft, c = self._cas(instance, request, fp, generation, ('Dispatching',))
        c['private']['typed'] = self._seal(c, 'typed', typed_failure)
        c['state'] = 'OutcomeReady'
        self._delivery(c, 'outcome', 'transport_not_sent')
        self._commit(draft); return self.receipt(c)

    def stop_requests(self, instance):
        self._instance(self.data, instance)
        return [(c['instance'], c['request']) for c in self.data['calls']
                if c['instance'] == instance and c['stop_requested']]

    def sent(self, instance, request, fp, generation):
        draft, c = self._cas(instance, request, fp, generation, ('Dispatching',))
        c['state'] = 'AwaitingResponse'; self._commit(draft)
        return self.receipt(c)

    def unknown(self, instance, request, fp, generation, reason):
        if reason not in ('send_outcome_unconfirmed', 'response_not_committed', 'restart_during_dispatch'):
            raise Rejected('unsafe_reason')
        draft, c = self._cas(instance, request, fp, generation, ('Dispatching', 'AwaitingResponse'))
        self._unknown(draft, c, reason); self._commit(draft)
        return self.receipt(c)

    def outcome(self, instance, request, fp, generation, *, raw: bytes, typed: bytes):
        draft, c = self._cas(instance, request, fp, generation,
                             ('Dispatching', 'AwaitingResponse', 'EffectUnknown', 'Resolved'))
        # A callback is NEVER resolution authority. Late answers are evidence.
        if c['state'] in ('EffectUnknown', 'Resolved') or c['expectation'] == 'Closed':
            domain = 'evidence-' + str(len(c['private']))
            c['private'][domain] = self._seal(c, domain, raw)
            c['private'][domain + '-typed'] = self._seal(c, domain + '-typed', typed)
            self._commit(draft); return self.receipt(c)
        c['private']['raw'] = self._seal(c, 'raw', raw)
        c['private']['typed'] = self._seal(c, 'typed', typed)
        c['state'] = 'OutcomeReady'
        self._delivery(c, 'outcome', 'outcome_ready')
        self.fault('before_outcome'); self._commit(draft); self.fault('after_outcome')
        return self.receipt(c)

    def cancel(self, instance, request, fp, generation, *, reason='cancelled'):
        if reason not in ('cancelled', 'deadline'): raise Rejected('unsafe_reason')
        draft, c = self._cas(instance, request, fp, generation,
            ('Queued', 'Dispatching', 'AwaitingResponse', 'OutcomeReady', 'EffectUnknown', 'Resolved', 'Acked', 'CancelledBeforeSend'))
        if c['expectation'] == 'Closed' or c['state'] == 'Acked':
            return self.receipt(c)
        c['expectation'] = 'Closed'; c['generation'] += 1; c['closure_reason'] = reason
        c['stop_requested'] = True
        if c['state'] == 'Queued':
            c['state'] = 'CancelledBeforeSend'
            self._delivery(c, 'expectation_closed', 'cancelled_before_send', supersede=True)
        elif c['state'] in ('OutcomeReady', 'Resolved'):
            receipt = reason + ('_known_outcome' if 'typed' in c['private'] else '_resolved_effect')
            self._delivery(c, 'expectation_closed', receipt, supersede=True)
        elif c['state'] in ('Dispatching', 'AwaitingResponse'):
            self._unknown(draft, c, 'send_outcome_unconfirmed')
        # Unknown's original delivery remains independently outstanding. Closure
        # also has its own generation, so stale acceptance cannot swallow it.
        elif c['state'] == 'EffectUnknown':
            self._delivery(c, 'effect_unknown', c['reason'], supersede=True)
        self._commit(draft); return self.receipt(c)

    def expire(self, *, now):
        self._clock(now)
        for c in copy.deepcopy(self.data['calls']):
            expired = c['expires_at'] <= now or self.monotonic() >= self.budgets[(c['instance'], c['request'])]
            if c['expectation'] == 'Open' and expired and c['state'] != 'Acked':
                self.cancel(c['instance'], c['request'], c['fingerprint'], c['generation'], reason='deadline')

    def resolve(self, instance, request, fp, generation, *, resolution_id, principal,
                authority, disposition, continuation, evidence_ref, decision_ref=None, typed=None):
        if disposition not in ('confirmed_result', 'proven_not_effected', 'authorized_risk_retry'):
            raise Rejected('disposition')
        if not resolution_id or not evidence_ref: raise Rejected('evidence_required')
        if disposition == 'authorized_risk_retry' and not decision_ref: raise Rejected('decision_required')
        proof = {'principal': principal, 'disposition': disposition, 'evidence_ref': evidence_ref,
                 'decision_ref': decision_ref, 'continuation': continuation}
        if not self.authorize(authority, 'resolve', (instance, request), proof):
            raise Rejected('unauthorized')
        if disposition == 'authorized_risk_retry' and not self.authorize(authority, 'risk_retry', (instance, request), proof):
            raise Rejected('unauthorized_risk_retry')
        payload = {'id': resolution_id, 'instance': instance, 'request': request, 'fingerprint': fp,
                   'generation': generation, 'principal': principal, 'disposition': disposition,
                   'continuation': continuation, 'evidence_ref': evidence_ref, 'decision_ref': decision_ref,
                   'typed_digest': digest(typed) if typed is not None else None}
        for call in self.data['calls']:
            for previous in call['resolutions']:
                if previous['id'] == resolution_id:
                    if previous != payload: raise Rejected('resolution_conflict')
                    return copy.deepcopy(previous)
        draft, c = self._cas(instance, request, fp, generation, ('EffectUnknown',))
        allowed = 'resolve_closed_effect_only' if c['expectation'] == 'Closed' else (
            'apply_original_outcome' if disposition == 'confirmed_result' else 'retry_original_appeal')
        if continuation != allowed: raise Rejected('invalid_continuation')
        if disposition == 'confirmed_result':
            if typed is None: raise Rejected('typed_outcome_required')
            c['private']['typed'] = self._seal(c, 'typed', typed)
        elif typed is not None: raise Rejected('unexpected_typed_outcome')
        c['resolutions'].append(payload); c['state'] = 'Resolved'
        self._delivery(c, 'effect_resolved', resolution_id)
        self._commit(draft); return copy.deepcopy(payload)

    def evidence(self, instance, request, fp, generation, *, raw: bytes, typed: bytes | None = None):
        draft, c = self._cas(instance, request, fp, generation,
                             ('EffectUnknown', 'Resolved', 'OutcomeReady', 'Acked'))
        if c['details_expired']: raise Rejected('outcome_expired')
        domain = 'evidence-' + str(len(c['private']))
        c['private'][domain] = self._seal(c, domain, raw)
        if typed is not None:
            c['private'][domain + '-typed'] = self._seal(c, domain + '-typed', typed)
        self._commit(draft); return self.receipt(c)

    def recover_remote(self, instance, request, fp, generation, *, now, capability,
                       provider, evidence_ref, operation_id):
        # A trusted registered provider returns a confirmed lookup, not a retry.
        # No network effect is performed by this API; absent/expired proof leaves
        # the call UNKNOWN. The provider must implement its pinned scope policy.
        self._clock(now)
        c = self._find(self.data, instance, request)
        if c['state'] != 'EffectUnknown': raise Rejected('invalid_state')
        scope = {'binding': c['binding'], 'evidence_ref': evidence_ref, 'operation_id': operation_id}
        if not self.authorize(capability, 'remote_recover', (instance, request), scope):
            raise Rejected('unauthorized')
        policy = provider.policy(operation_id, evidence_ref, c['binding'])
        if (not policy or policy.get('same_payload') is not True or
                policy.get('result_recovery') is not True or
                policy.get('scope') != c['binding'] or
                type(policy.get('retention_ms')) is not int or
                now - c['admitted_at'] >= policy['retention_ms']):
            raise Rejected('remote_evidence_expired_or_invalid')
        result = provider.lookup(remote_key(instance, request), fp, operation_id)
        if result is None: return self.receipt(c)
        if result.get('fingerprint') != fp or not isinstance(result.get('typed'), bytes):
            raise Rejected('remote_result_conflict')
        return self.resolve(instance, request, fp, generation,
            resolution_id=result['resolution_id'], principal=result['principal'], authority=capability,
            disposition='confirmed_result', evidence_ref=evidence_ref,
            continuation='apply_original_outcome' if c['expectation'] == 'Open' else 'resolve_closed_effect_only',
            typed=result['typed'])

    def receive(self, instance):
        self._instance(self.data, instance)
        for c in self.data['calls']:
            if c['instance'] != instance: continue
            for d in c['deliveries']:
                if not d['acked'] and not d['superseded']:
                    event = copy.deepcopy(d)
                    event['expectation'] = c['expectation']
                    if d['kind'] == 'effect_resolved': event['resolution'] = copy.deepcopy(c['resolutions'][-1])
                    return event
        return None

    def ack(self, delivery, *, fingerprint, accepted_generation):
        draft = copy.deepcopy(self.data)
        c = self._find(draft, delivery['instance'], delivery['request'])
        if c['fingerprint'] != fingerprint: raise Rejected('fingerprint_conflict')
        for d in c['deliveries']:
            if all(d[k] == delivery[k] for k in ('instance', 'request', 'kind', 'generation')):
                if d['acked']: return self.receipt(c)
                # Superseded ack acknowledges only THAT old delivery.
                if not d['superseded'] and accepted_generation != c['generation']:
                    raise Rejected('stale_generation')
                d['acked'] = True
                if not d['superseded'] and d['kind'] != 'effect_unknown':
                    c['state'] = 'Acked'
                    if c['expectation'] == 'Open':
                        c['expectation'] = 'Closed'; c['generation'] += 1; c['closure_reason'] = 'completed'
                self._commit(draft); return self.receipt(c)
        raise Rejected('unknown_delivery')

    def fence(self, instance, capability):
        if not self.authorize(capability, 'archive', (instance, ''), None): raise Rejected('unauthorized')
        draft = copy.deepcopy(self.data)
        i = self._instance(draft, instance)
        if any(c['instance'] == instance and c['state'] != 'Acked' for c in draft['calls']):
            raise Rejected('unresolved_instance')
        i['fenced'] = True
        self._commit(draft)

    def gc(self, *, now):
        self._clock(now)
        draft = copy.deepcopy(self.data)
        for c in draft['calls']:
            if c['state'] == 'Acked' and now - c['admitted_at'] >= self.retention_ms:
                c['private'] = {}; c['details_expired'] = True
        for instance, policy in draft['instances'].items():
            if policy['fenced']: draft['engines'].pop(instance, None)
        self._commit(draft)
        self._compact()

    @staticmethod
    def _engine_key(instance):
        return {'instance': instance, 'request': '$engine',
                'fingerprint': digest(frame(b'alula-service-engine', 2, [('instance_id', instance.encode())]))}

    def save_engine(self, instance, snapshot: bytes, capability):
        # Concrete Store.save adapter entry point. It encrypts the entire Nova
        # snapshot, including typed state/input, before the durable receipt.
        if not self.authorize(capability, 'save_engine', (instance, ''), None): raise Rejected('unauthorized')
        draft = copy.deepcopy(self.data); self._instance(draft, instance)
        engine = draft['engines'].setdefault(instance, {'journal': []})
        engine['snapshot'] = self._seal(self._engine_key(instance), 'snapshot', snapshot)
        self.fault('before_engine_save'); self._commit(draft); self.fault('after_engine_save')

    def write_engine_journal(self, instance, entry: bytes, capability):
        # Journal.write adapter: caller-authored notes can also contain private
        # values, so they are protected rather than copied into the open ledger.
        if not self.authorize(capability, 'save_engine', (instance, ''), None): raise Rejected('unauthorized')
        draft = copy.deepcopy(self.data); self._instance(draft, instance)
        engine = draft['engines'].setdefault(instance, {'journal': []})
        domain = 'journal-' + str(len(engine['journal']))
        engine['journal'].append(self._seal(self._engine_key(instance), domain, entry))
        self._commit(draft)

    def load_engine(self, instance, capability):
        if not self.authorize(capability, 'read_private', (instance, ''), 'engine'): raise Rejected('unauthorized')
        self._instance(self.data, instance)
        engine = self.data['engines'].get(instance)
        if not engine or 'snapshot' not in engine: return None
        key = self._engine_key(instance)
        aad = frame(b'alula-service-private', 2, [('instance_id', instance.encode()),
                    ('request_id', key['request'].encode()), ('domain', b'snapshot'),
                    ('fingerprint', key['fingerprint'].encode())])
        return self.protection.open(bytes.fromhex(engine['snapshot']), aad)

    def read_engine_journal(self, instance, capability):
        if not self.authorize(capability, 'read_private', (instance, ''), 'engine'): raise Rejected('unauthorized')
        self._instance(self.data, instance)
        key = self._engine_key(instance)
        result = []
        for index, sealed in enumerate(self.data['engines'].get(instance, {}).get('journal', [])):
            aad = frame(b'alula-service-private', 2, [('instance_id', instance.encode()),
                        ('request_id', key['request'].encode()), ('domain', ('journal-' + str(index)).encode()),
                        ('fingerprint', key['fingerprint'].encode())])
            result.append(self.protection.open(bytes.fromhex(sealed), aad))
        return result

    def resume(self, instance, capability):
        # Separate explicit host decision after all resolutions are engine-acked.
        if not self.authorize(capability, 'resume', (instance, ''), None): raise Rejected('unauthorized')
        draft = copy.deepcopy(self.data); i = self._instance(draft, instance)
        if any(c['instance'] == instance and c['state'] in ('EffectUnknown', 'Resolved') for c in draft['calls']):
            raise Rejected('unresolved_instance')
        if any(c['instance'] == instance and c.get('closure_reason') in ('cancelled', 'deadline') for c in draft['calls']):
            raise Rejected('closed_uncertainty_stop')
        i['suspended'] = False; self._commit(draft)


def _serialized(method):
    @functools.wraps(method)
    def guarded(self, *args, **kwargs):
        with self.mutex:
            if self.failed: raise Rejected('store_failed')
            return method(self, *args, **kwargs)
    return guarded

# Every public ledger mutation/read and the atomic begin-I/O permit uses the same
# mutex. Cross-process ownership is enforced separately by the OS lock above.
for _name in ('register', 'enqueue', 'private', 'claim', 'start_io', 'not_sent',
              'stop_requests', 'sent', 'unknown', 'outcome', 'cancel', 'expire',
              'resolve', 'receive', 'ack', 'fence', 'gc', 'resume', 'save_engine',
              'load_engine', 'write_engine_journal', 'read_engine_journal', 'evidence', 'recover_remote', 'result'):
    setattr(Store, _name, _serialized(getattr(Store, _name)))
