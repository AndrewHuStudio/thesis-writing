"""Paired controls. Keep the brief, site or measured architecture fixed in turn."""

from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from math import isclose

from experiments.layout10.audit_site import check_change
from experiments.layout10.bench import get, write
from tools.layout11.detail import detail
from tools.layout11.local import expand
from tools.layout11.search import checked, revise, solve
from tools.layout_geometry.audit import fingerprint

from . import OUT
from .bench import sources, verify


def read(key):
    base = OUT / "historic" / key
    return get(base / "input.json"), get(base / "r01.json")


def record(dest, case, p):
    dest.mkdir(parents=True)
    write(dest / "input.json", case)
    write(dest / "r01.json", p)
    result, paths = verify(case, p)
    write(dest / "result.json", result)
    write(dest / "routes.json", paths)
    if not result["ok"]:
        raise ValueError(f"Independent check failed: {dest.name}")
    return p["metrics"]


def commission(dest, key):
    case, original = read(key)
    c = deepcopy(case)
    # Same site. Add four consultations and two treatment rooms to the first department.
    for r in c["schedule"]:
        if r["group"] == c["schedule"][0]["group"]:
            r["count"] += {"consultation": 4, "treatment": 2}.get(r["kind"], 0)
    c.pop("request", None)
    c["revision"] = "首科增加四间诊室、两间治疗室，单间面积沿用原值。"
    journal = {}
    plans = solve(c["project"], c["schedule"], c["required"], journal=journal)
    target = dest / ("brief" + key)
    write(dest / ("brief" + key + ".json"), journal)
    before = original["metrics"]
    if not plans:
        return {"case": key, "ok": False, "failure": journal["failure"]}
    after = record(target, c, plans[0])
    if before["rooms"] + 6 != after["rooms"] or case["project"] != c["project"]:
        raise ValueError("Commission control failed")
    return {"case": key, "ok": True, "before": before, "after": after}


def ablate(dest, key):
    c, p = read(key)
    # Do not move the waiting suite or change the brief.
    args = p["params"] | {"staff_access": False}
    q = checked(
        c["project"], detail(c["project"], deepcopy(p["rooms"]), args, c["required"]), c["required"]
    )
    if p["rooms"] != q["rooms"] or p["walls"] != q["walls"]:
        raise ValueError("Ablation moved the rooms")
    after = record(dest / ("staff" + key), c, q)
    return {"case": key, "before": p["metrics"], "after": after}


def local(dest):
    c, parent = read("F")
    key = "brief:storeA:1"
    updated, q = expand(c, parent, key, 3)
    m = record(dest / "expand", updated, q)
    old = {r["id"]: r["box"] for r in parent["rooms"]}
    changed = [r["id"] for r in q["rooms"] if r["box"] != old[r["id"]]]
    if changed != [key] or not isclose(m["net_m2"] - parent["metrics"]["net_m2"], 3, abs_tol=0.001):
        raise ValueError("Unexpected propagation")
    target = next(r["id"] for r in q["rooms"] if r["kind"] == "consultation")
    r = revise(updated["project"], q, target, "widen", updated["required"])
    record(dest / "door", updated, r)
    change = check_change(updated, q, r, {"door_id": "D-" + target, "room_id": target, "action": "widen"})
    if not change["ok"] or change["doors_changed"] != ["D-" + target]:
        raise ValueError(change)
    return {
        "room": key,
        "delta": 3,
        "changed": changed,
        "door": change,
        "lineage": [p["digest"] for p in (parent, q, r)],
    }


def main(name):
    lock = get(OUT / "historic/freeze.json")
    if lock["files"] != sources() or not name.isalnum():
        raise RuntimeError("Source changed or invalid destination")
    dest = OUT / name
    dest.mkdir()
    with ProcessPoolExecutor(6) as pool:
        brief = [pool.submit(commission, dest, k) for k in ("O1", "D1", "O2")]
        access = [pool.submit(ablate, dest, k) for k in ("O1", "F", "O2", "D0")]
        delta = local(dest)
        result = {
            "source": fingerprint(sources()),
            "local": delta,
            "brief": [f.result() for f in brief],
            "staff": [f.result() for f in access],
        }
    write(dest / "summary.json", result)
    print(delta)
    print([(x["case"], x["ok"]) for x in result["brief"]])


if __name__ == "__main__":
    import sys

    main(sys.argv[1])
