"""Install the framing adapter into a disposable copy of Pilot tokens.py."""
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text()
target = Path(sys.argv[2])
start = source.index("    if path.stat().st_size < offset:")
end = source.index("            if b'", start)
source = source[:start] + '''    with path.open("rb") as stream:
        identity = os.fstat(stream.fileno())
        db.execute("""CREATE TABLE IF NOT EXISTS cursor_identity(
            file TEXT PRIMARY KEY, device INTEGER, inode INTEGER)""")
        saved = db.execute("SELECT device,inode FROM cursor_identity WHERE file=?",
                           (key,)).fetchone()
        current = (identity.st_dev, identity.st_ino)
        if saved is None and offset:
            raise ValueError("unverified legacy cursor")
        if (saved is not None and saved != current) or identity.st_size < offset:
            raise ValueError("JSONL source rotated or truncated")
        db.execute("INSERT OR REPLACE INTO cursor_identity VALUES(?,?,?)",
                   (key, *current))
        stream.seek(offset)
        for line in alula_lines(stream):
            offset += len(line)
''' + source[end:]
source = source.replace("def codex(db, path):\n    key = str(path)",
                        "def codex(db, path, *, logical_path=None):\n    key = str(logical_path or path)", 1)
source = source.replace("{path.stem}:{stamp}", "{Path(key).stem}:{stamp}")
index = source.index("def codex(")
source = source[:index] + '''def rotate_codex(db, path, archive, sealed_size):
    """Drain a trusted, closed archive and commit handoff before acknowledging."""
    key, archive_key = str(path), str(archive)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS drained_jsonl(
            file TEXT, archive TEXT, bytes INTEGER, PRIMARY KEY(file,archive))""")
        receipt = db.execute("SELECT bytes FROM drained_jsonl WHERE file=? AND archive=?",
                             (key, archive_key)).fetchone()
        if receipt is not None:
            if receipt != (sealed_size,):
                raise ValueError("archive receipt conflict")
            return
        saved = db.execute("SELECT device,inode FROM cursor_identity WHERE file=?",
                           (key,)).fetchone()
        if saved is None:
            raise ValueError("missing prior cursor identity")
        old, new = archive.stat(), path.stat()
        if (old.st_dev, old.st_ino) != saved or (new.st_dev, new.st_ino) == saved:
            raise ValueError("rotation identity mismatch")
        if old.st_size != sealed_size:
            raise ValueError("archive size differs from seal")
        codex(db, archive, logical_path=path)
        offset, = db.execute("SELECT offset FROM cursor WHERE file=?", (key,)).fetchone()
        if offset != sealed_size or archive.stat().st_size != sealed_size:
            raise ValueError("archive has uncommitted tail")
        db.execute("UPDATE cursor SET offset=0 WHERE file=?", (key,))
        db.execute("UPDATE cursor_identity SET device=?,inode=? WHERE file=?",
                   (new.st_dev, new.st_ino, key))
        db.execute("INSERT INTO drained_jsonl VALUES(?,?,?)", (key, archive_key, sealed_size))


''' + source[index:]
index = source.index("def codex(")
source = source[:index] + '''def alula_lines(stream):
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        frame = Path(directory) / "frame"
        pending = b""
        while chunk := stream.read(65536):
            block = pending + chunk
            frame.write_bytes(block)
            result = subprocess.check_output(
                [os.environ["ALULA_JSONL_FRAME"], "frame", frame], timeout=10)
            header, _, _ = result.partition(b"\\n")
            consumed = int(header)
            complete = block[:consumed]
            # Use original wire bytes so CRLF advances the byte cursor by two.
            for line in complete.split(b"\\n")[:-1]:
                yield line + b"\\n"
            pending = block[consumed:]


''' + source[index:]
index = source.index("def main(")
source = source[:index] + '''def account_codex(db, path):
    import tempfile

    notice = path.with_name(path.name + ".rotation")
    try:
        manifest = json.loads(notice.read_bytes())
    except FileNotFoundError:
        manifest = None
    if manifest is not None:
        if not isinstance(manifest, dict) or set(manifest) != {"archive", "bytes"}:
            raise ValueError("invalid rotation notice")
        name, size = manifest["archive"], manifest["bytes"]
        prefix = path.name + ".sealed-"
        if (not isinstance(name, str) or not name.startswith(prefix)
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", name[len(prefix):])
                or type(size) is not int or size < 0):
            raise ValueError("invalid archive identity or length")
        archive = path.with_name(name)
        rotate_codex(db, path, archive, size)
        ack = path.with_name(name + ".drained")
        encoded = (json.dumps(manifest, sort_keys=True) + "\\n").encode()
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temporary = Path(out.name)
            try:
                out.write(encoded)
                out.flush()
                os.fsync(out.fileno())
                out.close()
                temporary.replace(ack)
                directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                temporary.unlink(missing_ok=True)
    with db:
        codex(db, path)


''' + source[index:]
old = "            with db:\n                codex(db, path)"
if source.count(old) != 1:
    raise ValueError("Pilot accounting entry point has changed")
source = source.replace(old, "            account_codex(db, path)")
with target.open("x") as output:
    output.write(source)
