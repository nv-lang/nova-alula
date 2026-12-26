"""Windows crash test. No service, process enumeration or network required."""
from pathlib import Path
import _winapi as win
import os
import subprocess
import sys
import tempfile
import time


def publish(folder, name):
    tmp = folder / (name + ".tmp")
    tmp.write_text(str(os.getpid()), encoding="ascii")
    tmp.replace(folder / name)


def worker(role, folder):
    if role == "child":
        proc = subprocess.Popen([sys.executable, "-I", __file__, "leaf", str(folder)])
        publish(folder, role)
        proc.wait(timeout=25)
    else:
        publish(folder, role)
        time.sleep(20)


def check(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def run(owner):
    with tempfile.TemporaryDirectory(prefix="nova job test ") as root:
        hosts = []
        handles = []
        try:
            for index in range(2):
                directory = Path(root) / str(index)
                directory.mkdir()
                host = subprocess.Popen([owner, sys.executable, str(Path(__file__).resolve()), str(directory)])
                hosts.append(host)
                until = time.monotonic() + 8
                for role in ("child", "leaf"):
                    file = directory / role
                    while not file.exists():
                        check(host.poll() is None and time.monotonic() < until, "missing " + role)
                        time.sleep(.01)
                    handles.append(win.OpenProcess(0x00100000, False, int(file.read_bytes())))
            check(all(win.WaitForSingleObject(h, 0) == 258 for h in handles), "premature exit")
            for index, host in enumerate(hosts):
                check(host.poll() is None, "owner already exited")
                host.kill()
                host.wait(timeout=3)
                for h in handles[index*2:index*2+2]:
                    check(win.WaitForSingleObject(h, 3000) == 0, "orphan after owner crash")
                for h in handles[index*2+2:]:
                    check(win.WaitForSingleObject(h, 0) == 258, "other job was killed")
        finally:
            for host in hosts:
                if host.poll() is None:
                    host.kill()
                host.wait(timeout=3)
            for h in handles:
                win.CloseHandle(h)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("child", "leaf"):
        worker(sys.argv[1], Path(sys.argv[2]))
    else:
        for i in range(5):
            run(str(Path(sys.argv[1]).resolve()))
            print("PASS independent job trees", i + 1)
