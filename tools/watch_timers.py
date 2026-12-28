#!/usr/bin/env python3
"""Linux supervisor that wakes the timers of every alula instance in the private cwd.

Usage: python3 tools/watch_timers.py /abs/alula [--once] [--interval-ms N] [--workers N]

The supervisor only scans `.alula` and runs `alula poll-timer ID`. It never
reads or writes instance state itself. The native command inspects the
instance under its lock and advances only the sole open timer.

    rc 0  skipped or completed      rc 3  pending, stdout exactly `wake <UNIX_MS>\n` or `pending`
    rc 4  busy                      other  error

Exit status: 0 in the loop or when `--once` saw no error, 1 when `--once` saw
an error or a timeout, 2 for a usage error, 130 after SIGINT, 143 after SIGTERM.
The supervisor is single threaded: the pollers are served by one selector loop,
so no fork happens while another thread runs.
"""
import argparse
import ctypes
import errno
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
from collections import deque
import time

NAME = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
ROOT = '.alula'
MAX_OUTPUT = 64 * 1024
CALL_TIMEOUT = 30.0
MAX_BACKOFF = 300.0
LEAD_MS = 5
DONE_RECHECK = 5.0
BUSY_RETRY = 0.2
PR_SET_PDEATHSIG = 1
MARKERS = ('machine.alula.json', 'inst.journal')


def usage(message):
    print(f'watch_timers: {message}', file=sys.stderr, flush=True)
    return 2


def bounded_number(text, low, high, label):
    if not text.isdigit() or not low <= int(text) <= high:
        raise ValueError(f'{label} must be an integer from {low} to {high}')
    return int(text)


def child_setup(parent):
    # Runs in the child before the command starts. Own process group: a stop of
    # the supervisor never leaves a poller that keeps the instance lock, and the
    # kernel kills the poller if the supervisor itself is killed.
    os.setsid()
    if ctypes.CDLL(None).prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0) or os.getppid() != parent:
        os._exit(125)


def candidates(root):
    """Real instance directories directly under .alula, sorted for a stable order."""
    try:
        if not stat.S_ISDIR(os.lstat(root).st_mode) or os.lstat(root).st_uid != os.getuid():
            raise PermissionError("unsafe instance root")
        with os.scandir(root) as entries:
            found = []
            for entry in entries:
                try:
                    if not NAME.fullmatch(entry.name):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if not stat.S_ISDIR(info.st_mode):
                        continue
                    if not any(os.path.isfile(os.path.join(root, entry.name, mark)) for mark in MARKERS):
                        continue
                    found.append(entry.name)
                except OSError:
                    continue
            return sorted(found)
    except OSError as exc:
        raise SystemExit(f"cannot scan {root}: {exc}")


def wake_of(stdout):
    """Exactly `wake <digits>` with an optional LF, or `pending`; anything else is an error."""
    text = stdout.decode('utf-8', 'replace')
    if text.endswith('\n'):
        text = text[:-1]
    if text == 'pending':
        return None
    found = re.fullmatch(r'wake ([0-9]{1,20})', text)
    if found:
        return int(found.group(1)) / 1000.0
    raise ValueError('unrecognized pending output')


