"""Explicit service-call/2 pipe backend. Deployment-owned stdin is the trust boundary.
No shell, HTTP, imports selected by frames, environment credentials, or body logs.
Wire: u32BE size + strict UTF-8 JSON, version 2 on every request/response.
The first frame provisions scoped capabilities; later frames cannot mint authority.
"""
import json
import os
import secrets
import struct
import sys
# Isolated Python (-I) ignores ambient module paths. Only this explicitly
# configured deployment-owned backend directory supplies companion modules.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from service_call_store import Store, Rejected, MAX_FRAME
from service_call_protection import select_protection

# IPC is deliberately capped at 1 MiB of serialized JSON (hex doubles private
# bytes); the journal's separate 16 MiB cap is not an IPC promise. Reject, never
# truncate a payload. An oversized response ends this owner without a receipt.
WIRE_CAP = 1024 * 1024
SAFE_ERRORS = {'unauthorized', 'unauthorized_binding', 'unauthorized_risk_retry',
    'fingerprint_conflict', 'stale_generation', 'invalid_state', 'unknown_call',
    'instance_suspended', 'instance_fenced', 'unknown_instance', 'clock_fault',
    'outcome_expired', 'queue_full', 'invalid_continuation', 'resolution_conflict',
    'unresolved_instance', 'closed_uncertainty_stop', 'deadline_bounds'}


def pairs(items):
    result = {}
    for k, v in items:
        if k in result: raise Rejected('wire_schema')
        result[k] = v
    return result


def exact_read(stream, size):
    chunks = bytearray()
    while len(chunks) < size:
        part = stream.read(size - len(chunks))
        if not part: raise EOFError()
        chunks.extend(part)
    return bytes(chunks)


def read_frame(stream):
    size = struct.unpack('>I', exact_read(stream, 4))[0]
    if not 0 < size <= WIRE_CAP: raise Rejected('wire_cap')
    data = json.loads(exact_read(stream, size).decode('utf-8'), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(Rejected('wire_schema')))
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 2: raise Rejected('wire_version')
    return data


