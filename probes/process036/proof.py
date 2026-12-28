import hashlib, json, os, subprocess as sp, sys, tempfile
from pathlib import Path

cli = Path(sys.argv[1]).resolve()
here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root/'repo'
    sp.run(['git','init','-q',repo],check=True)
    (repo/'untracked').touch()
    grant = dict(program='/usr/bin/git',argv=['status','--short'],folder=str(repo),stdin='')
    def configure(spec, env=None):
        profile = dict(spec, lifetime='foreground')
        if env is not None:
            profile["env"] = env
        body = json.dumps(profile).encode()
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
    def refused_input(spec, reason):
        """A start refused for its input: nothing is launched and the tree is not touched."""
        configure(spec)
        before=sorted(p.name for p in repo.iterdir())
        p=sp.run(start(spec),cwd=root,capture_output=True,text=True,timeout=12)
        assert p.returncode==1 and reason in p.stderr,(p.returncode,p.stdout,p.stderr)
        events=[json.loads(line)['event'] for line in
                (root/'.alula'/p.stdout.split()[1]/'inst.events').read_text().splitlines()]
        assert events[-1]['code']=='machine_finished',events
        assert not (root/'.alula'/p.stdout.split()[1]/'inst.journal').exists(),events
        assert sorted(p.name for p in repo.iterdir())==before
        return events
    configure(grant)
    invariant={'code':'input_rejected','params':{'reason':'invariant','index':'0'}}
    assert invariant in refused_input(dict(grant,program=''),'input rejected: invariant 0')
    assert invariant in refused_input(dict(grant,folder=''),'input rejected: invariant 0')
    print('PASS empty program and empty folder refused before any launch')
    configure(grant)
    out=call(start(grant))
    print(out)
    assert b'?? untracked\n'.hex() in out
    key=out.split()[1]
    (repo/'other').touch()
    assert call([cli,'resume',key])==out
    # The input passes the invariants: the grant alone refuses this argv, after the input is accepted.
    unauthorized=sp.run(start(dict(grant,argv=['clean','-fd'])),cwd=root,capture_output=True,text=True,timeout=12)
    assert unauthorized.returncode==1 and 'input rejected' not in unauthorized.stderr,unauthorized.stderr
    assert (repo/'untracked').exists()
    home = str(root / "nova home")
    (root / "nova home").mkdir()
    env_check = dict(grant, program="/usr/bin/python3", argv=[
        "-c", "import os; from pathlib import Path; "
        "Path('env-runs').open('a').write('x'); "
        "print(os.getenv('NOVA_HOME', 'missing')); "
        "assert 'ALULA_PARENT_ONLY' not in os.environ",
    ])
    os.environ["ALULA_PARENT_ONLY"] = "parent"
    os.environ["NOVA_HOME"] = str(root / "inherited-home")
    configure(env_check)
    assert call(start(env_check)).splitlines()[-1] == b"missing\n".hex()
    configure(env_check, {"set": {"NOVA_HOME": home}})
    received = call(start(env_check))
    assert received.splitlines()[-1] == (home + "\n").encode().hex()
    assert call([cli, "resume", received.split()[1]]) == received
    grant_file = root / "grant.json"
    changed = json.loads(grant_file.read_bytes())
    changed["env"]["set"]["NOVA_HOME"] += "-tampered"
    grant_file.write_text(json.dumps(changed))
    call(start(env_check), 1)
    for invalid in (
        {"bad": []}, {"set": {"A": "bad\0"}}, {"set": {"A": 1}},
        {"inherit": ["BAD=KEY"]}, {"inherit": ["9KEY"]}, {"inherit": ["VAR", "VAR"]},
        {"inherit": ["NOVA_HOME"], "set": {"nova_home": "other"}},
        {"optional": ["X"], "set": {"X": ""}}, {"optional": "PATH"},
    ):
        configure(env_check, invalid)
        call(start(env_check), 1)
    assert (repo / "env-runs").read_text() == "xx"
    print("PASS pinned environment, no inheritance, tamper and invalid profiles refused")

    request = dict(grant, program="/usr/bin/python3", argv=[
        "-c", "import os; from pathlib import Path; "
        "Path('runs').open('a').write('x'); "
        "print(os.environ['ALULA_REQUIRED'], os.getenv('ALULA_OPTIONAL', 'absent'), os.environ['FIXED'])",
    ])
    os.environ.pop("ALULA_OPTIONAL", None)
    os.environ.pop("ALULA_REQUIRED", None)
    configure(request, {"inherit": ["ALULA_REQUIRED"], "optional": ["ALULA_OPTIONAL"],
                        "set": {"FIXED": "fixed=value"}})
    call(start(request), 1)
    os.environ["ALULA_REQUIRED"] = "private-value"
    args = start(request)
    prepare = [cli, "prepare", args[2], "--id", "env-case", *args[3:]]
    resume = [cli, "resume", "env-case"]
    assert call(prepare) == ""
    os.environ["ALULA_OPTIONAL"] = ""
    call(prepare, 1)
    call(resume, 1)
    del os.environ["ALULA_OPTIONAL"]
    os.environ["ALULA_REQUIRED"] = "changed-value"
    conflict = sp.run(resume, cwd=root, capture_output=True, timeout=10)
    assert conflict.returncode == 1 and b"ALULA_REQUIRED" in conflict.stderr, conflict
    assert b"changed-value" not in conflict.stderr and not (repo / "runs").exists()
    for path in (root / ".alula" / "env-case").iterdir():
        if path.is_file():
            assert b"private-value" not in path.read_bytes()
    os.environ["ALULA_REQUIRED"] = "private-value"
    reply = call(resume)
    assert reply.splitlines()[-1] == b"private-value absent fixed=value\n".hex()
    del os.environ["ALULA_REQUIRED"]
    assert call(resume) == reply and (repo / "runs").read_text() == "x"
    os.environ["ALULA_REQUIRED"] = "second"
    os.environ["ALULA_OPTIONAL"] = "present"
    assert call(start(request)).splitlines()[-1] == b"second present fixed=value\n".hex()
    print("PASS required, optional, empty vs absent, prepare conflict, restore and completed replay")
    import time, fcntl
    spec=dict(grant,program='/usr/bin/python3',argv=['-c',
        "import time; from pathlib import Path; f=open('count','a'); f.write('x'); "
        "f.close(); Path('ready').touch(); time.sleep(3)"])
    configure(spec)
    store = root / ".alula"
    previous = {d for d in store.iterdir() if d.is_dir()}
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
    created = {d for d in store.iterdir() if d.is_dir()} - previous
    assert len(created) == 1, created
    directory = created.pop()
    journal = (directory / "inst.journal").read_text().splitlines()
    assert journal.count("admit process-1") == 1 and "done process-1" not in journal, journal
    instance = directory.name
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
