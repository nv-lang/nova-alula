import fcntl, os, signal, socket, hashlib, json, subprocess as sp, sys, tempfile, time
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
        if self.path=='/flood':
            for fd in [1,2]:
                for _ in range(128): os.write(fd,b'x'*65536)
            if os.fork()==0:
                os.setsid()
                signal.alarm(12)
                with open('descendant.tmp','w') as f: print(os.getpid(),file=f)
                os.replace('descendant.tmp','descendant')
                signal.pause()
        if self.path.startswith('/ready/health?key='):
            with open('probes','a') as f: print(self.path,file=f)
        self.send_response(503 if os.path.exists('unready') else 200)
        self.end_headers()
        self.wfile.write(str(os.getpid()).encode())
srv=http.server.HTTPServer(('127.0.0.1',PORT),Handler)
signal.signal(signal.SIGTERM,lambda *_:exit(0))
print('bye',flush=True)
with open('starts.tmp','w') as f:
    if os.path.exists('starts'):
        with open('starts') as old: f.write(old.read())
    print(os.getpid(),srv.server_port,file=f)
os.replace('starts.tmp','starts')
signal.alarm(12)
srv.serve_forever()
""".replace("PORT",str(port))

def call(args,rc):
    p=sp.run([cli,*args],cwd=root,capture_output=True,text=True,timeout=10)
    assert p.returncode==rc,(p.returncode,p.stdout,p.stderr)
    return p.stdout

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    request=dict(program='/usr/bin/python3',argv=['-c',script],folder=tmp,stdin='')
    (root/'input.json').write_bytes(json.dumps(request).encode())
    grant=json.dumps(dict(request,lifetime='managed')).encode()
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
    # A foreground-only grant cannot authorize even a queued launch.
    profile_text=(root/'cfg').read_text()
    for wrong in [request, dict(request,lifetime="foreground")]:
        raw=json.dumps(wrong).encode()
        (root/'grant.json').write_bytes(raw)
        (root/'cfg').write_text(profile_text.replace(hashlib.sha256(grant).hexdigest(),
                                                      hashlib.sha256(raw).hexdigest()))
        call(['start',here/'process.alula.md','--registry',here/'registry.md',
              '--config','cfg','--input','input.json'],1)
        if list(root.glob('job_*.job')) or (root/'starts').exists():
            raise RuntimeError("unapproved service submitted")
    (root/'grant.json').write_bytes(grant)
    (root/'cfg').write_text(profile_text)
    print("PASS no submission with unclassified or foreground-only grant")
    manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
    try:
        until=time.monotonic()+3
        while not (root/'supervisor.owner').exists() and time.monotonic()<until:time.sleep(.01)
        call(['supervise','cfg'],1)
        started=call(['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','input.json'],3)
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
        second=call(['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','input.json'],3)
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
        command=['start',here/'process.alula.md','--registry',here/'registry.md','--config','cfg','--input','input.json']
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
        # Force the exact pre-admission race. The unit must be alive while
        # the lock is held, but it may not launch until we release the lock.
        with pending.with_suffix('.lock').open('a') as blocker:
            fcntl.flock(blocker,fcntl.LOCK_EX)
            manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
            profile=hashlib.sha256((root/'cfg').read_bytes()).hexdigest()
            unit='alula-'+hashlib.sha256(f'{profile}:{pending.stem}'.encode()).hexdigest()+'.service'
            until=time.monotonic()+1.5
            while time.monotonic()<until:
                if sp.run(['systemctl','--user','is-active','--quiet',unit]).returncode==0:break
                time.sleep(.02)
            else: raise AssertionError('observer not running')
            time.sleep(.15)
            assert not pending.with_suffix('.started').exists()
            assert len((root/'starts').read_text().splitlines())==2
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
        if len((root/'starts').read_text().splitlines())!=4:
            print(fourth,manager.poll(),flush=True)
            for x in root.glob('job_'+key4+'*'):
                print(x.name, x.read_bytes()[:300],flush=True)
            raise AssertionError('fourth server never announced readiness')
        pid4=int((root/'starts').read_text().splitlines()[3].split()[0])
        handle=os.pidfd_open(pid4)
        try:
            manager.kill()
            manager.wait(timeout=3)
            c=HTTPConnection('127.0.0.1',int(port),timeout=4)
            c.request('GET','/flood')
            assert c.getresponse().read().decode()==str(pid4)
            c.close()
            until=time.monotonic()+2
            while not (root/'descendant').exists() and time.monotonic()<until:time.sleep(.01)
            descendant=int((root/'descendant').read_text())
            assert '/payload' in Path(f'/proc/{descendant}/cgroup').read_text()
            manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
            restored=call(['resume',key4],0)
            assert 'job_'+key4+'_process-1:true:6279650a'+'78'*508 in restored,restored
            assert len((root/'starts').read_text().splitlines())==4
            proc=Path(f'/proc/{descendant}/stat')
            assert not proc.exists() or proc.read_text().split()[2]=='Z'
            receipt=(root/('job_'+key4+'_process-1.journal')).read_text().split('done run exit1 ')[1].strip().split(':')
            assert receipt[1:3]==['512',str(8388608+4)],receipt
            assert receipt[4]=='512' and int(receipt[5])>=8388608,receipt
            print('PASS dispatcher killed, 16 MiB drained, same server, setsid descendant reaped')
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
    # Simulate the prior boot in a queued envelope only. Do not reboot the host.
    (root/'cfg').write_text((root/'cfg').read_text().replace('queue_ms = 250','queue_ms = 15000'))
    before=set(root.glob('job_*.job'))
    client=sp.Popen([cli,*command],cwd=root,stdout=sp.PIPE,stderr=sp.PIPE)
    try:
        until=time.monotonic()+3
        while not set(root.glob('job_*.job'))-before and time.monotonic()<until:time.sleep(.01)
        [prior]=set(root.glob('job_*.job'))-before
    finally:
        client.kill()
        client.wait(timeout=3)
    parts=prior.read_text().splitlines()
    assert len(parts)==4
    parts[2]='prior-boot'
    prior.write_text('\n'.join(parts))
    manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
    try:
        job=prior.with_suffix('.journal')
        until=time.monotonic()+4
        while (not job.exists() or 'done run' not in job.read_text()) and time.monotonic()<until:
            time.sleep(.02)
        assert 'done run refused Timeout' in job.read_text()
        assert len((root/'starts').read_text().splitlines())==4
        assert call(['resume',key],0)==result
        print('PASS stale boot refused, completed result still available')
        key5=call(command,3).split()[1]
        until=time.monotonic()+3
        while len((root/'starts').read_text().splitlines())<5 and time.monotonic()<until:time.sleep(.01)
        assert len((root/'starts').read_text().splitlines())==5
        pid5=int((root/'starts').read_text().splitlines()[4].split()[0])
        group=Path(f'/proc/{pid5}/cgroup').read_text().strip()
        profile=hashlib.sha256((root/'cfg').read_bytes()).hexdigest()
        unit='alula-'+hashlib.sha256(f'{profile}:job_{key5}_process-1'.encode()).hexdigest()+'.service'
        assert group.endswith('/'+unit+'/payload')
        observer=int(sp.check_output(['systemctl','--user','show','-p','MainPID','--value',unit]))
        assert observer>1 and Path(f'/proc/{observer}/cgroup').read_text().strip().endswith('/'+unit+'/observer')
        handle=os.pidfd_open(observer)
        try: signal.pidfd_send_signal(handle,signal.SIGKILL)
        finally: os.close(handle)
        manager.terminate()
        manager.wait(timeout=3)
        manager=sp.Popen([cli,'supervise','cfg'],cwd=root)
        assert 'unknown process-2' in call(['resume',key5],3)
        assert len((root/'starts').read_text().splitlines())==5
        assert not Path(f'/proc/{pid5}').exists()
        print('PASS observer killed, group cleaned, no false outcome or second launch')
    finally:
        manager.terminate()
        manager.wait(timeout=3)
