import hashlib, json, subprocess as sp, sys, tempfile
from pathlib import Path

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root/'repo'
    sp.run(['git','init','-q',repo],check=True)
    (repo/'untracked').touch()
    grant = dict(program='/usr/bin/git',argv=['status','--short'],folder=str(repo),stdin='')
    def configure(spec):
        body = json.dumps(dict(spec, lifetime='foreground')).encode()
        (root/'grant.json').write_bytes(body)
        (root/'executor.toml').write_text(f'''authority = "{root}"
grant_sha256 = "{hashlib.sha256(body).hexdigest()}"
timeout_ms = 5000
stdout_limit = 1024
stderr_limit = 512
''')
    def start(spec):
        (root/'input.json').write_text(json.dumps(spec))
        return [cli,'start',here/'process.alula.md','--registry',here/'registry.md','--config','executor.toml','--input','input.json']
    def call(args,rc=0):
        p=sp.run(args,cwd=root,capture_output=True,text=True,timeout=12)
        assert p.returncode==rc,(p.returncode,p.stdout,p.stderr)
        return p.stdout
    configure(grant)
    out=call(start(grant))
    print(out)
    assert b'?? untracked\n'.hex() in out
    key=out.split()[1]
    (repo/'other').touch()
    assert call([cli,'resume',key])==out
    call(start(dict(grant,argv=['clean','-fd'])),1)
    assert (repo/'untracked').exists()
    import time, fcntl
    spec=dict(grant,program='/usr/bin/python3',argv=['-c',
        "import time; from pathlib import Path; f=open('count','a'); f.write('x'); "
        "f.close(); Path('ready').touch(); time.sleep(3)"])
    configure(spec)
    p=sp.Popen(start(spec),cwd=root,stdout=sp.PIPE,stderr=sp.PIPE,text=True)
    try:
        until=time.monotonic()+4
        while not (repo/'ready').exists() and p.poll() is None and time.monotonic()<until:
            time.sleep(.01)
        assert (repo/'ready').exists(), 'child did not reach the crash barrier'
        assert (repo/'count').read_text()=='x'
        with (root/'authority.lock').open() as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            (root/'grant.json').unlink()
        p.kill()
        stdout,stderr=p.communicate(timeout=3)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=3)
    instance=next(d.name for d in (root/'.alula').iterdir() if 'admit process-1' in (d/'inst.journal').read_text() and 'done process-1' not in (d/'inst.journal').read_text())
    configure(spec)
    for _ in range(2):
        assert 'unknown process-1' in call([cli,'resume',instance],3)
    assert (repo/'count').read_text()=='x'
    (root/'grant.json').unlink()
    call(start(spec),1)
    assert (repo/'count').read_text()=='x'
    print('PASS exact argv, replay, withdrawal, crash after handoff and two resumes')
    configure(spec)
    bad=start(spec)
    for i in [2,4]:
        target=root/bad[i].name
        target.write_text(bad[i].read_text().replace('stderr_total int','stderr_total str'))
        bad[i]=target
    rejected=sp.run(bad,cwd=root,capture_output=True,text=True,timeout=10)
    assert rejected.returncode==1 and 'no authorized binding for process' in rejected.stderr, rejected
    assert (repo/'count').read_text()=='x'
    binary=dict(grant,program='/usr/bin/python3',argv=['-c',
        "import os; os.write(2,b'E'*10000); os.write(1,bytes([0,255])*8192); raise SystemExit(7)"])
    configure(binary)
    out=call(start(binary))
    assert out.splitlines()[-1]=='00ff'*512
    print('PASS incompatible signature rejected before launch, binary stdout prefix')
    sleep=dict(grant,program='/bin/sleep',argv=['10'])
    configure(sleep)
    config=root/'executor.toml'
    config.write_text(config.read_text().replace('5000','200'))
    before=time.monotonic()
    out=call(start(sleep),1)
    assert time.monotonic()-before < 5
    print('PASS timeout')
    escaped=dict(grant,program='/usr/bin/python3',argv=['-c',
        "import os,time; r,w=os.pipe(); pid=os.fork(); "
        "(os.setsid(),open('escaped','ab').write(b'x'),os.write(w,b'!'),time.sleep(7)) "
        "if pid==0 else os.read(r,1)"])
    configure(escaped)
    config.write_text(config.read_text().replace('timeout_ms = 5000','timeout_ms = 30000'))
    before=time.monotonic()
    out=call(start(escaped),3)
    assert 'unknown process-1 pipe-timeout' in out and time.monotonic()-before < 5,out
    key=out.split()[1]
    for _ in range(2):
        assert 'unknown process-1' in call([cli,'resume',key],3)
    assert (repo/'escaped').read_bytes()==b'x'
    print('PASS detached pipe holder, bounded join and no repeat on recovery')
