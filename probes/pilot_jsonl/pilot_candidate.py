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
with target.open("x") as output:
    output.write(source)
