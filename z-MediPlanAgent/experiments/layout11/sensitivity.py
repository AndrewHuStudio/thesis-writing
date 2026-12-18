"""Separate changes to boundary, patient approach and fixed objects on one small commission."""

from concurrent.futures import ProcessPoolExecutor

from shapely import box

from experiments.layout10.bench import write
from experiments.layout10.test_agent import commission, project
from tools.layout11.search import solve

from . import OUT
from .bench import sources
from .compare import pair
from .controls import record


def job(item):
    root, code, site = item
    case = {"id": code, "project": site, **commission(1, "C")}
    log = {}
    result = solve(site, case["schedule"], case["required"], journal=log)
    write(root / (code + ".json"), log)
    if not result:
        return None
    record(root / code, case, result[0])
    return result[0]


def main():
    dest = OUT / "sensitivity"
    dest.mkdir()
    base = box(0, 0, 76, 61)
    notch = base - box(48, 33, 76, 61)
    rear = [(20, 61), (41, 61)]
    tasks = []
    for name, lot, pt, keep in [
        ("base", base, (30, 0), []),
        ("entry", base, (76, 20), []),
        ("boundary", notch, (30, 0), []),
        ("fixed", base, (30, 0), [("court", box(33, 29, 42, 36))]),
    ]:
        site = project(lot, lot.buffer(-5, join_style="mitre"), [pt, *rear], keep)
        tasks.append((dest, name, site))
    with ProcessPoolExecutor(4) as pool:
        plans = list(pool.map(job, tasks))
    rows = []
    for (_, key, _), p in zip(tasks[1:], plans[1:], strict=True):
        if not p or not plans[0]:
            rows.append({"case": key, "failure": True})
        else:
            rows.append(pair("sensitivity", key, "base", key, plans[0], p))
    write(dest / "summary.json", {"solver": sources(), "changes": rows})
    print(rows)


if __name__ == "__main__":
    main()