class Supervisor:
    def __init__(self, cli, interval, workers, log):
        self.cli = cli
        self.interval = interval
        self.workers = workers
        self.log = log
        self.stop = False
        self.children = set()
        self.flight = {}       # id -> its running poller
        self.wake = {}         # id -> earliest known wake, seconds
        self.retry = {}        # id -> not before, seconds (busy, error or settled)
        self.backoff = {}      # id -> seconds
        self.total = {'done': 0, 'pending': 0, 'busy': 0, 'error': 0, 'timeout': 0}
        self.state = {}       # id -> last verdict, so a settled instance is logged once
        self.selector = selectors.DefaultSelector()

    def start(self, name):
        """Launch one poll-timer in its own process group. The trusted CLI receives the full\n        environment and filters it itself for the pinned Process env.inherit; nothing is logged."""
        try:
            proc = subprocess.Popen(
                [self.cli, 'poll-timer', name],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                close_fds=True, preexec_fn=lambda pid=os.getpid(): child_setup(pid),
            )
        except OSError as error:
            self.failed(name, time.monotonic(), f'cannot start: {error.strerror or error}')
            return
        flight = {'proc': proc, 'out': bytearray(), 'err': bytearray(), 'deadline': time.monotonic() + CALL_TIMEOUT,
                  'cut': False, 'open': 2}
        self.flight[name] = flight
        self.children.add(proc)
        for stream, cap in ((proc.stdout, MAX_OUTPUT), (proc.stderr, 2048)):
            os.set_blocking(stream.fileno(), False)
            self.selector.register(stream, selectors.EVENT_READ, (name, stream, cap))

    def finish(self, name):
        flight = self.flight.pop(name)
        proc = flight['proc']
        for stream in (proc.stdout, proc.stderr):
            try:
                self.selector.unregister(stream)
            except (KeyError, ValueError):
                pass
            stream.close()
        self.children.discard(proc)
        return proc, bytes(flight['out']), bytes(flight['err']) + (b'\n[truncated]' if flight['cut'] else b'')

    def tick(self):
        """Serve every in-flight poller: collect bounded output, notice exits, apply the timeout."""
        for key, _ in self.selector.select(0.02):
            name, stream, cap = key.data
            flight = self.flight[name]
            try:
                chunk = os.read(stream.fileno(), 65536)
            except BlockingIOError:
                continue
            except OSError:
                chunk = b''
            target = flight['out'] if stream is flight['proc'].stdout else flight['err']
            if chunk:
                room = cap - len(target)
                target.extend(chunk[:max(room, 0)])
                if len(chunk) > room:
                    flight['cut'] = True
            else:
                self.selector.unregister(stream)
                flight['open'] -= 1
        now = time.monotonic()
        for name, flight in list(self.flight.items()):
            proc = flight['proc']
            code = proc.poll()
            if code is None or flight['open']:
                # Output is complete only after both pipes reach EOF.
                if now > flight['deadline']:
                    self.kill(proc, signal.SIGKILL)
                    proc.wait()
                    self.finish(name)
                    self.total['timeout'] += 1
                    self.failed(name, now, f'timeout after {CALL_TIMEOUT:g}s')
                continue
            _, out, err = self.finish(name)
            if code < 0:
                self.failed(name, now, f'killed by signal {-code}')
            else:
                self.classify(name, code, out, err)

    def kill(self, proc, sig):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass

    def classify(self, name, code, out, err):
        now = time.monotonic()
        # Never forward a command payload or diagnostic to the supervisor log.
        if code == 0:
            self.wake.pop(name, None)
            self.backoff.pop(name, None)
            # Skipped or completed: nothing is open now, so a slow recheck is enough.
            self.retry[name] = now + max(self.interval, DONE_RECHECK)
            if self.state.get(name) != 'done':
                self.log(f'done {name}')
            self.state[name] = 'done'
            self.total['done'] += 1
        elif code == 3:
            self.backoff.pop(name, None)
            self.retry.pop(name, None)
            try:
                wake = wake_of(out)
            except ValueError:
                self.failed(name, now, 'unrecognized pending output')
                return
            if wake is None:
                self.wake.pop(name, None)
            else:
                self.wake[name] = wake
            self.state[name] = 'pending'
            self.total['pending'] += 1
            self.log(f'pending {name} ' + ('without term' if wake is None else f'until {int(wake * 1000)}'))
        elif code == 4:
            self.wake.pop(name, None)
            self.retry[name] = now + min(self.interval, BUSY_RETRY)
            self.state[name] = 'busy'
            self.total['busy'] += 1
            self.log(f'busy {name}')
        else:
            self.state[name] = 'error'
            self.failed(name, now, f'rc {code}')

    def failed(self, name, now, detail):
        self.wake.pop(name, None)
        delay = min(self.backoff.get(name, self.interval) * 2, MAX_BACKOFF)
        self.backoff[name] = delay
        self.retry[name] = now + delay
        self.total['error'] += 1
        self.log(f'error {name} {detail}; retry in {delay:g}s')

    def rest(self):
        """Seconds until the next scan: the interval, the earliest wake or the earliest retry."""
        now = time.monotonic()
        wall = time.time()
        delay = self.interval
        for wake in self.wake.values():
            delay = min(delay, max(wake - LEAD_MS / 1000.0 - wall, 0.0))
        for until in self.retry.values():
            delay = min(delay, max(until - now, 0.0))
        return delay

    def scan(self):
        """One pass over the root: at most `workers` pollers in flight, a newcomer takes a free slot."""
        found = set(candidates(ROOT))
        # A directory that disappeared takes its cached wake, backoff and verdict with it.
        for book in (self.wake, self.retry, self.backoff, self.state):
            for name in [name for name in book if name not in found and name not in self.flight]:
                del book[name]
        queue = deque(sorted(found, key=lambda key: (self.wake.get(key, float("inf")), key)))
        seen = len(queue)
        while queue or self.flight:
            if self.stop:
                return seen
            now = time.monotonic()
            while queue and len(self.flight) < self.workers:
                name = queue.popleft()
                if self.retry.get(name, 0) <= now and not self.stop:
                    self.start(name)
            self.tick()
        return seen

    def run(self, once):
        try:
            if once:
                self.scan()
                return 1 if self.total['error'] or self.total['timeout'] else 0
            while not self.stop:
                self.scan()
                # The root is rescanned at the interval, so new instances appear without a restart.
                until = time.monotonic() + self.rest()
                while not self.stop and time.monotonic() < until:
                    time.sleep(max(0, min(0.1, until - time.monotonic())))
        finally:
            self.stop_children()
            self.selector.close()
        return 0

    def stop_children(self):
        """SIGTERM every running poller, then SIGKILL after the grace period; never orphan a lock holder."""
        live = [p for p in self.children if p.poll() is None]
        for proc in live:
            self.kill(proc, signal.SIGTERM)
        deadline = time.monotonic() + 5.0
        for proc in live:
            try:
                proc.wait(timeout=max(deadline - time.monotonic(), 0.0))
            except subprocess.TimeoutExpired:
                self.kill(proc, signal.SIGKILL)
                proc.wait()
        for name in list(self.flight):
            self.finish(name)


