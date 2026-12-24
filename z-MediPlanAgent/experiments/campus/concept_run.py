"""One fresh output folder per cell. Refuse reuse and remote connects."""

import hashlib
import json
import os
from pathlib import Path
import sys
import time
import platform

from core.workspace import ACCEPTANCE


def save(root, key, value):
    with (root / (key + ".json")).open("x", encoding="utf8") as fp:
        json.dump(value, fp, ensure_ascii=False)


def run(root, kind, seed, mode):
    import ortools
    from tools.floor_input import checked_graph
    from layout_engine.concept_solver import solve
    from .concept_cases import case

    start = time.perf_counter()
    out = root / (kind + str(seed))
    out.mkdir(exist_ok=False)
    raw = (ACCEPTANCE / "03a-1223/B.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == "056d2e9812d810d1acdfdee01ab4d7c6a12b9110b2ffcc2b98dd1e01471ef714"
    data = case(json.loads(raw), kind)
    control = dict(
        seed=seed,
        macro=6,
        local=1.0,
        rounds=5,
        phases=2,
        keep=2,
        stretch=1,
        clearance=4,
        pitch=data["concept"]["pitch"],
    )
    control["global"] = 12
    if mode == "matrix":
        control["archived_extents"] = True
    if mode == "prototype":
        control.update(keep=1, rounds=3, phases=1)
    save(
        out,
        "input",
        dict(
            data=data,
            control=control,
            source=digest,
            python=platform.python_version(),
            ortools=ortools.__version__,
            hashseed=os.environ["PYTHONHASHSEED"],
        ),
    )

    def trace(k, value):
        save(out, k, value)
        if k.startswith(("local", "front")):
            rows = value if isinstance(value, list) else [value]
            status = sum(r["result"]["status"] == "verified" for r in rows)
        else:
            status = value.get("errors", value.get("status", value.get("selected")))
        print(kind, seed, k, status, round(time.perf_counter() - start, 2), flush=True)

    result = solve(data, control, checked_graph, trace)
    trace("result", {k: v for k, v in result.items() if k not in ("events", "coarse")})


def offline(event, args):
    if event == "socket.connect":
        raise PermissionError("offline experiments")


if __name__ == "__main__":
    import subprocess

    sys.addaudithook(offline)
    batch, mode, *cells = sys.argv[1:]
    root = ACCEPTANCE / batch
    if mode == "worker":
        run(root, cells[0], int(cells[1]), cells[2])
    else:
        root.mkdir(exist_ok=False)
        children = []
        for name in cells:
            kind, s = name.split("-")
            cmd = [sys.executable, "-B", "-m", "experiments.campus.concept_run", batch, "worker", kind, s, mode]
            with (root / (kind + s + ".log")).open("xb") as log:
                children.append(
                    (name, subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT), time.monotonic())
                )
        while children:
            for item in children[:]:
                name, child, start = item
                if child.poll() is None:
                    if time.monotonic() - start <= 1200:
                        continue
                    child.terminate()
                    child.wait()
                    status = "timeout"
                else:
                    status = child.returncode
                save(root, name, dict(code=status, seconds=time.monotonic() - start))
                print(name, status, flush=True)
                children.remove(item)
            time.sleep(1)
