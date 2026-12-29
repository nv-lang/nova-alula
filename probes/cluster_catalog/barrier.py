"""Inject a single acknowledged test stop into a disposable Cluster checkout."""
from hashlib import sha256
from pathlib import Path
import sys

source = Path(sys.argv[1]) / "src/cluster_host.nv"
data = source.read_bytes()
if sha256(data).hexdigest() != "3b40e8ac00d33d1c556a80c7ff13ff0d3ec826de0d21c37cfb9fceca8c453a65":
    sys.exit("unreviewed Cluster source")
anchor = b"""            ro error = register_parallel(directory.unwrap(), m, digest(body))
            if error != "" { return failure(error) }"""
stop = b"""
            if (env("ALULA_STOP_GROUP") ?? "") == root {
                write_atomic(Path.posix("registered.marker"), "${root}:${digest(body)}".bytes()).unwrap()
                while true { 100.to_millis().sleep() }
            }"""
if data.count(anchor) != 1:
    sys.exit("ambiguous registration barrier")
source.write_bytes(data.replace(anchor, anchor + stop))
