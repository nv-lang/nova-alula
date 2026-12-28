"""Independent checks of tools/watch_timers.py against a fake alula CLI (Python stdlib only).

Run from the repository root: python3 -I tools/test_watch_timers.py
The fake CLI records every call and takes its replies from plan files that live
outside .alula, so the supervisor never sees its own test controls.
"""
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

TOOL = Path(__file__).with_name('watch_timers.py').resolve()

FAKE = '''#!%(python)s
import os, signal, sys, time
scratch = %(scratch)r
name = sys.argv[2]
call = os.path.join(scratch, name + '.plan')
with open(os.path.join(scratch, 'calls.log'), 'a') as log:
    log.write('%%f %%s start %%d\\n' %% (time.time(), name, os.getpid()))
step = 'ok'
if os.path.exists(call):
    with open(call) as source:
        lines = source.read().splitlines()
    if lines:
        step = lines.pop(0)
        with open(call, 'w') as target:
            target.write('\\n'.join(lines))
kind, _, argument = step.partition(' ')
if kind == 'secret':
    print(os.environ.get('ALULA_SECRET', 'no-secret'))
    sys.exit(0)
if kind == 'env':
    with open(os.path.join(scratch, name + '.env'), 'w') as target:
        target.write('\\n'.join(sorted(os.environ)))
    sys.exit(0)
if kind == 'sleep':
    time.sleep(float(argument))
    sys.exit(0)
if kind == 'kill':
    os.kill(os.getpid(), signal.SIGTERM)
if kind == 'busy':
    time.sleep(float(argument or 0))
    sys.exit(4)
if kind == 'flood':
    sys.stderr.write('x' * 2000000)
    sys.stderr.flush()
    print('wake 9000000000000')
    sys.exit(3)
if kind == 'pending':
    print('wake ' + argument if argument else 'pending')
    sys.exit(3)
if kind == 'rc':
    print('noise on stdout')
    sys.stderr.write('alula: broken\\nstate\\n')
    sys.exit(int(argument))
sys.exit(0)
'''