def write_frame(stream, data):
    body = json.dumps({'version': 2, **data}, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()
    if len(body) > WIRE_CAP: raise Rejected('wire_cap')
    stream.write(struct.pack('>I', len(body)) + body); stream.flush()


class AuthorityRegistry:
    def __init__(self, grants):
        self.entries = {}
        self.handles = []
        for grant in grants:
            if set(grant) != {'principal', 'operations', 'instance', 'request', 'binding'}:
                raise Rejected('authority_schema')
            if not isinstance(grant, dict): raise Rejected('authority_schema')
            if not all(isinstance(grant[k], str) and grant[k] for k in ('principal', 'instance', 'binding')):
                raise Rejected('authority_schema')
            if grant['request'] is not None and (not isinstance(grant['request'], str) or not grant['request']):
                raise Rejected('authority_schema')
            allowed = {'admit', 'transport', 'cancel', 'receive', 'ack', 'resolve', 'risk_retry',
                       'save_engine', 'read_private', 'resume', 'archive'}
            ops = grant['operations']
            if not isinstance(ops, list) or not ops or any(not isinstance(op, str) or op not in allowed for op in ops) or len(set(ops)) != len(ops):
                raise Rejected('authority_schema')
            handle = secrets.token_hex(32)
            self.entries[handle] = grant
            self.handles.append(handle)

    def __call__(self, handle, operation, key, detail):
        g = self.entries.get(handle)
        if not g or operation not in g['operations'] or key[0] != g['instance']: return False
        if g['request'] is not None and key[1] != g['request']: return False
        if operation == 'admit' and g['binding'] != detail: return False
        if operation in ('resolve', 'risk_retry') and detail['principal'] != g['principal']: return False
        return True


class Backend:
    def __init__(self, init):
        # Existing Windows hosts used the original v2 open frame.
        if sys.platform == 'win32' and 'protection' not in init:
            init = dict(init, protection={'provider': 'windows-dpapi'})
        if set(init) != {'version', 'op', 'protection', 'path', 'now', 'queue_cap', 'replay_ms', 'retention_ms', 'grants'} or init['op'] != 'open':
            raise Rejected('wire_schema')
        if not os.path.isabs(init['path']): raise Rejected('path_absolute_required')
        self.registry = AuthorityRegistry(init['grants'])
        self.store = Store(init['path'], select_protection(init['protection']), self.registry, now=init['now'],
            queue_cap=init['queue_cap'], replay_ms=init['replay_ms'], retention_ms=init['retention_ms'])

    def dispatch(self, frame):
        if set(frame) != {'version', 'op', 'args', 'handle'}: raise Rejected('wire_schema')
        op, a, handle = frame['op'], frame['args'], frame['handle']
        # All callable APIs (including reads and provider callbacks) are capability
        # checked here. A provider grant cannot resolve, archive, or issue grants.
        rights = {'register': 'admit', 'enqueue': 'admit', 'claim': 'transport',
            'sent': 'transport', 'unknown': 'transport', 'outcome': 'transport',
            'not_sent': 'transport', 'evidence': 'transport', 'cancel': 'cancel',
            'receive': 'receive', 'ack': 'ack', 'private': 'read_private', 'result': 'read_private',
            'save_engine': 'save_engine', 'load_engine': 'read_private',
            'write_engine_journal': 'save_engine', 'read_engine_journal': 'read_private',
            'resolve': 'resolve', 'resume': 'resume', 'fence': 'archive'}
        if op not in rights or not isinstance(a, dict): raise Rejected('wire_operation')
        cas = {'instance', 'request', 'fp', 'generation'}
        schemas = {
            'register': ({'instance', 'binding'}, set()),
            'enqueue': ({'instance', 'request', 'typed', 'binding', 'now', 'total_ms'}, set()),
            'claim': (cas | {'now'}, set()), 'sent': (cas, set()),
            'unknown': (cas | {'reason'}, set()), 'outcome': (cas | {'raw', 'typed'}, set()),
            'not_sent': (cas | {'typed_failure'}, set()), 'evidence': (cas | {'raw'}, {'typed'}),
            'cancel': (cas, {'reason'}), 'receive': ({'instance'}, set()),
            'ack': ({'delivery', 'fingerprint', 'accepted_generation'}, set()),
            'private': ({'instance', 'request', 'domain'}, set()), 'result': (cas | {'raw'}, set()),
            'save_engine': ({'instance', 'snapshot'}, set()), 'load_engine': ({'instance'}, set()),
            'write_engine_journal': ({'instance', 'entry'}, set()), 'read_engine_journal': ({'instance'}, set()),
            'resolve': (cas | {'resolution_id', 'principal', 'disposition', 'continuation', 'evidence_ref'}, {'decision_ref', 'typed'}),
            'resume': ({'instance'}, set()), 'fence': ({'instance'}, set())}
        required, optional = schemas[op]
        if not required <= set(a) or set(a) - required - optional: raise Rejected('wire_schema')
        if op == 'ack' and (not isinstance(a['delivery'], dict) or set(a['delivery']) != {'instance', 'request', 'kind', 'generation'}):
            raise Rejected('wire_schema')
        instance = a.get('instance', a.get('delivery', {}).get('instance'))
        request = a.get('request', a.get('delivery', {}).get('request', ''))
        detail = a.get('binding') if op in ('enqueue', 'register') else None
        if op == 'resolve':
            # Both identities are minted startup capabilities, not caller-supplied
            # actor names. Only the trusted registry translates to Store principal.
            if a.get('principal') != handle or handle not in self.registry.entries:
                raise Rejected('unauthorized')
            a = dict(a, principal=self.registry.entries[handle]['principal'])
            detail = a
        if not self.registry(handle, rights[op], (instance, request), detail): raise Rejected('unauthorized')
        if request and op != 'enqueue':
            call = self.store._find(self.store.data, instance, request)
            if self.registry.entries[handle]['binding'] != call['binding']:
                raise Rejected('unauthorized_binding')
        a = dict(a)
        for name in ('typed', 'raw', 'typed_failure', 'snapshot', 'entry'):
            if op == 'result' and name == 'raw': continue
            if name in a and a[name] is not None: a[name] = bytes.fromhex(a[name])
        if op == 'enqueue': a['admitted_capability'] = handle
        if op == 'resolve': a['authority'] = handle
        if op in ('private', 'result', 'save_engine', 'load_engine', 'write_engine_journal', 'read_engine_journal', 'resume', 'fence'):
            a['capability'] = handle
        if op == 'register': a.pop('binding', None)
        result = getattr(self.store, op)(**a)
        if op == 'receive' and result is not None:
            call = self.store._find(self.store.data, result['instance'], result['request'])
            if self.registry.entries[handle]['binding'] != call['binding']:
                raise Rejected('unauthorized_binding')
        if op == 'resolve':
            result = {'resolution': result, 'receipt': self.store.receipt(self.store._find(self.store.data, instance, request))}
        if isinstance(result, bytes): result = result.hex()
        if isinstance(result, list) and all(isinstance(x, bytes) for x in result): result = [x.hex() for x in result]
        return result


def main():
    backend = None
    try:
        backend = Backend(read_frame(sys.stdin.buffer))
        write_frame(sys.stdout.buffer, {'ok': backend.registry.handles})
        while True:
            try: request = read_frame(sys.stdin.buffer)
            except EOFError: break
            try: write_frame(sys.stdout.buffer, {'ok': backend.dispatch(request)})
            except Exception as error:
                code = str(error) if isinstance(error, Rejected) and str(error) in SAFE_ERRORS else 'backend_rejected'
                if code == 'backend_rejected': backend.store.failed = True
                write_frame(sys.stdout.buffer, {'error': code})
                if backend.store.failed: break
    except Exception:
        # Never serialize traceback, OS messages, input, or exception repr.
        try: write_frame(sys.stdout.buffer, {'error': 'backend_open_failed'})
        except Exception: pass
    finally:
        if backend is not None: backend.store.close()


if __name__ == '__main__': main()
