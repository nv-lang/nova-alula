"""Run with Windows CPython against a disposable, loopback-only instance."""
import _winapi as win
from http.client import HTTPConnection
from pathlib import Path
import hashlib
import json
import os
import socket
import subprocess as sp
import sys
import tempfile
import time


def check(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def until(test, seconds=6):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if test():
            return
        time.sleep(.025)
    raise RuntimeError('missing observation: ' + str(test))


def server(port):
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith('/ready/health?key='):
                with open('checks', 'a') as f:
                    print(self.path, file=f)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(str(os.getpid()).encode())

    listener = http.server.HTTPServer(('127.0.0.1', port), Handler)
    threading.Timer(25, os._exit, args=(9,)).start()
    child = sp.Popen([sys.executable, '-I', '-c', 'import time;time.sleep(25)'])
    with open('starts', 'a') as f:
        print(os.getpid(), file=f)
    Path('ready.tmp').write_text(f'{os.getpid()} {child.pid} {os.getppid()}')
    os.replace('ready.tmp', 'ready')
    listener.serve_forever()


def proof(cli, root):
    here = Path(__file__).resolve().parent
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    request = dict(program=Path(sys.executable).as_posix(), folder=root.as_posix(),
                   argv=['-I', Path(__file__).resolve().as_posix(), 'serve', str(port)], stdin='')
    raw = json.dumps(dict(request, lifetime='managed')).encode()
    (root/'grant.json').write_bytes(raw)
    (root/'input.json').write_text(json.dumps(request))
    (root/'cfg').write_text(f'''authority = "{root.as_posix()}"
grant_sha256 = "{hashlib.sha256(raw).hexdigest()}"
timeout_ms = 18000
stdout_limit = 512
stderr_limit = 512
timer = true
loopback_port = {port}
get = "ready"
queue_ms = 8000
stop_ms = 500
''', encoding='utf-8')
    # Windows terminates the job with exit code 1. Do not mask the actual code.
    machine = (here/'process.alula.md').read_text(encoding='utf-8')
    check('alive && code == 0' in machine, 'fixture changed')
    (root/'service.alula.md').write_text(machine.replace('alive && code == 0','alive && code == 1'), encoding='utf-8')
    start = [cli,'start','service.alula.md','--registry',here/'registry.md','--config','cfg','--input','input.json']
    manage = [cli,'supervise','cfg']

    def call(command, expected):
        p = sp.run(command, cwd=root, capture_output=True, timeout=14)
        check(p.returncode == expected, (p.returncode, p.stdout, p.stderr))
        return p.stdout

    def begin():
        p = sp.Popen(manage, cwd=root)
        def owns():
            check(p.poll() is None, ('dispatcher exit', p.returncode))
            note = root/'supervisor.owner'
            return note.exists() and note.read_bytes().split()[:1] == [str(p.pid).encode()]
        try:
            until(owns)
            return p
        except BaseException:
            stop(p)
            raise

    def stop(p):
        if p and p.poll() is None:
            p.kill()
            p.wait(timeout=4)

    def alive(pid):
        c = HTTPConnection('127.0.0.1', port, timeout=3)
        try:
            c.request('GET', '/')
            check(c.getresponse().read() == str(pid).encode(), 'server replaced')
        finally:
            c.close()

    handles = []
    manager = client = None
    try:
        # Keep the CLI inside StartIt until the durable envelope is visible.
        client = sp.Popen(start, cwd=root, stdout=sp.PIPE, stderr=sp.PIPE)
        def queued():
            if client.poll() is not None:
                raise RuntimeError(client.communicate())
            return list(root.glob('job_*.job'))
        until(queued)
        job, = root.glob('job_*.job')
        stop(client)
        key = job.stem[4:-len('_process-1')]
        manager = begin()
        call(manage, 1)
        for turn in (1, 2):
            if turn == 2:
                (root/'ready').unlink()
                out = call(start, 3)
                check(b'waiting' in out, out)
                key = out.split()[1].decode()
                job = root / ('job_' + key + '_process-1.job')
            until((root/'ready').exists)
            pid, child, observer = map(int,(root/'ready').read_text().split())
            check(job.with_suffix('.owner').read_text().split()[0] == str(observer), 'owner mismatch')
            for n in (pid, child, observer):
                handles.append(win.OpenProcess(0x00101000 | (1 if n == observer else 0), False, n))
            alive(pid)
            resume = [cli,'resume',key]
            if turn == 1:
                stop(manager)
                alive(pid)
                manager = begin()
                alive(pid)
                result = call(resume, 0)
                check(b'finished Done' in result, result)
                check(call(resume, 0) == result, 'replay changed')
                check(len((root/'checks').read_text().splitlines()) == 1, 'HTTP repeated')
            else:
                win.TerminateProcess(handles[2], 91)
                for _ in range(2):
                    out = call(resume, 3)
                    check(b'unknown' in out, out)
            for h in handles:
                check(win.WaitForSingleObject(h, 3000) == 0, 'orphan process')
            for h in handles:
                win.CloseHandle(h)
            handles.clear()
            check(len((root/'starts').read_text().splitlines()) == turn, 'duplicate effect')
            print('PASS', 'CLI and dispatcher crashes, same HTTP server, stop and replay' if turn == 1
                  else 'observer killed, both descendants gone, no second launch')
        # Simulate an envelope from a previous boot with a live queue deadline.
        stop(manager)
        before = set(root.glob('job_*.job'))
        client = sp.Popen(start, cwd=root, stdout=sp.PIPE, stderr=sp.PIPE)
        until(lambda: set(root.glob('job_*.job')) - before)
        stale, = set(root.glob('job_*.job')) - before
        stop(client)
        parts = stale.read_bytes().split(b'\n')
        check(len(parts) == 4 and parts[2], parts)
        parts[2] = b'previous-boot'
        stale.write_bytes(b'\n'.join(parts))
        manager = begin()
        journal = stale.with_suffix('.journal')
        until(lambda: journal.exists() and b'done run' in journal.read_bytes())
        check(not stale.with_suffix('.started').exists(), 'old job launched')
        check(len((root/'starts').read_text().splitlines()) == 2, 'old boot repeated effect')
        print('PASS previous boot refused before launch')
    finally:
        stop(client)
        stop(manager)
        if len(handles) == 3 and win.WaitForSingleObject(handles[2], 0) == 258:
            win.TerminateProcess(handles[2], 92)
        for h in handles:
            win.CloseHandle(h)


if __name__ == '__main__':
    if sys.argv[1] == 'serve':
        server(int(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(prefix='alula managed ') as folder:
            proof(Path(sys.argv[1]).resolve(), Path(folder))
