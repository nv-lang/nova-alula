"""Windows foreground CLI crash/recovery test. Only disposable local files."""
import _winapi as win
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time


SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 258


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def check_contention(resume, root, host, handle, child_pid):
    def owner_state():
        return dict(host_pid=host.pid, host_returncode=host.poll(),
                    child_pid=child_pid, child_wait=win.WaitForSingleObject(handle, 0))

    def owner_alive(state):
        return state['host_returncode'] is None and state['child_wait'] == WAIT_TIMEOUT

    # File redirection makes the deadline a process-exit check. Inherited
    # writers cannot keep a pipe reader waiting for EOF.
    with tempfile.TemporaryFile(dir=root) as stdout, tempfile.TemporaryFile(dir=root) as stderr:
        before = owner_state()
        require(owner_alive(before), ('owner exited before contender launch', before))
        started = time.monotonic()
        try:
            contender = sp.Popen(resume, cwd=root, stdout=stdout, stderr=stderr)
        except OSError as exc:
            raise RuntimeError(('contender launch failed', time.monotonic() - started,
                                before, owner_state())) from exc
        spawned = time.monotonic()
        timed_out = False
        try:
            contender.wait(timeout=5)
        except sp.TimeoutExpired:
            timed_out = True
        finally:
            observed = time.monotonic()
            returncode = contender.poll()
            after = owner_state()
            if returncode is None:
                contender.kill()
                contender.wait(timeout=5)
        stdout.seek(0)
        stderr.seek(0)
        out, err = stdout.read(), stderr.read()
        detail = dict(pid=contender.pid, spawn_s=round(spawned - started, 3),
                      wait_s=round(observed - spawned, 3), returncode=returncode,
                      before=before, after=after, stdout=out, stderr=err)
        require(not timed_out, ('contender process-exit deadline exceeded', detail))
        require(owner_alive(after), ('owner exited during contention', detail))
        require(returncode != 0 and b'instance unavailable or already owned' in err,
                ('contender did not report ownership refusal', detail))
        print('PASS contender refused while CLI and external process were alive', detail)


def run(cli, root):
    here = Path(__file__).resolve().parent
    start = [cli, 'start', here/'process.alula.md', '--registry', here/'registry.md',
             '--config', 'executor.toml', '--input', 'input.json']

    def configure(script):
        spec = dict(program=Path(sys.executable).as_posix(), argv=['-I', '-c', script],
                    folder=root.as_posix(), stdin='')
        raw = json.dumps(dict(spec, lifetime='foreground')).encode()
        (root/'grant.json').write_bytes(raw)
        (root/'input.json').write_bytes(json.dumps(spec).encode())
        (root/'executor.toml').write_text(f"""authority = "{root.as_posix()}"
grant_sha256 = "{hashlib.sha256(raw).hexdigest()}"
timeout_ms = 30000
stdout_limit = 1024
stderr_limit = 512
""", encoding='utf-8')

    def call(command, expected=0):
        p = sp.run(command, cwd=root, capture_output=True, timeout=15)
        require(p.returncode == expected, (p.returncode, p.stdout, p.stderr))
        return p.stdout

    effect = "with open('calls','ab') as f: f.write(b'x')"
    configure(effect + "\nimport sys; sys.stdout.buffer.write(bytes([255,0,1]))")
    out = call(start)
    require(b'ff0001' in out, out)
    completed = out.split()[1].decode()
    require(call([cli, 'resume', completed]) == out, 'result changed')
    require((root/'calls').read_bytes() == b'x', 'completed command repeated')
    print('PASS replayed binary output without a second run')

    configure(effect + "\nimport os,time; open('pid.tmp','w').write(str(os.getpid())); "
              "os.replace('pid.tmp','pid'); time.sleep(25)")
    host = sp.Popen(start, cwd=root, stdout=sp.PIPE, stderr=sp.PIPE)
    handle = None
    try:
        until = time.monotonic() + 10
        while not (root/'pid').exists():
            if host.poll() is not None:
                raise RuntimeError(host.communicate())
            require(time.monotonic() < until, 'command did not start')
            time.sleep(.02)
        child_pid = int((root/'pid').read_bytes())
        handle = win.OpenProcess(SYNCHRONIZE, False, child_pid)
        instance, = [d.name for d in (root/'.alula').iterdir() if d.name != completed]
        resume = [cli, 'resume', instance]
        check_contention(resume, root, host, handle, child_pid)
        host.kill()
        host.wait(timeout=5)
        require(win.WaitForSingleObject(handle, 3000) == 0, 'orphan process')
        log = root/'.alula'/instance/'inst.journal'
        established = log.read_bytes()
        require(established.endswith(b'\n'), established)
        for _ in range(2):
            out = call(resume, 3)
            require(b'unknown process-1' in out, out)
        require(log.read_bytes() == established, 'unknown changed admission history')
        with log.open('ab') as stream:
            stream.write(b'done process-1 appli')
        require(b'unknown process-1' in call(resume, 3), 'torn result accepted')
        require(log.read_bytes() == established, 'torn tail repair changed history')
        with log.open('ab') as stream:
            stream.write(b'invalid-complete-record\n')
        damaged = log.read_bytes()
        rejected = sp.run(resume, cwd=root, capture_output=True, timeout=5)
        require(rejected.returncode == 3 and b'admission error process-1' in rejected.stdout
                and log.read_bytes() == damaged,
                (rejected.returncode, rejected.stdout, rejected.stderr))
        print('PASS repaired torn tail, intact malformed line blocks dispatch')
        journal = established.decode('utf-8')
        require(journal.splitlines().count('admit process-1') == 1, journal)
        require((root/'calls').read_bytes() == b'xx', 'blind retry')
        print('PASS crash, process exit, two unknown resumes, one admission')
    finally:
        if host.poll() is None:
            host.kill()
        host.communicate(timeout=5)
        if handle is not None:
            win.CloseHandle(handle)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='win alula ') as directory:
        run(Path(sys.argv[1]).resolve(), Path(directory))
