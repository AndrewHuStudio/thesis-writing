"""Optional post-freeze alignment study. Reroute and verify before accepting a changed bay."""

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

from experiments.layout10.bench import get, write
from tools.layout10.location import place
from tools.layout10.search import alignment
from tools.layout11.detail import detail
from tools.layout11.search import checked

from . import OUT
from .bench import sources, verify


def rows(plan, axis):
    # Same functional group, same actual door host and same depth. Keep service pairs intact.
    by_host = {d["spaces"][0]: d["spaces"][1] for d in plan["doors"] if d["id"].startswith("D-")}
    fixed = {k for d in plan["doors"] if d["kind"] == "window" for k in d["spaces"]}
    groups = defaultdict(list)
    for i, r in enumerate(plan["rooms"]):
        a = r["id"]
        if a in fixed or a not in by_host or r["kind"] in ("corridor", "hall"):
            continue
        b = r["box"]
        groups[r["group"], by_host[a], b[1 - axis], b[3 - axis]].append(i)
    for g in groups.values():

        def edge(i):
            return plan["rooms"][i]["box"][axis]

        for i, j in pairwise(sorted(g, key=edge)):
            if plan["rooms"][i]["box"][2 + axis] == edge(j):
                yield i, j


def proposals(plan):
    rooms = deepcopy(plan["rooms"])
    moves = []
    for axis in (0, 1):
        for i, j in rows(plan, axis):
            a, b = rooms[i]["box"], rooms[j]["box"]
            if abs((b[axis + 2] - b[axis]) - (a[axis + 2] - a[axis])) < 1e-6:
                continue
            moves.append((axis, i, j))
    for order in (moves, moves[::-1]):
        rooms = deepcopy(plan["rooms"])
        steps = []
        best = alignment(rooms)
        for axis, i, j in order:
            left, right = rooms[i], rooms[j]
            a, b = left["box"], right["box"]
            if a[axis + 2] != b[axis]:
                continue
            # Preserve both clear rectangles when exchanging their frontage.
            cut = round(a[axis] + b[axis + 2] - b[axis], 7)
            old = a[:], b[:]
            a[axis], a[axis + 2] = cut, b[axis + 2]
            b[axis], b[axis + 2] = old[0][axis], cut
            metrics = alignment(rooms)
            if metrics["near"] < best["near"] and metrics["aligned"] >= best["aligned"]:
                best = metrics
                steps.append([left["id"], right["id"]])
            else:
                left["box"], right["box"] = old
        if steps:
            yield best, steps, rooms


def run(job):
    home, dest = job
    c = get(home / "input.json")
    parent = get(home / "r01.json")
    m = parent["metrics"]
    row = {"id": c["id"], "parent": parent["digest"], "before": m, "after": m, "attempts": []}
    if not m["near"]:
        return row
    for _, steps, data in sorted(proposals(parent), key=lambda x: x[0]["near"]):
        step = {"exchanges": steps}
        row["attempts"].append(step)
        rooms = place({"rooms": data}, (0, 0, 0, False, False), parent["inset"])
        try:
            p = checked(
                c["project"],
                detail(c["project"], rooms, parent["params"], c["required"], parent["changes"], parent),
                c["required"],
            )
        except ValueError as exc:
            step["error"] = str(exc)
            continue
        if p["issues"]:
            step["issues"] = p["issues"]
            continue
        n = p["metrics"]
        if n["structure"] != m["structure"] or n["same_wait"] < m["same_wait"]:
            step["error"] = "organization changed"
            continue
        if n["patient_max_m"] > m["patient_max_m"] + 0.001 or n["staff_wait"] > m["staff_wait"]:
            step["error"] = "longer patient route or extra staff through waiting"
            continue
        result, routes = verify(c, p)
        step["audit"] = result
        if not result["ok"]:
            continue
        path = dest / c["id"]
        path.mkdir()
        write(path / "r01.json", p)
        write(path / "routes.json", routes)
        write(path / "input.json", c)
        row.update(after=n, child=p["digest"])
        break
    return row


def main(name):
    lock = get(OUT / "historic/freeze.json")
    if sources() != lock["files"] or not name.isalnum():
        raise RuntimeError("Verify source and destination")
    dest = OUT / name
    dest.mkdir()
    write(
        dest / "lock.json",
        {"parent": lock["source"], "study": sha256(Path(__file__).read_bytes()).hexdigest()},
    )
    with ProcessPoolExecutor(8) as pool:
        data = list(pool.map(run, [(p.parent, dest) for p in (OUT / "historic").glob("*/result.json")]))
    write(dest / "summary.json", data)
    print("changed", sum("child" in r for r in data))
    for group in (data, [r for r in data if r["id"].startswith(("O", "D", "S"))]):
        print(
            [
                [sum(r[k][m] for r in group) for m in ("aligned", "near", "opportunities")]
                for k in ("before", "after")
            ]
        )


if __name__ == "__main__":
    import sys

    main(sys.argv[1])