def tree(root):
    """Bytes of every regular file under root, by relative path."""
    found = {}
    for base, dirs, files in os.walk(root):
        for name in files:
            path = Path(base) / name
            found[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
        for name in dirs:
            path = Path(base) / name
            found[str(path.relative_to(root)) + '/'] = 'dir'
    return found


class WatchTimers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.work = self.base / 'private'
        self.scratch = self.base / 'scratch'
        (self.work / '.alula').mkdir(parents=True)
        self.scratch.mkdir()
        self.cli = self.base / 'alula'
        self.cli.write_text(FAKE % {'python': sys.executable, 'scratch': str(self.scratch)})
        self.cli.chmod(0o755)
        self.output = None

    def instance(self, name, plan=''):
        folder = self.work / '.alula' / name
        folder.mkdir()
        (folder / 'machine.alula.json').write_text('# machine: timer\n')
        (folder / 'journal.md').write_text('')
        (self.scratch / f'{name}.plan').write_text(plan)
        return folder

    def calls(self):
        path = self.scratch / 'calls.log'
        return [line.split() for line in path.read_text().splitlines()] if path.exists() else []

    def polled(self):
        return [call[1] for call in self.calls()]

    def run_tool(self, *options, env=None):
        full = dict(os.environ, ALULA_SECRET='s3cr3t-token', HOME='/nonexistent-home')
        full.update(env or {})
        return subprocess.run([sys.executable, '-I', str(TOOL), str(self.cli), *options],
                              cwd=self.work, env=full, capture_output=True, text=True, timeout=60)

    def start_tool(self, *options):
        full = dict(os.environ, ALULA_SECRET='s3cr3t-token')
        proc = subprocess.Popen([sys.executable, '-I', str(TOOL), str(self.cli), *options],
                                cwd=self.work, env=full, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True)

        def close():
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.stderr.close()
        self.addCleanup(close)
        return proc

    def wait_log(self, proc, needle, limit=15.0):
        """Wait until a line with the needle appears on stdout; return the lines seen so far."""
        import selectors
        lines = []
        selector = selectors.DefaultSelector()
        selector.register(proc.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + limit
        buffer = ''
        while time.monotonic() < deadline:
            for _, _ in selector.select(0.05):
                chunk = os.read(proc.stdout.fileno(), 65536).decode('utf-8', 'replace')
                if not chunk:
                    break
                buffer += chunk
                while '\n' in buffer:
                    lines.append(buffer.split('\n', 1)[0])
                    buffer = buffer.split('\n', 1)[1]
            if any(needle in line for line in lines):
                return lines
        self.fail(f'"{needle}" not seen in log: {lines}')

    def test_once_polls_each_valid_instance_exactly_once_and_touches_nothing(self):
        self.instance('b-second', 'pending 5000000000000')
        self.instance('a-first', 'rc 0')
        self.instance('c-third', 'busy 0')
        self.instance('d-fourth', 'rc 7')
        self.instance('e-fifth', 'secret')
        # Not candidates: a symlink, a file, a lock entry, a broken name, a directory without the machine.
        (self.work / '.alula' / 'link').symlink_to(self.work / '.alula' / 'a-first', target_is_directory=True)
        (self.work / '.alula' / 'i-1').mkdir()
        (self.work / '.alula' / 'file').write_text('x')
        (self.work / '.alula' / 'bad name').mkdir()
        (self.work / '.alula' / 'bad name' / 'machine.alula.json').write_text('')
        (self.work / '.alula' / '.lock').mkdir()
        before = tree(self.work)
        result = self.run_tool('--once')
        self.assertEqual(result.returncode, 1, result.stderr)  # d-fourth failed
        self.assertEqual(sorted(self.polled()), ['a-first', 'b-second', 'c-third', 'd-fourth', 'e-fifth'])
        self.assertEqual(tree(self.work), before)
        for needle in ('done a-first', 'pending b-second until 5000000000000', 'busy c-third',
                       'error d-fourth rc 7', 'done e-fifth'):
            self.assertIn(needle, result.stdout)
        self.assertNotIn('s3cr3t', result.stdout + result.stderr)

    def test_once_passes_the_environment_to_the_trusted_cli_and_logs_no_value(self):
        self.instance('one', 'env')
        result = self.run_tool('--once')
        self.assertEqual(result.returncode, 0, result.stderr)
        # The CLI filters the environment for its own children; the supervisor adds nothing and logs no output.
        names = (self.scratch / 'one.env').read_text().split()
        self.assertIn('ALULA_SECRET', names)
        self.assertIn('HOME', names)
        self.assertEqual(result.stdout.split('\n', 1)[0].split(' ', 1)[1], 'done one')
        self.assertNotIn('s3cr3t', result.stdout + result.stderr)

    def test_wake_line_is_exact(self):
        self.instance('lf', 'pending 5000000000000')
        self.instance('garbage', 'rc 3')
        result = self.run_tool('--once')
        self.assertIn('pending lf until 5000000000000', result.stdout)
        self.assertIn('error garbage unrecognized pending output', result.stdout)

    def test_once_exit_code_reports_errors(self):
        self.instance('fine', 'ok')
        self.assertEqual(self.run_tool('--once').returncode, 0)
        self.instance('broken', 'rc 7')
        self.assertEqual(self.run_tool('--once').returncode, 1)
        self.instance('signalled', 'kill')
        result = self.run_tool('--once')
        self.assertEqual(result.returncode, 1)
        self.assertIn('error signalled killed by signal 15', result.stdout)

    def test_marker_file_may_be_json(self):
        json = self.work / '.alula' / 'j'
        json.mkdir()
        (json / 'machine.alula.json').write_text('{}')
        self.assertEqual(self.run_tool('--once').returncode, 0)
        self.assertEqual(self.polled(), ['j'])

    def test_pending_without_term_and_unrecognized_output(self):
        self.instance('plain', 'pending')
        self.instance('odd', 'rc 3')
        result = self.run_tool('--once')
        self.assertIn('pending plain without term', result.stdout)
        self.assertIn('error odd unrecognized pending output', result.stdout)

    def test_workers_bound_the_number_of_pollers_in_flight(self):
        for index in range(6):
            self.instance(f'i-{index}', 'sleep 0.5')
        result = self.run_tool('--once', '--workers', '2')
        self.assertEqual(result.returncode, 0, result.stderr)
        spans = [(float(call[0]), float(call[0]) + 0.5) for call in self.calls()]
        overlaps = [sum(1 for begin, end in spans if begin <= mid < end)
                    for mid in [(a + b) / 2 for a, b in spans]]
        self.assertEqual(max(overlaps), 2, spans)
        self.assertEqual(len(spans), 6)
        self.assertEqual(sorted(self.polled()), [f'i-{index}' for index in range(6)])

    def test_loop_wakes_at_the_cached_term_without_a_restart(self):
        wake = int(time.time() * 1000) + 1500
        self.instance('wake', f'pending {wake}\nok')
        proc = self.start_tool('--interval-ms', '2000', '--workers', '4')
        lines = self.wait_log(proc, 'done wake')
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        self.assertEqual(proc.returncode, 143, proc.stderr.read())
        # One pending poll, then the next poll right at the term, before the interval elapsed.
        self.assertEqual(len(self.calls()), 2)
        late = float(self.calls()[1][0]) * 1000 - wake
        self.assertLess(late, 400)
        self.assertGreater(late, -20)
        self.assertTrue(any('pending wake until' in line for line in lines), lines)

    def test_loop_polls_a_busy_instance_again_on_the_next_scan(self):
        self.instance('busy', 'busy 0\nbusy 0\nok')
        proc = self.start_tool('--interval-ms', '100')
        lines = self.wait_log(proc, 'done busy')
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        self.assertEqual(self.polled()[:3], ['busy', 'busy', 'busy'])
        self.assertEqual([line.split(' ', 2)[1] for line in lines[:3]], ['busy', 'busy', 'done'], lines)

    def test_removed_directory_drops_its_cached_wake(self):
        wake = int(time.time() * 1000) + 60000
        folder = self.instance('gone', f'pending {wake}')
        proc = self.start_tool('--interval-ms', '100')
        self.wait_log(proc, 'pending gone until')
        shutil.rmtree(folder)
        # A stale hint for a gone directory would pin the loop at zero sleep and burn the CPU.
        cpu = lambda: sum(float(v) for v in Path(f'/proc/{proc.pid}/stat').read_text().split(')')[1].split()[11:13])
        time.sleep(0.3)
        used = cpu()
        time.sleep(0.6)
        self.assertLess(cpu() - used, 0.15)
        self.instance('fresh', 'ok')
        self.wait_log(proc, 'done fresh')
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)

    def test_loop_sees_a_new_instance_without_being_restarted(self):
        self.instance('first', 'pending')
        proc = self.start_tool('--interval-ms', '100')
        self.wait_log(proc, 'pending first')
        self.instance('later', 'ok')
        self.wait_log(proc, 'done later')
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        self.assertIn('later', self.polled())

    def test_error_backs_off_per_instance(self):
        self.instance('sick', 'rc 7\nrc 7\nrc 7\nrc 7\nrc 7\nrc 7')
        self.instance('well', 'ok')
        proc = self.start_tool('--interval-ms', '100')
        lines = self.wait_log(proc, 'retry in 0.8s')
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        # 0.2, 0.4 and 0.8 seconds of backoff: a failing instance never floods the log.
        self.assertEqual([line.split(' ', 1)[1] for line in lines if ' sick ' in line][:3],
                         ['error sick rc 7; retry in 0.2s',
                          'error sick rc 7; retry in 0.4s',
                          'error sick rc 7; retry in 0.8s'], lines)
        # A settled instance is logged once and rechecked slowly, never again at the interval.
        self.assertEqual(sum('done well' in line for line in lines), 1, lines)
        self.assertEqual(self.polled().count('well'), 1)

    def test_sigterm_stops_the_running_poller_and_no_lock_holder_survives(self):
        self.instance('long', 'sleep 30')
        proc = self.start_tool()
        deadline = time.monotonic() + 10
        while not self.calls() and time.monotonic() < deadline:
            time.sleep(0.02)
        child = int(self.calls()[0][3])
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=15)
        self.assertEqual(proc.returncode, 143)
        self.assertIn('stopped by signal', proc.stdout.read())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail('the poller outlived the supervisor')

    def test_sigint_stops_the_supervisor_with_130(self):
        self.instance('idle', 'pending')
        proc = self.start_tool()
        self.wait_log(proc, 'pending idle')
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=15)
        self.assertEqual(proc.returncode, 130, proc.stderr.read())

    def test_killed_supervisor_does_not_orphan_its_poller(self):
        self.instance('long', 'sleep 30')
        proc = self.start_tool()
        deadline = time.monotonic() + 10
        while not self.calls() and time.monotonic() < deadline:
            time.sleep(0.02)
        child = int(self.calls()[0][3])
        proc.kill()
        proc.wait(timeout=15)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail('the poller outlived a SIGKILLed supervisor')

    def test_chatty_poller_is_bounded_and_not_hung(self):
        self.instance('loud', 'flood 0.3')
        started = time.monotonic()
        result = self.run_tool('--once')
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('pending loud until 9000000000000', result.stdout)
        self.assertLess(len(result.stdout), 100000)

    def test_usage_errors(self):
        self.assertEqual(self.run_tool('--interval-ms', '0').returncode, 2)
        self.assertEqual(self.run_tool('--workers', '0').returncode, 2)
        self.assertEqual(self.run_tool('--workers', '65').returncode, 2)
        self.assertEqual(self.run_tool('--interval-ms', 'x').returncode, 2)
        missing = self.base / 'missing' / 'alula'
        result = subprocess.run([sys.executable, '-I', str(TOOL), str(missing), '--once'],
                                cwd=self.work, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        relative = subprocess.run([sys.executable, '-I', str(TOOL), 'alula', '--once'],
                                  cwd=self.work, capture_output=True, text=True)
        self.assertEqual(relative.returncode, 2)
        self.assertEqual(self.polled(), [])

    def test_symlinked_or_missing_root_is_refused(self):
        elsewhere = self.base / 'elsewhere'
        elsewhere.mkdir()
        real = self.work / '.alula'
        real.rename(elsewhere / '.alula')
        real.symlink_to(elsewhere / '.alula', target_is_directory=True)
        self.assertEqual(self.run_tool('--once').returncode, 2)
        real.unlink()
        self.assertEqual(self.run_tool('--once').returncode, 2)
        self.assertEqual(self.polled(), [])


if __name__ == '__main__':
    unittest.main()