def main(argv):
    parser = argparse.ArgumentParser(prog='watch_timers.py', description='Wake the open timers of every instance in ./.alula.')
    parser.add_argument('cli')
    parser.add_argument('--once', action='store_true', help='scan one time and exit')
    parser.add_argument('--interval-ms', default='1000')
    parser.add_argument('--workers', default='4')
    options = parser.parse_args(argv)
    try:
        interval = bounded_number(options.interval_ms, 50, 3600000, '--interval-ms') / 1000.0
        workers = bounded_number(options.workers, 1, 64, '--workers')
    except ValueError as error:
        return usage(str(error))
    cli = options.cli
    if not (os.path.isabs(cli) and os.path.isfile(cli) and os.access(cli, os.X_OK)):
        return usage('the first argument must be an absolute path to the executable alula CLI')
    try:
        info = os.lstat(ROOT)
    except OSError as error:
        return usage(f'cannot read {ROOT} in {os.getcwd()}: {error.strerror}')
    if not stat.S_ISDIR(info.st_mode):
        return usage(f'{ROOT} must be a real directory, not a symlink')
    if os.getuid() != info.st_uid:
        return usage(f'{ROOT} belongs to another user')
    if sys.platform != 'linux':
        return usage('Linux only')
    log = lambda message: print(f'{int(time.time() * 1000)} {message}', flush=True)
    supervisor = Supervisor(cli, interval, workers, log)

    def request(signum, _frame):
        supervisor.stop = True

    received = []
    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, lambda signum, _frame: (received.append(signum), request(signum, _frame)))
    code = supervisor.run(options.once)
    if received:
        log(f'stopped by signal {received[0]}')
        return 128 + received[0]
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
