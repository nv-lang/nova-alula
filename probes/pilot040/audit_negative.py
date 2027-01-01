"""Negative acceptance suite for audit_commands.py, run as

    python3 -IB audit_negative.py EVIDENCE_DIR CHECK_DIR

EVIDENCE_DIR and CHECK_DIR are a real, completed, positive run and are only
read.  Every corruption is applied to an in-memory copy of the bytes the audit
reads (module `read`, Path.read_text/is_file/is_dir/is_symlink/iterdir are
redirected to the copy); nothing is written anywhere.  The suite first demands
a clean baseline from audit.audit(), then applies one corruption at a time and
demands the failure text that belongs to that corruption.  Exit status: 0 all
corruptions detected, 1 some were not or usage error, 2 invalid baseline.
"""
import contextlib
import io
import json
import locale
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_commands as audit  # noqa: E402  (sibling under test, imported only)

TARGET = 2      # the case every single-case corruption is injected into
OTHER = 4       # a second case, for the cross-case CLI path check
NAME = f"check{TARGET}"
FOREIGN = '4242 execve("/bin/true", ["/bin/true"], 0x7ffc00000000 /* 7 vars */) = 0'

REAL = {name: getattr(Path, name) for name in
        ("read_bytes", "read_text", "is_file", "is_dir", "is_symlink", "iterdir")}


class Skip(Exception):
    """The real evidence has no structure this corruption can edit."""


class Overlay:
    """In-memory replacement tree: path -> bytes, or None for a deleted path."""

    def __init__(self):
        self.data = {}

    def get(self, path):
        path = Path(path)
        if path in self.data:
            if self.data[path] is None:
                raise FileNotFoundError(path)
            return self.data[path]
        return REAL["read_bytes"](path)

    def put(self, path, data):
        self.data[Path(path)] = data

    def delete(self, path):
        self.data[Path(path)] = None

    def jget(self, path):
        return json.loads(self.get(path))

    def jput(self, path, doc):
        self.put(path, json.dumps(doc).encode())

    def lines(self, path):
        return self.get(path).decode().splitlines()

    @contextlib.contextmanager
    def mounted(self):
        ov = self

        def read_text(self, encoding=None, errors="strict"):
            return ov.get(self).decode(encoding or locale.getencoding(), errors)

        def is_file(self):
            return ov.data[self] is not None if self in ov.data else REAL["is_file"](self)

        def is_dir(self):
            return False if self in ov.data else REAL["is_dir"](self)

        def is_symlink(self):
            return False if self in ov.data else REAL["is_symlink"](self)

        def iterdir(self):
            if self not in ov.data:
                kept = {p.name: p for p in REAL["iterdir"](self)
                        if ov.data.get(p, b"") is not None}
            else:
                kept = {}
            for path, data in ov.data.items():
                if data is not None and path.parent == self:
                    kept.setdefault(path.name, path)
            return iter(kept.values())

        saved_read = audit.read
        audit.read = lambda path: ov.get(path)
        for name, fn in (("read_text", read_text), ("is_file", is_file), ("is_dir", is_dir),
                         ("is_symlink", is_symlink), ("iterdir", iterdir)):
            setattr(Path, name, fn)
        try:
            yield
        finally:
            audit.read = saved_read
            for name, fn in REAL.items():
                setattr(Path, name, fn)


def flip(data, at):
    """Change one byte without moving any other."""
    return data[:at] + bytes([data[at] ^ 1]) + data[at + 1:]


def line_with(lines, needle):
    for n, line in enumerate(lines):
        if needle in line:
            return n
    raise Skip("no line containing " + needle)


def run(evidence, check_dir):
    audit.failures.clear()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = audit.audit(evidence, check_dir)
    return code, list(audit.failures)


