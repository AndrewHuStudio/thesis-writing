"""Recompute every displayed indicator from stored geometry and immutable publication receipts."""

import json
from collections import Counter
from copy import deepcopy

from shapely import Polygon, box, union_all

from core.store import Store
from experiments.spatial.sites import frozen
from layout_engine.coordination import brief, readback
from layout_engine.journeys import STAFF, journeys
from layout_engine.use import inspect
from layout_engine.validation import fingerprint, measure
from tools.draft import arrivals_delta
from tools.group_brief import BRIEF, FLOOR, ORG, PROJECT, STUDY
from tools.group_design import handoff

from .run import DATA, chosen, paired


def evaluate(size, t, intent):
    p = frozen(size)
    original = deepcopy(t)
    readback(p, intent, t)
    assert original["metrics"] == t["metrics"] and original["usage"] == t["usage"]
    if "proof" in original:
        assert original["proof"] == t["proof"]
    check = measure(p, intent, t["plan"])
    _, routes = inspect(p, intent, t["plan"])
    assert not check["errors"] and check["reachable"] == len(routes) == len(p["trips"])
    assert t["usage"]["journey_scope"] == "indoor"
    assert t["proof"]["movement"]["shared_pairs"] == t["usage"]["shared_waste_supply"]
    assert not t["proof"]["links"]["missing"]
    return {
        "p": p,
        "org": intent,
        "plan": t["plan"],
        "check": check,
        "usage": t["usage"],
        "routes": routes,
        "metrics": brief(t),
        "proof": t["proof"],
    }


def study(label, size):
    folder = DATA / label
    store = Store(folder / (size + ".sqlite3"))
    assert store.read([PROJECT])[PROJECT][1] == frozen(size) | {"spatial": True}
    state = json.loads((folder / (size + ".result")).read_bytes())
    if state["status"] != "completed" or not state["delivery"]["current"]:
        raise ValueError(f"Incomplete {size} {label}")
    floor = handoff(store)["floor"]
    pick = floor["delivery"]
    s = store.read_revision(STUDY, pick["study_revision"])[0]
    t = s["trials"][pick["candidate"] - 1]
    return store, s, t, floor


def trio(size, label):
    r = paired(size)
    assert r["input_sha256"] == fingerprint(frozen(size))
    _, _, a, f = study("A1", size)
    assert a["plan"] == r["original"]["plan"] and f["intent"] == r["intent"]
    b = chosen(r)
    store, s, c, f = study(label, size)
    assert s["paired"] and s["round"] >= 2
    start = store.read_revision(STUDY, 1)[0]
    assert start["trials"][0] == b and start["intent"] == r["intent"]
    for label0 in ("A1", label):
        src = Store(DATA / label0 / (size + ".sqlite3"))
        assert src.read([BRIEF])[BRIEF][1]["problem"] == frozen(size) | {"spatial": True}
    for rev in range(1, store.read([ORG])[ORG][0] + 1):
        reference = store.read_revision(ORG, rev)[0]["reference"]
        parent = store.read_revision(STUDY, reference["study"])[0]["trials"][reference["candidate"] - 1]
        assert parent["plan"] == reference["trial"]["plan"]
    return [evaluate(size, t, o) for t, o in [(a, r["intent"]), (b, r["intent"]), (c, f["intent"])]]


def receipt(label, size):
    folder = DATA / label

    def load(suffix):
        return (folder / (size + suffix)).read_text("utf8")

    store = Store(folder / (size + ".sqlite3"))
    events = [json.loads(l) for l in load(".events").splitlines() if l.startswith("{")]
    state = json.loads(load(".result"))
    rows = []
    for rev in range(1, 1 + store.read([STUDY])[STUDY][0]):
        s = store.read_revision(STUDY, rev)[0]
        if ORG not in s["sources"]:
            continue
        for i, t in enumerate(s["trials"], 1):
            if t.get("retained") or t.get("rollback") or t.get("from_trial"):
                continue
            rows.append(
                {
                    "study": rev,
                    "candidate": i,
                    "errors": t["errors"],
                    "seed": t["control"].get("seed"),
                    "statuses": [x["status"] for x in t["trace"]],
                    "time": sum(x["seconds"] for x in t["trace"]),
                    "before": t.get("before"),
                    "after": t.get("after"),
                }
            )
    final = store.read([FLOOR])[FLOOR][1]
    prediction = (store.read([BRIEF])[BRIEF][1] or {}).get("prediction") or {}
    orgs = []
    for rev in range(1, 1 + store.read([ORG])[ORG][0]):
        org = store.read_revision(ORG, rev)[0]
        orgs.append(
            {
                "source": org.get("reference", {}).get("study"),
                "strategy": org["decision"],
                "ports": org["intent"].get("work_doors"),
            }
        )
    decision = {}
    if final:
        pick = final["delivery"]
        t = store.read_revision(STUDY, pick["study_revision"])[0]["trials"][pick["candidate"] - 1]
        decision = {"choice": pick, "restore": t.get("rollback", False), "rationale": final["decision"]}
    return dict(
        status=state["status"],
        model=state["model"],
        duration=float(load(".seconds")),
        predictions={
            k: prediction.get(k) for k in ["input_sha256", "checkpoint_sha256", "freeze_run_sha256"]
        },
        requests=Counter(e["agent"] for e in events if e["kind"] == "model_request"),
        failed_tools=Counter(
            e["receipt"]["tool"] for e in events if "receipt" in e and not e["receipt"]["ok"]
        ),
        orgs=orgs,
        runs=rows,
        **decision,
    )


