"""Replay and archive a local edit to one explicitly approved reference study.

Run with PYTHONPATH=. from z-MediPlanAgent. The mandatory input is a local
trial receipt (base, solver budget and plan), not any original case drawing.
"""

import argparse
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from core.workspace import ACCEPTANCE
from study import read, store, SEED
from joint import refine
from redistribute import scatter, priority, prepare, faces
from check import check, evaluate
from dimensions import review, approach_doors
from shapely import Point


def approved(source):
    d = read(source / "locked.json")
    sig = read(source / "lock-digest.json")["sha256"]
    assert sha256((source / "locked.json").read_bytes()).hexdigest() == sig
    assert check(d["brief"], d["plan"], d["base"]) == d["audit"]
    return d, sig


def alternatives(data, seed, draws, effort, tries):
    b, prior = data["brief"], data["plan"]
    options = sorted(scatter(b, prior, seed, draws), key=lambda row: row[0])
    ranked = sorted((priority(e, b, prior["parts"]), i) for i, e in enumerate(options))
    eligible = [i for score, i in ranked if score < 1e5]
    shortlist = [options[i] for i in eligible[:effort]]
    for i, base in prepare(b, prior, shortlist, seed, tries):
        yield eligible[i], base


def continuity(b, p, design, metrics):
    """Independently test connectivity past the post edges and through turns."""
    from dimensions import net_spaces
    from shapely import get_parts

    net = net_spaces(p, design)
    u = design["metres_per_unit"]
    tested = {}
    for k in b["graph"]:
        leg = min(metrics["widths"][k])
        radius = (min(leg, design["clear_goal"]) / 2 - 1e-5) / u
        parts = list(get_parts(net[k].buffer(-radius, join_style="mitre")))
        portals = [
            Point(d["point"])
            for d in p["doors"]
            if k in (d["a"], d["b"]) and d["mode"] not in ("counter", "pending")
        ]
        # A door near an end can have its approach at the adjacent corner.
        service = radius * 2**0.5 + design["wall"] / u / 2
        tested[k] = any(all(poly.distance(pt) <= service + 1e-5 for pt in portals) for poly in parts)
    return tested


def solve(brief, base, budget, seed=SEED):
    start = perf_counter()
    plan = refine(brief, base, budget, seed)
    status = evaluate(brief, [(base, plan)])[0]
    return dict(base=base, plan=plan, seconds=perf_counter() - start, report=status)


def freeze(source, folder, trial, selection, seed=SEED):
    data, sig = approved(source)
    brief = data["brief"]
    base, plan = trial["base"], trial["plan"]
    design = base["study_dimensions"]
    audit = check(brief, plan, base)
    metrics = review(brief, plan, design)
    tested = continuity(brief, plan, design, metrics)
    if not all(tested.values()):
        raise ValueError(tested)
    before = review(brief, data["plan"], design)
    result = dict(
        reference=sig,
        key=selection,
        seed=seed,
        brief=brief,
        base=base,
        plan=plan,
        audit=audit,
        design=design,
        metrics=metrics,
        before=before,
        turn_check=tested,
    )
    store(folder / "locked.json", result)
    store(
        folder / "lock-digest.json",
        dict(
            sha256=sha256((folder / "locked.json").read_bytes()).hexdigest(),
            locked_at=datetime.now().isoformat(),
        ),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--ports", action="store_true")
    args = parser.parse_args()
    data, sig = approved(args.source)
    receipt = read(args.trial)
    new = ACCEPTANCE / datetime.now().strftime("revision-%Y%m%d-%H%M%S")
    new.mkdir()
    trial = solve(data["brief"], receipt["base"], receipt["plan"]["budget"])
    store(new / "joint.json", trial)
    if trial["report"]["status"] != "concept":
        raise RuntimeError(trial["report"])
    if args.ports:
        trial["plan"] = approach_doors(data["brief"], trial["plan"], trial["base"]["study_dimensions"])
    freeze(args.source, new, trial, args.trial.name)
    print(new)
