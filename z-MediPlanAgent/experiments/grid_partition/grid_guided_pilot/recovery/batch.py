"""Use one CP time slice for all starts, capped by the busiest arm."""

import json
import subprocess
from pathlib import Path
import sys
from time import sleep
from concurrent.futures import ThreadPoolExecutor
from diagnostic import ROOT, TOTAL

modes = ["greedy", "dfs", "feedback"]
for mode in modes:
    path = ROOT / (mode + ".json")
    while not path.exists():
        if (ROOT / (mode + ".err")).stat().st_size:
            raise RuntimeError(mode)
        sleep(2)
sleep(1)
counts = [
    len(arm) for mode in modes for arm in json.loads((ROOT / (mode + ".json")).read_bytes())["arms"]
]
budget = TOTAL / max(16, *counts)
print(counts, budget, flush=True)


def execute(pair):
    mode, flag = pair
    with (ROOT / (mode + flag + ".log")).open("x") as log:
        subprocess.run(
            [sys.executable, "-B", "verify.py", mode, flag, str(budget)],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


with ThreadPoolExecutor(4) as pool:
    list(pool.map(execute, [(mode, flag) for mode in reversed(modes) for flag in "01"]))
