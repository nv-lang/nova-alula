"""Wire the gate into a disposable copy of the frozen Pilot fixture."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / "series-action.sh"
source = path.read_text()
old = 'bb thread tell "$thread" --mode auto --message-file - <"$session/send-$key/intent/body"'
if source.count(old) != 1:
    raise ValueError("the frozen Pilot handoff seam changed")
new = '''mkdir -p "$session/alula-claims" "$session/alula-delivery"
"${ALULA_HANDOFF_PROBE:?probe binary required}" deliver "$session" "$key" "$thread" "$PWD/bb"'''
path.write_text(source.replace(old, new))
