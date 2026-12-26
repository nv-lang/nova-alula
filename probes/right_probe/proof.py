"""Linux. No external service. Each subprocess opens its own authority lock."""
from pathlib import Path
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()


def control(owner, expected, generation="7"):
    result = subprocess.check_output(
        [binary, "revoke", owner, generation, "-1", "owner", "-"], timeout=4)
    assert result.strip() == expected, result


def attempt(owner, instance, barrier, expected, generation="7"):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname()) as outbound:
            outbound.setblocking(False)
            fd = outbound.fileno()
            child = subprocess.Popen(
                [binary, "issue", owner, generation, str(fd), instance, barrier],
                stdout=subprocess.PIPE, pass_fds=(fd,))
        with listener.accept()[0] as peer:
            peer.settimeout(4)
            try:
                if barrier != "-":
                    deadline = time.monotonic() + 4
                    while True:
                        pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
                        if pid:
                            assert os.WIFSTOPPED(status), status
                            break
                        if time.monotonic() > deadline:
                            raise TimeoutError("no barrier")
                        time.sleep(.01)
                    if barrier in ("before", "after"):
                        control(owner, b"revoked")
                        attempt(owner, "B", "-", b"denied")
                    else:
                        control(owner, b"busy")
                        attempt(owner, "B", "-", b"busy")
                    child.send_signal(signal.SIGCONT)
                output, _ = child.communicate(timeout=4)
                assert child.returncode == 0 and output.strip() == expected, output
                chunks = []
                while data := peer.recv(4096):
                    chunks.append(data)
                wire = b"".join(chunks)
                if expected == b"issued":
                    assert wire == (f"GET /{instance} HTTP/1.1\r\nHost: localhost\r\n"
                                    "Connection: close\r\n\r\n").encode(), wire
                else:
                    assert not wire, wire
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()


for point in ("before", "inside", "after"):
    with tempfile.TemporaryDirectory() as owner:
        state = Path(owner, "right")
        attempt(owner, "A", "-", b"denied")
        state.write_bytes(b"grant 7\n")
        attempt(owner, "A", "-", b"denied", "6")
        control(owner, b"denied", "6")
        attempt(owner, "A", point, b"issued" if point != "before" else b"denied")
        if point == "inside":
            control(owner, b"revoked")
        assert state.read_bytes() == b"revoked\n"
        attempt(owner, "B", "-", b"denied")
        print("PASS", point)
