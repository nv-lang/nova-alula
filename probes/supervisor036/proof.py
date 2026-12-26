import os, signal, socket, hashlib, json, subprocess as sp, sys, tempfile, time
from pathlib import Path
from http.client import HTTPConnection

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port=sock.getsockname()[1]
script = """
import http.server,os,signal
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/ready/health?key='):
            with open('probes','a') as f: print(self.path,file=f)
        self.send_response(503 if os.path.exists('unready') else 200)
        self.end_headers()
        self.wfile.write(str(os.getpid()).encode())
srv=http.server.HTTPServer(('127.0.0.1',PORT),Handler)
signal.signal(signal.SIGTERM,lambda *_:exit(0))
print('bye',flush=True)
with open('starts','a') as f: print(os.getpid(),srv.server_port,file=f)
signal.alarm(12)
srv.serve_forever()
""".replace("PORT",str(port))

def call(args,rc):
    p=sp.run([cli,*args],cwd=root,capture_output=True,text=True,timeout=10)
    assert p.returncode==rc,(p.returncode,p.stdout,p.stderr)
    return p.stdout

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    grant=json.dumps(dict(program='/usr/bin/python3',argv=['-c',script],folder=tmp,stdin='')).encode()
    (root/'grant.json').write_bytes(grant)
    (root/'cfg').write_text(f'''authority = "{tmp}"
grant_sha256 = "{hashlib.sha256(grant).hexdigest()}"
timeout_ms = 9000
stdout_limit = 512
stderr_limit = 512
timer = true
loopback_port = {port}
get = "ready"
queue_ms = 2500
stop_ms = 500
''')
    manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
    try:
        until=time.monotonic()+3
        while not (root/'supervisor.owner').exists() and time.monotonic()<until:time.sleep(.01)
        call(['supervise','cfg'],1)
        started=call(['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','grant.json'],3)
        print(started)
        assert 'waiting' in started, list(root.iterdir())
        key=started.split()[1]
        until=time.monotonic()+3
        while not (root/'starts').exists() and time.monotonic()<until:time.sleep(.01)
        pid,port=(root/'starts').read_text().split()
        for i in range(2):
            c=HTTPConnection('127.0.0.1',int(port),timeout=2)
            c.request('GET','/')
            assert c.getresponse().read().decode()==pid
            c.close()
        result=call(['resume',key],0)
        print(result)
        assert 'job_'+key+'_process-1:true:6279650a' in result
        assert call(['resume',key],0)==result
        assert len((root/'starts').read_text().splitlines())==1
        assert (root/'probes').read_text().splitlines()==['/ready/health?key='+key+'-http-1']
        (root/'unready').touch()
        second=call(['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','grant.json'],3)
        key2=second.split()[1]
        failed=call(['resume',key2],1)
        assert 'finished Failed' in failed, failed
        assert len((root/'starts').read_text().splitlines())==2
        assert len((root/'probes').read_text().splitlines())==2
        assert 'done run' in (root/('job_'+key2+'_process-1.journal')).read_text()
        print('PASS readiness 200, 503 cleanup, replay without a second HTTP call')
        # Stop the CLI with a queued request before the supervisor sees it.
        (root/'unready').unlink()
        manager.terminate()
        manager.wait(timeout=3)
        command=['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','grant.json']
        before=set(root.glob('job_*.job'))
        client=sp.Popen([cli,*command],cwd=root,stdout=sp.PIPE,stderr=sp.PIPE)
        try:
            until=time.monotonic()+3
            while not set(root.glob('job_*.job'))-before and time.monotonic()<until:time.sleep(.01)
            [pending]=set(root.glob('job_*.job'))-before
            key3=pending.stem[4:-len('_process-1')]
        finally:
            client.kill()
            client.wait(timeout=3)
        manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
        until=time.monotonic()+3
        while len((root/'starts').read_text().splitlines())<3 and time.monotonic()<until:time.sleep(.01)
        assert len((root/'starts').read_text().splitlines())==3
        third=call(['resume',key3],0)
        assert 'job_'+key3+'_process-1:true:6279650a' in third,third
        assert len((root/'starts').read_text().splitlines())==3
        print('PASS killed client after durable submission, lookup without a second launch')
        fourth=call(command,3)
        key4=fourth.split()[1]
        until=time.monotonic()+3
        while len((root/'starts').read_text().splitlines())<4 and time.monotonic()<until:time.sleep(.01)
        pid4=int((root/'starts').read_text().splitlines()[3].split()[0])
        handle=os.pidfd_open(pid4)
        try:
            manager.kill()
            manager.wait(timeout=3)
            manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
            unknown=call(['resume',key4],3)
            assert 'unknown process-2' in unknown,unknown
            assert len((root/'starts').read_text().splitlines())==4
            print('PASS supervisor killed, stale receipt cannot assert running, no relaunch')
        finally:
            try: signal.pidfd_send_signal(handle,signal.SIGKILL)
            except ProcessLookupError: pass
            os.close(handle)
    finally:
        manager.terminate()
        manager.wait(timeout=3)
    # No worker for the whole queue budget. A late worker must not start it.
    (root/'cfg').write_text((root/'cfg').read_text().replace('queue_ms = 2500','queue_ms = 250'))
    pending=call(command,3)
    last=pending.split()[1]
    manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
    try:
        job=root/('job_'+last+'_process-1.journal')
        until=time.monotonic()+3
        while (not job.exists() or 'done run' not in job.read_text()) and time.monotonic()<until:
            time.sleep(.02)
        assert 'done run refused Timeout' in job.read_text(),job.read_text()
        assert 'finished Failed' in call(['resume',last],1)
        assert len((root/'starts').read_text().splitlines())==4
        print('PASS expired queue item refused before launch')
    finally:
        manager.terminate()
        manager.wait(timeout=3)