def alternate_walks(x):
    """Offline counterfactual: remove waiting interfaces, keep every door coordinate and task stop."""
    p, plan = x["p"], x["plan"]
    waiting = {k for k, r in p["rooms"].items() if r["kind"] == "hall"}
    doors = [d for d in plan["doors"] if d["kind"] == "entry" or not waiting.intersection([d["a"], d["b"]])]
    trips = [r for r in p["trips"] if r["role"] in STAFF]
    routes, errors = journeys(p | {"trips": trips}, x["org"], plan | {"doors": doors})
    assert len(routes) + len(errors) == len(trips)
    return routes, errors


def avoid_wait(x):
    routes, errors = alternate_walks(x)
    return {"indoor_m": {r["id"]: r["indoor"] for r in routes}, "blocked": errors}


def repairs(a, b):
    def defects(x):
        b = x["proof"]["boundary"]
        return {
            "step": {(r["pair"][0], r["pair"][1], r["edge"]) for r in b["short_steps"]},
            "via_wait": set(x["proof"]["movement"]["through_wait"]),
        }

    initial, final = defects(a), defects(b)
    steps = initial["step"] - final["step"]
    # Only count steps actually aligned, not lost contacts or offsets shifted above threshold.
    bb = b["plan"]["boxes"]
    shared = {(a, b) for a, b, _ in b["proof"]["boundary"]["shared"]}
    matched = [r for r in sorted(steps) if r[:2] in shared and bb[r[0]][r[2]] == bb[r[1]][r[2]]]
    footprint = union_all([box(*r) for r in bb.values()])
    vacant = []
    for g in a["proof"]["boundary"]["voids"]:
        poly = Polygon(g["outline"], g["holes"])
        vacant.append(
            {"before_m2": g["axis_m2"], "outside_new_footprint_m2": round(poly.difference(footprint).area, 4)}
        )
    return {
        "vacant": vacant,
        "aligned": matched,
        "new_steps": sorted(final["step"] - initial["step"]),
        "work_fixed": sorted(initial["via_wait"] - final["via_wait"]),
        "work_added": sorted(final["via_wait"] - initial["via_wait"]),
        "gates": arrivals_delta(a["plan"]["entries"], b["plan"]["entries"]),
    }


def indicators(x):
    b = x["proof"]["boundary"]
    return dict(
        x["metrics"] | x["proof"]["movement"],
        journeys=x["usage"]["journeys"],
        columns=x["proof"]["columns"],
        opening_intent=x["proof"]["links"],
        mismatched=x["proof"]["mismatches"],
        offline_avoid_wait=avoid_wait(x),
        short_steps=b["short_steps"],
        other_recesses=b["other_recesses"],
        plan_id=x["check"]["plan_id"],
    )


if __name__ == "__main__":
    import sys

    labels = sys.argv[1:]
    audit = {}
    for folder in [DATA / "A1", *sorted(DATA.glob("C[0-9]*"))]:
        audit[folder.name] = {
            k: receipt(folder.name, k) for k in "LMS" if (folder / (k + ".seconds")).exists()
        }
    for label, data in list(audit.items()):
        print(
            label,
            [(k, r["status"], len(r["orgs"]), len(r["runs"]), r.get("restore")) for k, r in data.items()],
        )
    if labels:
        audit["paired"] = {}
        for size, label in zip("LMS", labels, strict=True):
            group = trio(size, label)
            audit["paired"][size] = {
                "source": label,
                "metrics": list(map(indicators, group)),
                "AB": repairs(*group[:2]),
                "BC": repairs(*group[1:]),
            }
            for treatment, x in zip("ABC", group):
                print(size, treatment, x["metrics"], x["proof"]["movement"]["shared_unique_m"])
    (DATA / "results.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), "utf8")
