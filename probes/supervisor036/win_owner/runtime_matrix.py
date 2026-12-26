"""Destructive fault injection only into temporary runtime copies, never the SDK."""
from pathlib import Path
import _winapi as win
import argparse
import os
import shutil
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SYMBOL = b"nova_proc_group_job_list_v1"


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def change(source, before, after):
    check(source.count(before) == 1, "runtime has changed; review injection point")
    return source.replace(before, after)


def build(nova, runtime, work, source, output, reject=False):
    env = dict(os.environ, NOVA_RT_DIR=str(runtime))
    proc = sp.run([nova, "build", source, "-o", output, "--toolchain", "clang"],
                  cwd=work, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, timeout=600)
    if reject:
        check(proc.returncode != 0 and not output.exists()
              and b"undefined symbol: " + SYMBOL in proc.stdout, proc.stdout[-2000:])
    else:
        check(proc.returncode == 0 and output.exists(), proc.stdout[-2000:])


def run_owner(exe, folder, variant):
    folder.mkdir()
    with sp.Popen([exe, sys.executable, __file__, folder],
                  stdout=sp.PIPE, stderr=sp.PIPE) as host:
        handles = []
        try:
            if variant == "denied":
                out, err = host.communicate(timeout=10)
                check(host.returncode != 0 and b"start failed" in out + err, (out, err))
                check(not list(folder.iterdir()), "payload ran before job confirmation")
                return
            deadline = time.monotonic() + 8
            for name in ("child", "leaf"):
                path = folder / name
                while not path.exists():
                    if host.poll() is not None:
                        raise RuntimeError((name, host.returncode, host.communicate()))
                    check(time.monotonic() < deadline, name)
                    time.sleep(.01)
                handles.append(win.OpenProcess(0x00100000, False, int(path.read_bytes())))
            # Even the delayed implementation must have had time to assign the parent.
            time.sleep(1.5)
            check(all(win.WaitForSingleObject(h, 0) == 258 for h in handles), "early exit")
            host.kill()
            host.wait(timeout=5)
            check(win.WaitForSingleObject(handles[0], 3000) == 0, "parent survived")
            result = win.WaitForSingleObject(handles[1], 1500)
            check(result == (258 if variant == "late" else 0), (variant, result))
            check(win.WaitForSingleObject(handles[1], 12000) == 0, "fixture still running")
        finally:
            if host.poll() is None:
                host.kill()
            host.communicate(timeout=15)
            for h in handles:
                win.CloseHandle(h)


def worker(role, folder):
    if role == "child":
        proc = sp.Popen([sys.executable, "-I", __file__, "leaf", folder])
    tmp = folder / (role + ".tmp")
    tmp.write_text(str(os.getpid()), encoding="ascii")
    tmp.replace(folder / role)
    if role == "child":
        proc.wait(timeout=14)
    else:
        time.sleep(10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--nova", required=True, type=Path)
    parser.add_argument("--nova-repo", required=True, type=Path)
    args = parser.parse_args()
    nova = args.nova.resolve(strict=True)
    rt = Path(os.environ["NOVA_RT_DIR"]).resolve(strict=True)
    current = (rt / "process.c").read_bytes()
    check(SYMBOL in current, "expected fixed Nova runtime")
    old = sp.check_output(["git", "-C", args.nova_repo, "show",
                           "oracle-v0.1.19:compiler-codegen/nova_rt/process.c"])
    delayed = change(old, b"if (c->group) _pc_assign_job(c);",
                     b"if (c->group) { Sleep(1000); _pc_assign_job(c); }")
    denied = change(current, b"if (!member) { rc = UV_EPERM;",
                    b"if (1) { rc = UV_EPERM;")
    with tempfile.TemporaryDirectory(prefix="alula-abi-") as tmp:
        base = Path(tmp)
        runtime = base / "nova_rt"
        shutil.copytree(rt, runtime)
        for name, code in (("current", current), ("denied", denied), ("late", delayed)):
            work = base / name
            work.mkdir()
            for item in ("main.nv", "nova.toml"):
                shutil.copyfile(HERE / item, work / item)
            (runtime / "process.c").write_bytes(code)
            exe = work / "owner.exe"
            build(nova, runtime, work, "main.nv", exe)
            run_owner(exe, work / "events", name)
            print("PASS", name, flush=True)
        (runtime / "process.c").write_bytes(old)
        build(nova, runtime, REPO, "src/alula.nv", base / "unsupported.exe", reject=True)
        print("PASS old runtime rejected by linker")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("child", "leaf"):
        worker(sys.argv[1], Path(sys.argv[2]))
    else:
        main()