class Suite:
    def __init__(self, evidence, check_dir):
        self.evidence, self.check_dir = evidence, check_dir
        self.case = evidence / NAME
        self.package = self.case / "packed"
        self.inst = self.package / ".alula" / NAME
        self.tests = []
        real = Overlay()
        owner = real.jget(self.case / "owner.json")
        self.grant = owner["grants"][NAME]
        self.slot, self.nova = self.grant["program"], real.get(check_dir / f"{TARGET}.command") \
            .decode().rstrip("\n").split("\t")[2]
        self.define()

    def add(self, title, expect, apply):
        self.tests.append((title, expect, apply))

    def grant_files(self, ov):
        """The three files that carry program/argv, as (path, getter, setter)."""
        yield self.case / "owner.json", lambda d: d["grants"][NAME], None
        yield self.package / "grant.json", lambda d: d["grants"][NAME], None
        yield self.package / "input.json", lambda d: d["checks"][0]["fields"], None

    def edit_pins(self, ov, key, value):
        for path, get, _ in self.grant_files(ov):
            doc = ov.jget(path)
            get(doc)[key] = value
            ov.jput(path, doc)

    def trace(self, ov, label, edit):
        """Replace one trace (list of text lines) in memory."""
        path = self.case / label
        lines = ov.lines(path)
        ov.put(path, ("\n".join(edit(lines)) + "\n").encode())

    def slot_line(self, lines, program):
        return line_with(lines, f'execve("{program}", [')

    def edit_answer(self, ov, edit):
        for label in ("first.out", "repeat.out"):
            path = self.case / label
            ov.put(path, edit(ov.get(path)))

    def edit_report(self, ov, edit):
        def outer(data):
            lines = data.splitlines(keepends=True)
            report = json.loads(lines[2])
            edit(report["fields"])
            lines[2] = json.dumps(report).encode() + b"\n"
            return b"".join(lines)
        self.edit_answer(ov, outer)

    def edit_result(self, ov, edit):
        self.edit_report(ov, lambda r: edit(r["results"][0]["fields"]["outcome"]["fields"]))

    def journal(self, ov, edit):
        path = self.inst / "inst.journal"
        lines = ov.get(path).splitlines(keepends=True)
        ov.put(path, b"".join(edit(lines)))

    def stream(self, ov, which, edit):
        path = self.inst / f"inst.process-1.{which}.v1"
        ov.put(path, edit(ov.get(path)))

    def define(self):
        i, name, add = TARGET, NAME, self.add
        case, package, inst = self.case, self.package, self.inst
        pins = ["owner.json program/argv pin", "packed program/argv pin", "input.json program/argv pin"]
        exec_ok = lambda label: f"{name}: {label} must be exactly one successful launch"

        # --- reference pins in CHECK_DIR -------------------------------------
        add("identity byte flipped", ["identity digest"],
            lambda ov: ov.put(self.check_dir / "identity", flip(ov.get(self.check_dir / "identity"), 0)))
        add("identity program pins", ["program pins"],
            lambda ov: ov.put(self.check_dir / "identity",
                              ov.get(self.check_dir / "identity").replace(b"d8ecb2c7", b"00000000", 1)))
        add("reference command changed", ["command digest"],
            lambda ov: ov.put(self.check_dir / f"{i}.command",
                              flip(ov.get(self.check_dir / f"{i}.command"), 8)))

        def other_cli(ov):
            other = self.evidence / f"check{OTHER}"
            path = other / "first"
            lines = ov.lines(path)
            lines[0] = re.sub(r'^(\d+\s+execve\(")[^"]+(")', r'\1/usr/bin/other\2', lines[0], count=1)
            if lines[0] == ov.lines(path)[0]:
                raise Skip("first line of other case is not an execve line")
            ov.put(path, ("\n".join(lines) + "\n").encode())
        add("second case used another CLI binary",
            ["one CLI path", f"check{OTHER}: first CLI argv"], other_cli)
        add("expected unit differs from check log", ["unexpected compilation unit"],
            lambda ov: ov.put(self.check_dir / f"{i}.log", b"other/unit" + ov.get(self.check_dir / f"{i}.log")))

        def drop_case(ov):
            last = f"check{audit.CASES[-1]}"
            ov.delete(self.evidence / last)
        add("case directory missing", ["case directories", f"missing check{audit.CASES[-1]}"], drop_case)

        # --- grant ------------------------------------------------------------
        add("wrong argv in owner, grant and input", pins, lambda ov: self.edit_pins(ov, "argv", ["--targeted"]))
        add("wrong program in owner, grant and input", pins, lambda ov: self.edit_pins(ov, "program", "/bin/false"))
        add("wrong argv only in owner.json", ["owner.json program/argv pin", "packed grant differs"],
            lambda ov: ov.jput(case / "owner.json", self._argv(ov.jget(case / "owner.json"), ["x"])))
        add("nonempty stdin", ["owner.json program/argv pin"],
            lambda ov: self.edit_pins(ov, "stdin", "x"))
        add("granted PATH widened", ["granted PATH"],
            lambda ov: self.edit_pins(ov, "env", {"set": {"PATH": "/usr/bin:/bin:/tmp",
                                                          "NOVA_HOME": self.grant["env"]["set"]["NOVA_HOME"]}}))
        add("granted NOVA_HOME redirected", ["granted NOVA_HOME"],
            lambda ov: self.edit_pins(ov, "env", {"set": {"PATH": "/usr/bin:/bin", "NOVA_HOME": "/tmp/home"}}))
        add("extra granted environment key", ["grant env keys"],
            lambda ov: self.edit_pins(ov, "env", {"set": {**self.grant["env"]["set"], "LD_PRELOAD": "x"}}))
        add("slot checksum replaced", ["slot checksum"],
            lambda ov: ov.jput(package / "grant.json", self._key(ov.jget(package / "grant.json"), "program_sha256", "0" * 64)))
        add("extra grant in grant.json", ["grant.json grants"],
            lambda ov: ov.jput(package / "grant.json", self._extra(ov.jget(package / "grant.json"))))
        add("owner limits relaxed", ["owner.json shape"],
            lambda ov: ov.jput(case / "owner.json", self._limits(ov.jget(case / "owner.json"))))
        add("grant folder differs from owner", ["executor.toml authority/grant digest", "grant folder"],
            lambda ov: ov.jput(package / "grant.json", self._folder(ov.jget(package / "grant.json"))))
        add("input plan id changed", ["input.json", "grant plan digest"],
            lambda ov: ov.jput(package / "input.json", self._plan(ov.jget(package / "input.json"))))

        def toml(ov, pattern, repl):
            data = ov.get(package / "executor.toml")
            new, n = re.subn(pattern, repl, data, count=1)
            if n != 1 or new == data:
                raise Skip("executor.toml has no " + pattern)
            ov.put(package / "executor.toml", new)
        add("executor grant digest stale", ["executor.toml authority/grant digest"],
            lambda ov: toml(ov, rb'(grant_sha256\s*=\s*")[0-9a-f]', rb'\g<1>0'))
        add("executor timeout relaxed", ["executor.toml limits"],
            lambda ov: toml(ov, rb'timeout_ms\s*=\s*3600000', b'timeout_ms = 3600001'))

        # --- traces: wrong argv, exit codes, replayed or extra execs ----------
        add("pack argv changed", [f"{name}: pack CLI argv"],
            lambda ov: self.trace(ov, "pack", lambda l: [l[0].replace('", ["', '", ["x", "', 1), *l[1:]]))
        add("prepare exited nonzero", [exec_ok("prepare")],
            lambda ov: self.trace(ov, "prepare", lambda l: [re.sub(r"= 0$", "= 3", l[0]), *l[1:]]))
        add("pack replayed a second time", [exec_ok("pack")],
            lambda ov: self.trace(ov, "pack", lambda l: [*l, FOREIGN]))
        add("repeat launched twice", [exec_ok("repeat")],
            lambda ov: self.trace(ov, "repeat", lambda l: [*l, FOREIGN]))
        add("slot exited nonzero", [f"{name}: slot argv/exit"],
            lambda ov: self.trace(ov, "first", lambda l: self._slot(l, lambda s: re.sub(r"= 0$", "= 7", s))))
        add("slot argv changed", [f"{name}: slot argv/exit"],
            lambda ov: self.trace(ov, "first", lambda l: self._slot(l, lambda s: s.replace(f'execve("{self.slot}", ["',
                                                                                           f'execve("{self.slot}", ["x", "', 1))))
        add("nova argv changed", [f"{name}: nova argv/exit"],
            lambda ov: self.trace(ov, "first", lambda l: self._line(l, self.nova, lambda s: s.replace('", ["', '", ["x", "', 1))))
        add("first trace: extra exec of a foreign program", ["first", "exec"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, FOREIGN]))
        add("first trace: extra exec of the CLI", [f"{name}: first", "resume"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, l[0]]))
        add("first stdout file missing", [f"{name}: missing first trace/out/err"],
            lambda ov: ov.delete(case / "first.out"))

        # --- traces: broken split execve lines -------------------------------
        unfinished = f'5 {self.slot.split("/")[-1]}: execve("{self.slot}", ["{self.slot}"], 0x1 /* 1 vars */) <unfinished ...>'
        add("execve left unfinished", ["trace ends with unfinished execve"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, unfinished]))
        add("resume without a start", ["orphan resumed exec"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, '77 <... execve resumed>) = 0']))
        add("execveat left unfinished", ["unfinished exec line"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, '5 execveat(4, "", [], 0) <unfinished ...>']))
        add("exec line that does not parse", ["unparsed exec"],
            lambda ov: self.trace(ov, "first", lambda l: [*l, FOREIGN[:-1] + "?"]))

        # --- outcome and repeat ------------------------------------------------
        add("wrong pack receipt", ["pack/prepare receipt"],
            lambda ov: ov.put(case / "pack.out", b"0" * 64 + b"\n"))
        add("unexpected prepare output", ["pack/prepare receipt"],
            lambda ov: ov.put(case / "prepare.out", b"started\n"))
        add("other instance", ["first stdout lines"],
            lambda ov: self.edit_answer(ov, lambda d: d.replace(b"instance check2", b"instance check4")))
        add("other plan fingerprint", ["wrong report identity"],
            lambda ov: self.edit_report(ov, lambda r: r.update(fingerprint="0" * 64)))
        add("refused outcome with zero code", ["wrong outcome identity"],
            lambda ov: self.edit_report(ov, lambda r: r["results"][0]["fields"]["outcome"].update(name="Refused")))
        add("boolean outcome code", ["outcome code"],
            lambda ov: self.edit_result(ov, lambda r: r.update(code=False)))
        add("repeat answer differs from first", ["repeat answer differs from first"],
            lambda ov: ov.put(case / "repeat.out", ov.get(case / "repeat.out") + b"\n"))
        add("status line not Passed", [f"{name}: first stdout lines"],
            lambda ov: self.edit_answer(ov, lambda d: d.replace(b"finished Passed", b"finished Failed ", 1)))
        add("report line missing", [f"{name}: first stdout lines"],
            lambda ov: self.edit_answer(ov, lambda d: b"\n".join(d.splitlines()[:2]) + b"\n"))
        add("outcome code nonzero", ["outcome code"],
            lambda ov: self.edit_result(ov, lambda r: r.update(code=1)))
        add("report total inflated", ["report plan/total"],
            lambda ov: self.edit_report(ov, lambda r: r.update(total=2)))
        add("report plan id changed", ["report plan/total"],
            lambda ov: self.edit_report(ov, lambda r: r.update(plan_id="checkX")))

        # --- journal -----------------------------------------------------------
        add("journal file missing", ["no journal"], lambda ov: ov.delete(inst / "inst.journal"))
        add("journal admission missing", [f"{name}: journal admissions"],
            lambda ov: self.journal(ov, lambda l: [x for x in l if not x.startswith(b"admit process-")]))
        add("journal admits a second process", [f"{name}: journal admissions"],
            lambda ov: self.journal(ov, lambda l: [*l, b"admit process-2 x\n"]))
        add("journal done exit changed", [f"{name}: journal admissions"],
            lambda ov: self.journal(ov, lambda l: [x.replace(b"done process-1 exit1 ", b"done process-1 exit0 ", 1)
                                                  if x.startswith(b"done process-1 exit1 ") else x for x in l]))
        add("journal done line digest changed", [f"{name}: journal done line"],
            lambda ov: self.journal(ov, lambda l: [flip(x, len(x) - 2) if x.startswith(b"done process-1 exit1 ") else x
                                                  for x in l]))

        # --- streams and the unit ----------------------------------------------
        def unit(ov, edit):
            self.stream(ov, "stdout", edit)
        add("PASS unit missing from stdout", [f"{name}: stdout is not a PASS unit", f"{name}: stdout hex",
                                              f"{name}: journal done line"],
            lambda ov: unit(ov, lambda d: b"OK   " + d[5:]))
        add("summary line reports a failure", [f"{name}: summary line", f"{name}: stdout hex",
                                               f"{name}: journal done line"],
            lambda ov: unit(ov, lambda d: d.replace(b"PASS: 1  FAIL: 0", b"PASS: 0  FAIL: 1", 1)))
        add("stdout byte flipped", [f"{name}: stdout hex", f"{name}: journal done line"],
            lambda ov: unit(ov, lambda d: flip(d, len(d) // 2)))
        add("stdout truncated by one byte", [f"{name}: stdout total", f"{name}: stdout hex",
                                             f"{name}: journal done line"],
            lambda ov: unit(ov, lambda d: d[:-1]))
        add("stderr byte flipped", [f"{name}: stderr hex", f"{name}: journal done line"],
            lambda ov: self.stream(ov, "stderr", lambda d: flip(d, len(d) // 2) if d else Skip("empty stderr")))
        add("report says stdout truncated", [f"{name}: stdout total"],
            lambda ov: self.edit_result(ov, lambda r: r.update(stdout_truncated=True)))
        add("report stdout hex edited", [f"{name}: stdout hex"],
            lambda ov: self.edit_result(ov, lambda r: r.update(stdout_hex="00" + r["stdout_hex"][2:])))

    # small named edits, kept apart so the table above stays one line each
    def _argv(self, doc, argv):
        doc["grants"][NAME]["argv"] = argv
        return doc

    def _key(self, doc, key, value):
        doc["grants"][NAME][key] = value
        return doc

    def _extra(self, doc):
        doc["grants"]["checkX"] = dict(doc["grants"][NAME])
        return doc

    def _limits(self, doc):
        doc["limits"] = {**doc["limits"], "timeout_ms": 1}
        return doc

    def _folder(self, doc):
        doc["grants"][NAME]["folder"] = "/tmp"
        return doc

    def _plan(self, doc):
        doc["plan_id"] = "checkX"
        return doc

    def _slot(self, lines, edit):
        n = self.slot_line(lines, self.slot)
        new = edit(lines[n])
        if new == lines[n]:
            raise Skip("slot line unchanged")
        lines[n] = new
        return lines

    def _line(self, lines, program, edit):
        n = line_with(lines, f'execve("{program}", [')
        new = edit(lines[n])
        if new == lines[n]:
            raise Skip("line unchanged")
        lines[n] = new
        return lines

    def check(self):
        results = []
        for title, expect, apply in self.tests:
            ov = Overlay()
            try:
                apply(ov)
            except (Skip, OSError, ValueError, KeyError, IndexError, TypeError) as error:
                results.append((title, expect, None, f"not applied: {error}"))
                continue
            with ov.mounted():
                code, failures = run(self.evidence, self.check_dir)
            missing = [e for e in expect if not any(e in f for f in failures)]
            results.append((title, expect, code, None if not missing and code
                            else "no failure" if not failures else "missing " + "; ".join(missing)))
        return results


def main(argv):
    if len(argv) != 3:
        sys.exit("python3 -IB audit_negative.py EVIDENCE_DIR CHECK_DIR")
    evidence, check_dir = (Path(p).resolve(strict=True) for p in argv[1:])
    try:
        suite = Suite(evidence, check_dir)
    except (OSError, ValueError, KeyError, IndexError) as error:
        sys.exit(f"cannot read real evidence layout ({type(error).__name__}): {error}")
    code, failures = run(evidence, check_dir)
    print(f"baseline exit {code}, failures {len(failures)}")
    if code or failures:
        for line in failures:
            print("BASELINE FAIL", line)
        print("NEGATIVE: baseline is not positive, corruptions not tried")
        return 2
    bad = 0
    for title, expect, got, problem in suite.check():
        bad += problem is not None
        print(("PASS   " if problem is None else "GAP    ") + title,
              "" if problem is None else f"-> {problem}; exit {got}")
    print(f"negative cases {len(suite.tests)} undetected or unapplied {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
