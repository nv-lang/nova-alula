import copy
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from service_call_store import Store, Rejected, call_fingerprint, remote_key
from service_call_protection import select_protection

BINDING = 'sha256:' + '0' * 64

def authorize(cap, operation, key, detail):
    return cap == 'owner' or (cap == 'resolver' and operation == 'resolve')

def provider_config(path):
    if os.name == 'nt':
        return {'provider': 'windows-dpapi'}
    return {'provider': 'linux-aesgcm', 'key_path': str(Path(path).with_name('service.key'))}


def provision(path):
    config = provider_config(path)
    if 'key_path' in config:
        with os.fdopen(os.open(config['key_path'], os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as f:
            f.write(os.urandom(32))
    return config


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'ledger'
        self.crypto = select_protection(provision(self.path))
        self.store = self.open()
        self.store.register('A'); self.store.register('B')
    def tearDown(self):
        self.store.close(); self.tmp.cleanup()
    def open(self, now=1000, fault=lambda point: None):
        return Store(self.path, self.crypto, authorize, now=now, queue_cap=8,
                     replay_ms=10, retention_ms=100, fault=fault, monotonic=lambda: 0)
    def restart(self, now=1000):
        self.store.close(); self.store = self.open(now)
    def enqueue(self, instance='A', request='r', payload=b'private-input', total=100):
        return self.store.enqueue(instance, request, payload, BINDING,
            now=1000, total_ms=total, admitted_capability='owner')
    def call(self, instance='A', request='r'):
        return self.store._find(self.store.data, instance, request)
    def claim(self, instance='A', request='r'):
        c = self.call(instance, request)
        return self.store.claim(instance, request, c['fingerprint'], c['generation'], now=1000)
    def outcome(self, instance='A', request='r'):
        c = self.call(instance, request)
        return self.store.outcome(instance, request, c['fingerprint'], c['generation'],
                                  raw=b'Authorization: secret-raw-body', typed=b'typed-answer')
    def unknown(self):
        c = self.call()
        return self.store.unknown('A', 'r', c['fingerprint'], c['generation'], 'send_outcome_unconfirmed')
    def cancel(self):
        c = self.call()
        return self.store.cancel('A', 'r', c['fingerprint'], c['generation'])
    def resolve(self, **kw):
        c = self.call()
        args = dict(resolution_id='res-1', principal='human', authority='owner',
                    disposition='confirmed_result', evidence_ref='evidence-1', typed=b'typed-answer',
                    continuation='apply_original_outcome' if c['expectation'] == 'Open' else 'resolve_closed_effect_only')
        args.update(kw)
        return self.store.resolve('A', 'r', c['fingerprint'], c['generation'], **args)
    def ack(self, d):
        return self.store.ack(d, fingerprint=d['fingerprint'], accepted_generation=self.call(d['instance'], d['request'])['generation'])

    def test_exact_vector_and_length_domains(self):
        typed = bytes.fromhex('4a000000000000000f7b22696e745f6d696e223a2230227d0000000000000004')
        self.assertEqual(call_fingerprint('instance-A', 'address-1', typed, BINDING),
            'sha256:c4e96d891d8f85a828626e0da43c9b116804d0de7dbd8be0652366d973da0344')
        self.assertNotEqual(remote_key('ab', 'c'), remote_key('a', 'bc'))
        self.assertNotEqual(remote_key('A', 'r'), remote_key('B', 'r'))

    def test_durable_enqueue_duplicate_conflict_and_isolation(self):
        first = self.enqueue(); self.restart()
        self.assertEqual(first, self.enqueue())
        with self.assertRaisesRegex(Rejected, 'fingerprint_conflict'): self.enqueue(payload=b'different')
        self.assertEqual(self.call()['state'], 'Queued')
        self.enqueue(instance='B'); self.assertEqual(len(self.store.data['calls']), 2)

    def test_encryption_and_private_authority(self):
        self.enqueue(); self.claim(); self.outcome(); self.restart()
        wire = self.path.read_bytes()
        self.assertNotIn(b'private-input', wire); self.assertNotIn(b'secret-raw-body', wire)
        self.assertNotIn(b'typed-answer', wire)
        self.assertEqual(self.store.private('A', 'r', 'raw', 'owner'), b'Authorization: secret-raw-body')
        with self.assertRaisesRegex(Rejected, 'unauthorized'): self.store.private('A', 'r', 'raw', 'callback')
        ciphertext = self.crypto.seal(b'secret', b'A')
        with self.assertRaises(OSError): self.crypto.open(ciphertext, b'B')

    def test_restart_active_is_unknown_and_blocks_entire_instance(self):
        self.enqueue(); self.enqueue(request='second'); self.enqueue(request='queued')
        self.claim(); self.claim(request='second'); self.restart()
        self.assertEqual(self.call()['state'], 'EffectUnknown')
        self.assertEqual(self.call(request='second')['state'], 'EffectUnknown')
        self.assertEqual(self.call(request='queued')['state'], 'Queued')
        with self.assertRaisesRegex(Rejected, 'instance_suspended'): self.claim(request='queued')
        with self.assertRaisesRegex(Rejected, 'instance_suspended'): self.enqueue(request='new')
        self.assertEqual(len(self.store.stop_requests('A')), 2)

    def test_receive_stable_until_ack_after_restart(self):
        self.enqueue(); self.claim(); self.outcome()
        d = self.store.receive('A')
        self.assertEqual(d, self.store.receive('A')); self.restart()
        self.assertEqual(d, self.store.receive('A')); self.ack(d); self.restart()
        self.assertIsNone(self.store.receive('A')); self.assertEqual(self.call()['state'], 'Acked')

    def test_unknown_ack_does_not_ack_resolution(self):
        self.enqueue(); self.claim(); self.unknown()
        unknown = self.store.receive('A'); self.resolve()
        self.ack(unknown)
        resolved = self.store.receive('A')
        self.assertEqual(resolved['kind'], 'effect_resolved')
        self.ack(unknown); self.assertEqual(resolved, self.store.receive('A'))
        self.ack(resolved); self.assertEqual(self.call()['state'], 'Acked')

    def test_authority_resolution_duplicate_conflict_and_risk_permission(self):
        self.enqueue(); self.claim(); self.unknown()
        with self.assertRaisesRegex(Rejected, 'unauthorized'): self.resolve(authority='callback')
        with self.assertRaisesRegex(Rejected, 'unauthorized_risk_retry'):
            self.resolve(authority='resolver', disposition='authorized_risk_retry', decision_ref='decision',
                         continuation='retry_original_appeal', typed=None)
        r = self.resolve(); self.assertEqual(r, self.resolve())
        with self.assertRaisesRegex(Rejected, 'resolution_conflict'): self.resolve(evidence_ref='other')
        with self.assertRaisesRegex(Rejected, 'invalid_state'): self.resolve(resolution_id='res-2')
        self.restart(); self.assertEqual(r, self.resolve())

    def test_cancel_unknown_late_result_ledger_only(self):
        self.enqueue(); self.claim(); self.unknown(); old = self.store.receive('A')
        self.cancel(); self.outcome()
        self.assertEqual(self.call()['state'], 'EffectUnknown')
        with self.assertRaisesRegex(Rejected, 'invalid_continuation'): self.resolve(continuation='apply_original_outcome')
        with self.assertRaisesRegex(Rejected, 'invalid_continuation'):
            self.resolve(disposition='authorized_risk_retry', decision_ref='decision', typed=None, continuation='retry_original_appeal')
        self.resolve(); self.ack(old)
        self.assertEqual(self.store.receive('A')['kind'], 'effect_unknown')
        self.ack(self.store.receive('A')); self.ack(self.store.receive('A'))
        with self.assertRaisesRegex(Rejected, 'closed_uncertainty_stop'): self.store.resume('A', 'owner')

    def test_cancel_known_outcome_stale_answer_ack_preserves_closure(self):
        self.enqueue(); self.claim(); self.outcome(); answer = self.store.receive('A')
        self.cancel(); self.restart()
        self.assertEqual(self.call()['state'], 'OutcomeReady')
        closure = self.store.receive('A')
        self.assertEqual(closure['receipt'], 'cancelled_known_outcome')
        self.ack(answer); self.assertEqual(self.store.receive('A'), closure)
        self.ack(closure); self.assertEqual(self.call()['state'], 'Acked')
        self.assertFalse(self.store.data['instances']['A']['suspended'])

    def test_cancel_resolved_known_and_cancel_after_ack(self):
        self.enqueue(); self.claim(); self.unknown(); self.ack(self.store.receive('A'))
        self.resolve(); resolution = self.store.receive('A'); self.cancel()
        closure = self.store.receive('A')
        self.assertEqual(closure['receipt'], 'cancelled_known_outcome')
        self.ack(resolution); self.assertEqual(closure, self.store.receive('A'))
        self.ack(closure); self.assertEqual(self.cancel()['state'], 'Acked')

    def test_deadline_includes_queue_and_rollback_fails_closed(self):
        self.enqueue(total=10); self.restart(1011)
        c = self.call(); r = self.store.claim('A', 'r', c['fingerprint'], 0, now=1011)
        self.assertEqual(r['state'], 'CancelledBeforeSend')
        with self.assertRaisesRegex(Rejected, 'clock_fault'): self.store.expire(now=1010)
        self.store.close()
        with self.assertRaisesRegex(Rejected, 'clock_fault'): self.open(1000)
        self.store = self.open(1011)

    def test_timeout_late_answer_does_not_resolve(self):
        self.enqueue(total=10); self.claim(); self.store.expire(now=1011); self.outcome()
        self.assertEqual(self.call()['state'], 'EffectUnknown')
        self.assertEqual(self.call()['expectation'], 'Closed')
        self.resolve(); self.assertEqual(self.call()['state'], 'Resolved')

    def test_gc_tombstone_and_instance_fence(self):
        self.enqueue(); self.claim(); self.outcome(); self.ack(self.store.receive('A'))
        self.store.gc(now=1200)
        c = self.call(); self.assertEqual(c['private'], {})
        r = self.store.enqueue('A', 'r', b'private-input', BINDING, now=1200, total_ms=100, admitted_capability='owner')
        self.assertEqual(r['receipt'], 'outcome_expired')
        self.store.fence('A', 'owner'); self.restart(1200)
        with self.assertRaisesRegex(Rejected, 'instance_fenced'): self.store.register('A')
        with self.assertRaisesRegex(Rejected, 'instance_fenced'):
            self.store.enqueue('A', 'later', b'x', BINDING, now=1200, total_ms=100, admitted_capability='owner')

    def test_invalid_generation_and_unknown_key_create_nothing(self):
        self.enqueue(); c = self.call()
        with self.assertRaisesRegex(Rejected, 'stale_generation'): self.store.claim('A', 'r', c['fingerprint'], 1, now=1000)
        with self.assertRaisesRegex(Rejected, 'unknown_call'): self.store.cancel('A', 'missing', c['fingerprint'], 0)
        self.assertEqual(len(self.store.data['calls']), 1)

    def test_fault_before_enqueue_and_after_enqueue(self):
        def fail(point):
            if point == 'before_enqueue': raise RuntimeError('injected')
        self.store.fault = fail
        with self.assertRaises(RuntimeError): self.enqueue()
        self.restart(); self.assertEqual(self.store.data['calls'], [])
        def fail_after(point):
            if point == 'after_enqueue': raise RuntimeError('injected')
        self.store.fault = fail_after
        with self.assertRaises(RuntimeError): self.enqueue()
        self.restart(); self.assertEqual(self.call()['state'], 'Queued')

    def test_fsync_receipt_boundary_and_torn_tail(self):
        self.enqueue(); self.store.close()
        with open(self.path, 'ab') as out: out.write(b'ALSC\0')
        self.store = self.open(); self.assertEqual(self.call()['state'], 'Queued')
        def fail(point):
            if point == 'after_fsync': raise RuntimeError('receipt_lost')
        self.store.fault = fail
        with self.assertRaises(RuntimeError): self.claim()
        with self.assertRaisesRegex(Rejected, 'store_failed'): self.store.receive('A')
        self.restart(); self.assertEqual(self.call()['state'], 'EffectUnknown')

    def test_real_process_crash_after_claim(self):
        self.enqueue(); self.store.close()
        script = '''import os,sys
from service_call_store import Store
from test_service_call_store import provider_config, select_protection
s=Store(sys.argv[1],select_protection(provider_config(sys.argv[1])),lambda *a:True,now=1000,queue_cap=8,replay_ms=10,retention_ms=100)
c=s._find(s.data,'A','r')
s.claim('A','r',c['fingerprint'],0,now=1000)
os._exit(23)
'''
        p = subprocess.run([sys.executable, '-c', script, str(self.path)], cwd=Path(__file__).parent)
        self.assertEqual(p.returncode, 23)
        self.store = self.open(); self.assertEqual(self.call()['state'], 'EffectUnknown')

    def test_single_owner_second_process_cannot_start(self):
        script = '''import sys
from service_call_store import Store
from test_service_call_store import provider_config, select_protection
try: Store(sys.argv[1],select_protection(provider_config(sys.argv[1])),lambda *a:True,now=1000,queue_cap=8,replay_ms=10,retention_ms=100)
except OSError: sys.exit(17)
sys.exit(99)
'''
        p = subprocess.run([sys.executable, '-c', script, str(self.path)], cwd=Path(__file__).parent)
        self.assertEqual(p.returncode, 17)

    def test_atomic_network_permit_and_no_second_send(self):
        self.enqueue(); self.claim(); c = self.call(); sent = []
        self.store.start_io('A', 'r', c['fingerprint'], 0, now=1000,
                            begin=lambda key, expiry: sent.append((key, expiry)))
        with self.assertRaisesRegex(Rejected, 'invalid_state'):
            self.store.start_io('A', 'r', c['fingerprint'], 0, now=1000, begin=lambda *a: sent.append(a))
        self.assertEqual(len(sent), 1)
        self.unknown()
        with self.assertRaises(Rejected):
            self.store.start_io('A', 'r', c['fingerprint'], 0, now=1000, begin=lambda *a: sent.append(a))
        self.assertEqual(len(sent), 1)

    def test_cancel_resolver_cas_concurrency(self):
        self.enqueue(); self.claim(); self.unknown(); c = copy.deepcopy(self.call())
        barrier = threading.Barrier(2); results = []
        def cancel():
            barrier.wait()
            try: self.store.cancel('A','r',c['fingerprint'],0); results.append('cancel')
            except Rejected: results.append('cancel_rejected')
        def resolve():
            barrier.wait()
            try:
                self.store.resolve('A','r',c['fingerprint'],0,resolution_id='race',principal='human',authority='owner',
                    disposition='confirmed_result',continuation='apply_original_outcome',evidence_ref='evidence',typed=b'answer')
                results.append('resolve')
            except Rejected: results.append('resolve_rejected')
        a=threading.Thread(target=cancel); b=threading.Thread(target=resolve)
        a.start(); b.start(); a.join(); b.join()
        self.assertIn('cancel',results)
        self.assertEqual(self.call()['expectation'],'Closed')
        self.assertIn(self.call()['state'],('EffectUnknown','Resolved'))

    def test_monotonic_budget_does_not_extend_if_utc_stalls(self):
        self.enqueue(total=10)
        self.store.monotonic = lambda: 11000000
        c = self.call()
        receipt = self.store.claim('A', 'r', c['fingerprint'], 0, now=1000)
        self.assertEqual(receipt['state'], 'CancelledBeforeSend')
        self.assertEqual(self.call()['closure_reason'], 'deadline')

    def test_response_before_and_after_durable_commit(self):
        self.enqueue(); self.claim()
        def before(point):
            if point == 'before_outcome': raise RuntimeError('injected')
        self.store.fault = before
        with self.assertRaises(RuntimeError): self.outcome()
        self.restart(); self.assertEqual(self.call()['state'], 'EffectUnknown')
        self.store.close()
        self.path.unlink()
        self.store = self.open(); self.store.register('A'); self.enqueue(); self.claim()
        def after(point):
            if point == 'after_outcome': raise RuntimeError('injected')
        self.store.fault = after
        with self.assertRaises(RuntimeError): self.outcome()
        self.restart(); self.assertEqual(self.call()['state'], 'OutcomeReady')
        self.assertEqual(self.store.receive('A')['kind'], 'outcome')

    def test_compaction_removes_historical_ciphertext_and_preserves_tombstone(self):
        self.enqueue(); self.claim(); self.outcome()
        cipher = self.call()['private']['raw'].encode('ascii')
        self.ack(self.store.receive('A'))
        self.assertIn(cipher, self.path.read_bytes())
        self.store.gc(now=1200)
        self.assertNotIn(cipher, self.path.read_bytes())
        self.restart(1200); self.assertEqual(self.call()['state'], 'Acked')
        self.assertTrue(self.call()['details_expired'])

    def test_compaction_crash_before_replace_is_recoverable(self):
        self.enqueue(); self.claim(); self.outcome(); self.ack(self.store.receive('A'))
        def fail(point):
            if point == 'before_compaction_replace': raise RuntimeError('injected')
        self.store.fault = fail
        with self.assertRaises(RuntimeError): self.store.gc(now=1200)
        self.restart(1200); self.assertEqual(self.call()['state'], 'Acked')
        self.assertTrue(self.call()['details_expired'])
        self.store.gc(now=1200)

    def test_sent_marker_and_definite_transport_no_send(self):
        self.enqueue(); self.claim(); c = self.call()
        self.store.sent('A', 'r', c['fingerprint'], 0)
        self.assertEqual(self.call()['state'], 'AwaitingResponse')
        self.restart(); self.assertEqual(self.call()['state'], 'EffectUnknown')
        self.enqueue(instance='B'); self.claim(instance='B'); c = self.call(instance='B')
        self.store.not_sent('B', 'r', c['fingerprint'], 0, typed_failure=b'transport-failure')
        self.assertEqual(self.call(instance='B')['state'], 'OutcomeReady')
        self.assertFalse(self.store.data['instances']['B']['suspended'])

    def test_engine_save_ack_crash_window_uses_protected_snapshot(self):
        self.enqueue(); self.claim(); self.unknown(); delivery = self.store.receive('A')
        snapshot = b'{"suspended":true,"unresolved":["r"],"private":"engine-secret"}'
        self.store.write_engine_journal('A', b'private-engine-journal', 'owner')
        def fail(point):
            if point == 'after_engine_save': raise RuntimeError('crash_before_ack')
        self.store.fault = fail
        with self.assertRaises(RuntimeError): self.store.save_engine('A', snapshot, 'owner')
        self.restart()
        self.assertEqual(self.store.load_engine('A', 'owner'), snapshot)
        self.assertEqual(self.store.read_engine_journal('A', 'owner'), [b'private-engine-journal'])
        self.assertEqual(self.store.receive('A'), delivery)
        self.ack(delivery); self.assertIsNone(self.store.receive('A'))
        self.assertNotIn(b'engine-secret', self.path.read_bytes())
        self.assertNotIn(b'private-engine-journal', self.path.read_bytes())
        self.assertTrue(self.store.data['instances']['A']['suspended'])

    def test_no_identity_cipher_accepted(self):
        class Noop:
            authenticated_encryption = False
        with self.assertRaisesRegex(Rejected,'protected_storage_unavailable'):
            Store(self.path,Noop(),authorize,now=1000,queue_cap=8,replay_ms=10,retention_ms=100)

class BackendProcessTests(unittest.TestCase):
    """Actual isolated, empty-environment backend children and protected ledgers."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'ledger'
        self.protection = provision(self.path)
        self.children = []
        self.backend = Path(__file__).with_name('service_call_backend.py')
    def tearDown(self):
        for p in self.children:
            if p.poll() is None: p.kill()
            p.wait(timeout=10)
            p.stdin.close(); p.stdout.close()
        self.tmp.cleanup()
    def grant(self, instance='A', request=None, operations=None, binding=BINDING):
        return dict(principal='trusted-host', instance=instance, request=request, binding=binding,
                    operations=operations or ['admit', 'transport', 'receive', 'ack', 'cancel', 'resolve', 'save_engine', 'read_private'])
    def init(self, grants=None):
        return dict(version=2, op='open', protection=self.protection, path=str(self.path), now=1000, queue_cap=8,
                    replay_ms=10, retention_ms=100, grants=grants or [self.grant()])
    def start(self, grants=None):
        from service_call_backend import write_frame, read_frame
        p = subprocess.Popen([sys.executable, '-I', '-u', str(self.backend)], env={},
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.children.append(p)
        write_frame(p.stdin, self.init(grants))
        result = read_frame(p.stdout)
        self.assertIn('ok', result)
        return p, result['ok']
    def request(self, p, handle, op, **args):
        from service_call_backend import write_frame, read_frame
        write_frame(p.stdin, dict(op=op, args=args, handle=handle))
        return read_frame(p.stdout)
    def ok(self, p, handle, op, **args):
        result = self.request(p, handle, op, **args)
        self.assertIn('ok', result, result)
        return result['ok']
    def admit(self, p, h, instance='A', request='r'):
        self.ok(p, h, 'register', instance=instance, binding=BINDING)
        return self.ok(p, h, 'enqueue', instance=instance, request=request, typed=b'private-input'.hex(),
                       binding=BINDING, now=1000, total_ms=100000)
    def cas(self, r):
        return dict(instance=r['instance'], request=r['request'], fp=r['fingerprint'], generation=r['generation'])
    def kill(self, p):
        p.kill(); p.wait(timeout=10)
    def test_backend_claim_kill_save_before_ack_and_torn_tail(self):
        p, (h,) = self.start(); r = self.admit(p, h)
        self.ok(p, h, 'claim', **self.cas(r), now=1000); self.kill(p)
        p, (h,) = self.start(); d = self.ok(p, h, 'receive', instance='A')
        self.assertEqual(d['kind'], 'effect_unknown')
        snapshot = b'protected-engine-snapshot'
        self.ok(p, h, 'save_engine', instance='A', snapshot=snapshot.hex()); self.kill(p)
        with self.path.open('ab') as stream:
            stream.write(b'ALSC\0'); stream.flush(); os.fsync(stream.fileno())
        p, (h,) = self.start()
        self.assertEqual(self.ok(p, h, 'load_engine', instance='A'), snapshot.hex())
        self.assertEqual(self.ok(p, h, 'receive', instance='A'), d)
        identity = {k:d[k] for k in ('instance', 'request', 'kind', 'generation')}
        self.ok(p, h, 'ack', delivery=identity, fingerprint=d['fingerprint'], accepted_generation=0)
        self.assertIsNone(self.ok(p, h, 'receive', instance='A'))
        self.assertNotIn(snapshot, self.path.read_bytes())
        self.assertNotIn(b'private-input', self.path.read_bytes())
    def test_backend_capability_scopes_binding_and_resolver_identity(self):
        grants = [self.grant(), self.grant('B'), self.grant(request='r', operations=['transport']),
                  self.grant(request='other', operations=['transport']),
                  self.grant(operations=['transport'], binding='sha256:'+'1'*64)]
        p, hs = self.start(grants); a = self.admit(p, hs[0]); b = self.admit(p, hs[1], 'B')
        self.assertNotEqual(a['fingerprint'], b['fingerprint'])
        for h, args in [(hs[1], self.cas(a)), (hs[3], self.cas(a)), (hs[4], self.cas(a)), ('invented', self.cas(a))]:
            with self.subTest(handle=h[:8]):
                self.assertIn('error', self.request(p, h, 'claim', **args, now=1000))
        self.ok(p, hs[2], 'claim', **self.cas(a), now=1000)
        self.ok(p, hs[2], 'unknown', **self.cas(a), reason='send_outcome_unconfirmed')
        resolution = dict(**self.cas(a), resolution_id='resolution', principal=hs[0],
            disposition='confirmed_result', continuation='apply_original_outcome', evidence_ref='proof', typed=b'answer'.hex())
        self.assertIn('error', self.request(p, hs[2], 'resolve', **resolution))
        self.assertIn('error', self.request(p, hs[0], 'resolve', **dict(resolution, principal='trusted-host')))
        first = self.ok(p, hs[0], 'resolve', **resolution)
        self.assertEqual(first, self.ok(p, hs[0], 'resolve', **resolution))
        self.assertEqual(self.request(p, hs[0], 'resolve', **dict(resolution, evidence_ref='different'))['error'], 'resolution_conflict')
        self.ok(p, hs[0], 'cancel', **self.cas(a))
        self.ok(p, hs[1], 'claim', **self.cas(b), now=1000)
        self.ok(p, hs[1], 'unknown', **self.cas(b), reason='send_outcome_unconfirmed')
        denied = self.request(p, hs[1], 'resolve', **self.cas(b), resolution_id='risk', principal=hs[1],
            disposition='authorized_risk_retry', continuation='retry_original_appeal', evidence_ref='proof', decision_ref='decision')
        self.assertEqual(denied['error'], 'unauthorized_risk_retry')
        self.assertEqual(self.ok(p, hs[1], 'receive', instance='B')['kind'], 'effect_unknown')
    def test_backend_known_cancel_and_late_outcome_have_distinct_generations(self):
        for known, reason in [(True, 'cancelled'), (False, 'deadline')]:
            with self.subTest(known=known):
                self.path = Path(self.tmp.name) / ('known' if known else 'late')
                p, (h,) = self.start(); r = self.admit(p, h); c = self.cas(r)
                self.ok(p, h, 'claim', **c, now=1000)
                if known:
                    self.ok(p, h, 'outcome', **c, raw=b'raw'.hex(), typed=b'answer'.hex())
                    old = self.ok(p, h, 'receive', instance='A')
                    self.assertEqual(old['kind'], 'outcome'); self.assertEqual(old['generation'], 0)
                closed = self.ok(p, h, 'cancel', **c, reason=reason)
                self.assertEqual(closed['generation'], 1)
                if not known:
                    self.ok(p, h, 'outcome', **self.cas(closed), raw=b'late'.hex(), typed=b'late-typed'.hex())
                d = self.ok(p, h, 'receive', instance='A')
                self.assertEqual(d['kind'], 'expectation_closed' if known else 'effect_unknown')
                self.assertEqual(d['generation'], 1)
                self.assertEqual(d['expectation'], 'Closed')
                if known:
                    identity = {k:old[k] for k in ('instance', 'request', 'kind', 'generation')}
                    self.ok(p, h, 'ack', delivery=identity, fingerprint=old['fingerprint'], accepted_generation=0)
                    self.assertEqual(self.ok(p, h, 'receive', instance='A'), d)
                self.kill(p)
                p, (h,) = self.start(); self.assertEqual(self.ok(p, h, 'receive', instance='A'), d)
    def assert_open_failed(self, init):
        from io import BytesIO
        from service_call_backend import write_frame, read_frame
        packet = BytesIO()
        write_frame(packet, init)
        result = subprocess.run([sys.executable, '-I', '-u', str(self.backend)], env={},
                                input=packet.getvalue(), capture_output=True, timeout=10)
        self.assertEqual(result.stderr, b'')
        self.assertEqual(read_frame(BytesIO(result.stdout)), {'version': 2, 'error': 'backend_open_failed'})

    @unittest.skipUnless(sys.platform == 'linux', 'Linux key file')
    def test_linux_cipher_authenticates_data_and_context(self):
        crypto = select_protection(self.protection)
        sealed = crypto.seal(b'private', b'context')
        self.assertNotEqual(sealed, crypto.seal(b'private', b'context'))
        self.assertEqual(crypto.open(sealed, b'context'), b'private')
        for bad in (b'', sealed[:-1], bytes([sealed[0] ^ 1]) + sealed[1:]):
            with self.assertRaises(OSError):
                crypto.open(bad, b'context')
        with self.assertRaises(OSError):
            crypto.open(sealed, b'other')

    @unittest.skipUnless(sys.platform == 'linux', 'Linux key file')
    def test_linux_backend_requires_private_key_and_explicit_provider(self):
        key = Path(self.protection['key_path'])
        init = self.init()
        del init['protection']
        self.assert_open_failed(init)
        for config in ({'provider': 'plaintext'}, {'provider': 'windows-dpapi'},
                       {'provider': 'linux-aesgcm'}, dict(self.protection, key_path='relative')):
            self.assert_open_failed(dict(self.init(), protection=config))
        link = key.with_suffix('.link')
        link.symlink_to(key)
        self.assert_open_failed(dict(self.init(), protection=dict(self.protection, key_path=str(link))))
        key.chmod(0o644)
        self.assert_open_failed(self.init())
        key.chmod(0o600)
        key.write_bytes(b'short')
        self.assert_open_failed(self.init())
        key.unlink()
        self.assert_open_failed(self.init())
        self.assertFalse(self.path.exists())
        self.assertFalse(key.exists())

    @unittest.skipUnless(sys.platform == 'linux', 'Linux key file')
    def test_linux_backend_rejects_wrong_key_and_corrupt_journal(self):
        key = Path(self.protection['key_path'])
        original = key.read_bytes()
        p, (h,) = self.start()
        self.admit(p, h)
        self.kill(p)
        journal = self.path.read_bytes()
        key.unlink()
        self.assert_open_failed(self.init())
        provision(self.path)
        self.assert_open_failed(self.init())
        self.assertEqual(self.path.read_bytes(), journal)
        key.write_bytes(original)
        p, _ = self.start()
        self.kill(p)
        bad = bytearray(self.path.read_bytes())
        bad[-1] ^= 1
        self.path.write_bytes(bad)
        self.assert_open_failed(self.init())
        self.assertEqual(self.path.read_bytes(), bad)

    def test_backend_strict_startup_request_cap_and_truncated_pipe(self):
        import json, struct
        invalid = [json.dumps(dict(self.init(), extra=True)).encode(),
                   json.dumps(self.init()).replace('"version": 2', '"version": 2, "version": 2').encode(),
                   json.dumps(dict(self.init(), version=1)).encode()]
        for body in invalid:
            with self.subTest(body=body[:20]):
                p = subprocess.run([sys.executable, '-I', '-u', str(self.backend)], env={},
                    input=struct.pack('>I', len(body))+body, capture_output=True, timeout=10)
                self.assertIn(b'backend_open_failed', p.stdout)
        for packet in [struct.pack('>I', 1048577), struct.pack('>I', 12)+b'{']:
            p = subprocess.run([sys.executable, '-I', '-u', str(self.backend)], env={}, input=packet,
                               capture_output=True, timeout=10)
            self.assertIn(b'backend_open_failed', p.stdout)
        p, (h,) = self.start()
        self.assertIn('error', self.request(p, h, 'register', instance='A', binding=BINDING, extra=True))
        p.wait(timeout=10)
    def test_nova_compiled_bridge_strict_reply_and_poisoned_pipe(self):
        probe = os.environ.get('ALULA_STORE_TEST_PROBE')
        self.assertTrue(probe and Path(probe).is_file(), 'explicit freshly built ALULA_STORE_TEST_PROBE required')
        import json
        # These are negative-only hostile transports, never durability evidence.
        prefix = "import sys,struct,time\ns=sys.stdin.buffer;o=sys.stdout.buffer\nn=struct.unpack('>I',s.read(4))[0];s.read(n)\n"
        valid = b'{"version":2,"ok":["' + b'a'*64 + b'"]}'
        cases = [(b'{"version":2,"ok":[],"extra":0}', ''),
                 (b'{"version":2,"version":2,"ok":[]}', ''),
                 (b'{"version":1,"ok":[]}', ''), (valid, 'poison'), (valid, 'timeout')]
        for i, (body, mode) in enumerate(cases):
            fixture = Path(self.tmp.name) / ('hostile'+str(i)+'.py')
            marker = Path(self.tmp.name) / ('pid'+str(i))
            code = 'import os\nopen('+repr(str(marker))+',"w").write(str(os.getpid()))\n' + prefix
            code += 'b='+repr(body)+';o.write(struct.pack(">I",len(b))+b);o.flush()\n'
            if mode:
                code += 'n=struct.unpack(">I",s.read(4))[0];s.read(n)\n'
            if mode == 'poison': code += 'o.write(struct.pack(">I",100)+b"{");o.flush()\nsys.exit(0)\n'
            else: code += 'time.sleep(30)\n'
            fixture.write_text(code)
            command = [probe, sys.executable, str(fixture), json.dumps(self.init())] + ([mode] if mode else [])
            result = subprocess.run(command, capture_output=True, timeout=15)
            with self.subTest(case=i):
                if mode:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(b'probe: poisoned', result.stdout)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn(b'probe: opened', result.stdout)
                # Inspect only the fixture child that this test started, not user
                # processes/credentials. A live child is a resource leak.
                if sys.platform == 'linux':
                    import time
                    child = Path('/proc') / marker.read_text()
                    for _ in range(100):
                        try:
                            if ') Z ' in (child / 'stat').read_text():
                                break
                        except FileNotFoundError:
                            break
                        time.sleep(0.01)
                    else:
                        self.fail('leaked backend child')
                    continue
                import ctypes
                kernel = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
                kernel.OpenProcess.restype = ctypes.c_void_p
                kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                kernel.CloseHandle.argtypes = [ctypes.c_void_p]
                child = kernel.OpenProcess(0x100000, False, int(marker.read_text()))
                if child:
                    try: self.assertEqual(kernel.WaitForSingleObject(child, 1000), 0, 'leaked backend child')
                    finally: kernel.CloseHandle(child)

if __name__ == '__main__': unittest.main()
