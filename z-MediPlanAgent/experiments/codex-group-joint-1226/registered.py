"""Run the previous registered tool harness. Only redirect its reads and output."""
from contextlib import nullcontext
import json
import sys

from baseline import ROOT, PREV, replay, save
import floor


def run(n, arm, label):
    data = json.loads((ROOT / f"paired/{n}-group.json").read_bytes())
    ref = json.loads((PREV / f"inputs/{n}-new.json").read_bytes())
    compare = {k:data[k] for k in ("source_hash","input_sha256","organization","variants")}
    assert compare == {k:ref[k] for k in compare}
    # floor.floor checks the compiled request, controller and original SQLite.
    # Its 'new' reads the clinical version for a plan audit. Both compile identically.
    name = f"inputs/{n}-new.json"
    if not (ROOT / name).is_file():
        save(name, compare if arm=="joint" else {k:ref[k] for k in compare})
    assert json.loads((ROOT / name).read_bytes()) == compare
    floor.HERE = ROOT
    floor.OUT = replay.ACCEPTANCE / ROOT.name
    target = f"{label}-{arm}"
    scope = nullcontext()
    if arm in ("joint","corner","reverse","recess"):
        sys.path.insert(0, str(ROOT))
        from regional import experiment
        scope = experiment(n, family=arm)
    with scope:
        floor.floor(n,"new",target)
    path = ROOT / f"checkpoints/{target}-{n}-new.json"
    receipt = json.loads(path.read_bytes())
    print("verified",path.name,receipt["input_sha256"],flush=True)


if __name__ == "__main__":
    assert sys.argv[1] in ("control","joint","corner","reverse","recess")
    for case in sys.argv[3:]:
        run(int(case), sys.argv[1], sys.argv[2])
