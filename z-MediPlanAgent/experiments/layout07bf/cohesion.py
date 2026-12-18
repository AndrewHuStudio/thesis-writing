"""Paired development study: specialty cohesion when halls have no specialty assignment."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
import sys

from ortools.sat.python import cp_model

from tools.layout_units import service_project
from .audit import inspect_trial, recheck
from .run import commission, experiment, ROOT, get, write, fingerprint

LABELS = ("D", "T", "X", "R", "L", "XL", "XXL")


def anonymous(label):
    """The common hall group owns no clinic. X adds a specialty to T without deleting rooms."""
    case = commission("T" if label == "X" else label)
    p, b = case["project"], case["brief"]
    spec = p["joint_program"]
    b["groups"].append(dict(id="common", name="共享候诊"))
    for row in b["rooms"]:
        if spec["room_types"][row["id"]] == "hall":
            row.update(group_id="common", name="公共候诊" + row["id"][-1])
    if label == "X":
        b["groups"].append(dict(id="extra", name="皮肤科"))
        for k, title, kind, n, area in (
            ("extraConsult", "皮肤科诊室", "consultation", 2, 18),
            ("extraFirst", "皮肤科初诊", "consultation", 1, 18),
            ("skinTest", "皮肤科过敏原检测", "examination", 1, 24),
            ("skinTherapy", "皮肤科光疗", "treatment", 1, 24),
        ):
            r = deepcopy(b["rooms"][0])
            r.update(group_id="extra", id=k, name=title)
            r["count"]["value"] = n
            r["unit_net_m2"]["value"] = area
            b["rooms"].append(r)
            spec["room_types"][k] = kind
            p["prohibited_transit"].extend(f"brief:{k}:{j+1}" for j in range(n))
        for hall in spec["hall_minima"]:
            spec["hall_minima"][hall] += 1
            p["minimum_waiting_seats"] += 1
    return case


def measure(units, rows):
    assert Counter(k for u in units for k in u["serves"]) == Counter(rows.keys())
    by_group, mixed, loads = defaultdict(set), [], {}
    for u in units:
        h = u["hall"]
        loads[h] = sum(rows[k]["count"]["value"] for k in u["serves"])
        if len({rows[k]["group_id"] for k in u["serves"]}) > 1:
            mixed.append(h)
        for k in u["serves"]:
            by_group[rows[k]["group_id"]].add(h)
    return dict(
        loads=loads,
        split=sorted(g for g, hs in by_group.items() if len(hs) > 1),
        mixed=mixed,
        excess=sum(len(hs) - 1 for hs in by_group.values()),
        units=units,
    )


def refine(units, rows, loads):
    """First minimise group-hall incidence, then the number of reassigned whole rows."""
    model = cp_model.CpModel()
    assign = {k: [model.new_bool_var("") for _ in units] for k in rows}
    for choices in assign.values():
        model.add_exactly_one(choices)
    moved, visits = [], []
    for j, u in enumerate(units):
        count = sum(assign[k][j] * r["count"]["value"] for k, r in rows.items())
        model.add(count == loads[u["hall"]])
        for g in sorted({r["group_id"] for r in rows.values()}):
            used = model.new_bool_var("")
            model.add_max_equality(used, [assign[k][j] for k in rows if rows[k]["group_id"] == g])
            visits.append(used)
        for k in rows:
            old = k in u["serves"]
            model.add_hint(assign[k][j], int(old))
            if not old:
                moved.append(assign[k][j])
    model.minimize((len(rows) + 1) * sum(visits) + sum(moved))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2029
    solver.parameters.max_deterministic_time = 0.75
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError("No verified feasible assignment within budget")
    result = [
        u | dict(serves=sorted(k for k in rows if solver.value(assign[k][j])))
        for j, u in enumerate(units)
    ]
    return result, solver.status_name(status)


def study(case):
    p, b = case["project"], case["brief"]
    spec = p["joint_program"]
    if "waiting_units" in p or "hall_minima" not in spec:
        raise ValueError("Never change explicitly assigned units")
    types = spec["room_types"]
    if any(r["group_id"] != "common" for r in b["rooms"] if types[r["id"]] == "hall"):
        raise ValueError("Only the experiment's anonymous halls are eligible")
    rows = {r["id"]: r for r in b["rooms"] if types[r["id"]] == "consultation"}
    a = service_project(p, b)["waiting_units"]
    plain = measure(a, rows)
    d, status = refine(a, rows, plain["loads"])
    grouped = measure(d, rows)
    assert grouped["loads"] == plain["loads"] and grouped["excess"] <= plain["excess"]
    assert {r["hall"]: r["minimum_seats"] for r in d} == spec["hall_minima"]
    # Make the selected assignment explicit in both arms. No engine or threshold changes.
    def pin(units):
        copy = deepcopy(case)
        copy["project"]["joint_program"].pop("hall_minima")
        copy["project"]["waiting_units"] = units
        return copy

    return pin(a), pin(d), dict(plain=plain, grouped=grouped, status=status)


def paired_trial(task):
    dest, label = task
    c = anonymous(label)
    plain, grouped, stats = study(c)
    folder = dest / label
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "base.json", c)
    write(folder / "allocation.json", stats)
    for key, case in (("plain", plain), ("grouped", grouped)):
        experiment(folder / key, case, all_candidates=False)
    return label


def confirm_service(case, record):
    """Match every independently traced visit against its intended hall, including shared halls."""
    a, s, _ = recheck(case, record)
    counts = {r["id"]: r["count"]["value"] for r in case["brief"]["rooms"]}
    required = {}
    seats = {}
    for u in case["project"]["waiting_units"]:
        h = u["hall"]
        seats[h] = len(a["waiting"][h]["seats"])
        assert seats[h] >= u["minimum_seats"]
        for k in u["serves"]:
            for i in range(1, counts[k] + 1):
                clinic = f"brief:{k}:{i}"
                assert clinic not in required
                required[clinic] = h
    observed = {v["clinic"]: v["hall"] for v in s["records"]}
    assert len(observed) == len(s["records"]) and observed == required
    return dict(verified=len(required), assigned_halls=fingerprint(required), seats_by_hall=seats)


def audit(task):
    dest, label = task
    folder = dest / label
    original = get(folder / "base.json")
    assert original == anonymous(label)
    plain, grouped, stats = study(original)
    assert get(folder / "allocation.json") == stats
    for key, case in (("plain", plain), ("grouped", grouped)):
        d = folder / key
        assert get(d / "input.json") == case
        o = get(d / "options.json")
        assert o["source_sha256"] == fingerprint([case["project"], case["brief"]])
        issues = get(d / "result.json")["issues"]
        assert len(issues) == len(o["comparison"][:1]) == len(list(d.glob("r??.json")))
        if issues:
            record = get(d / "r01.json")
            assert record["metrics"] == o["comparison"][0]
            m = inspect_trial(case, record)
            assert issues[0]["geometry"] == m["geometry"]
            stats[key]["receipt"] = m
            stats[key]["check"] = confirm_service(case, record)
    return label, stats


if __name__ == "__main__":
    name = sys.argv[1]
    if Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("Supply one new subdirectory name")
    target = ROOT / name
    tasks = [(target, label) for label in LABELS]
    if len(sys.argv) == 2:
        target.mkdir(exist_ok=False)
        with ProcessPoolExecutor(max_workers=5) as pool:
            finished = tuple(pool.map(paired_trial, tasks))
            assert finished == LABELS
    else:
        assert sys.argv[2:] == ["audit"]
    with ProcessPoolExecutor(max_workers=4) as pool:
        result = dict(pool.map(audit, tasks))
    write(target / "audit.json", result)
