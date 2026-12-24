"""Continue a paused design with an explicit limit, retaining the initial response."""

import subprocess
import sys
import time
import json
from .sites import ROOT


def extend(label, size, steps):
    folder = ROOT / label
    response = folder / (size + ".result")
    state = json.loads(response.read_bytes())
    assert state["stop_reason"] == "task_budget"
    old = folder / f"{size}-{state['budget']['limit']}.paused"
    if old.exists():
        raise FileExistsError(old)
    old.write_bytes(response.read_bytes())
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "mediplan.py",
        "--db",
        str(folder / (size + ".sqlite3")),
        "--events",
        "resume",
        state["task_id"],
        "--extend-steps",
        steps,
    ]
    start = time.monotonic()
    with (folder / (size + ".events")).open("ab") as log, response.open("wb") as out:
        r = subprocess.run(cmd, stdout=out, stderr=log)
    print(label, size, r.returncode, round(time.monotonic() - start, 2))


if __name__ == "__main__":
    extend(*sys.argv[1:])
