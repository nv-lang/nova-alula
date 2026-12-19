"""Catch the receipt-ledger and delivery-key regressions found in the 0.35 audit."""

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import guardlib

ADMISSION_FIELDS = "producer str, event_id str, fingerprint str"
ARRIVAL_SOURCE = re.compile(r"\barrival_entry\s*\(\s*\w+\s*,\s*raw\s*\.\s*id\b")


def judge(source, args, rep):
    count = 0
    for entry in source.entries():
        if not entry.path.startswith("src/engine/") or not entry.path.endswith(".nv"):
            continue
        data = source.read(entry)
        if data is None:
            continue
        count += 1
        text = data.decode("utf-8")
        code = re.sub(r"//[^\n]*", "", text)
        if entry.path == "src/engine/types.nv":
            record = re.search(r"\btype\s+EventRecord\s*\{([^{}]*)\}", code)
            fields = " ".join(record[1].strip().rstrip(",").split()) if record else ""
            if fields != ADMISSION_FIELDS:
                line = code.count("\n", 0, record.start()) + 1 if record else 1
                rep.add(entry.path, line, "admission-ledger",
                        "EventRecord is the legacy admission ledger. Keep new receipts in the host.")
        for match in ARRIVAL_SOURCE.finditer(code):
            # The legacy admission path can carry a transport delivery key.
            previous = re.findall(r"(?m)^(?:export )?fn [^\n]+", code[:match.start()])
            if previous and re.search(r"@on_arrival\(", previous[-1]):
                continue
            rep.add(entry.path, code.count("\n", 0, match.start()) + 1, "delivery-key",
                    "Direct input must not write raw.id as the transport source of event_accepted.")
    return guardlib.Outcome(count=count)


if __name__ == "__main__":
    sys.exit(guardlib.run("check-engine-host-boundary", "файлов движка", judge,
                          lost="нет файлов движка для проверки"))
