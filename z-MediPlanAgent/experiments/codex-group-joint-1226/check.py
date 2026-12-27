"""Re-read raw runs, compare controls and phase inputs, check actual pose records."""
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
import sys
from pathlib import Path

from baseline import ROOT, PREV, replay, save, inputs, inventory
from axis import proof as front_proof
from perimeter import proof as wall_proof
from layout_engine.traffic import OPENINGS
from layout_engine.building_review import check_posts
from layout_engine.floor_check import passage_errors
from layout_engine.boundaries import enclosure
from layout_engine.fit_detail import cuts
from layout_engine.metric_precision import box
from measure import clear_strip
from shapely import union_all
from joint import subgraph


def read(path):
    return json.loads(path.read_bytes())


def receipt(arm,n):
    label = f"study-{arm}-{n}-new"
    meta = read(ROOT / "checkpoints" / (label+".json"))
    path = replay.ACCEPTANCE / meta["receipt"]
    raw = read(path)
    for k in ("model","input_sha256","control","seed","status","plan"):
        assert raw["metadata"][k] == meta[k]
    study = raw["study"]
    searches = ([study["geometry_trial"]["search"]] if n==193 else
                [t["solver"] for t in study["search"]])
    events = [e for r in searches for e in r["events"]]
    assert not meta["plan"] and not meta["measured"]
    assert all("boxes" not in e["position"] for e in events)
    record = dict(request=meta["input_sha256"],model=meta["model"],control=meta["control"],
                  receipt=meta["receipt"],hash=sha256(path.read_bytes()).hexdigest(),
                  rounds=len(events),seconds=meta["seconds"],plan=False,
                  status=Counter(e["position"]["status"] for e in events),
                  unverified=["rooms","openings","gross","enclosure","court","gates",
                              "columns","clearance","measured journeys"],turns=[])
    assert len(events)=={46:10,80:5,193:2}[n]
    for e in events:
        part = e["position"]["partition"]
        cap = part["joint_macro"]["capacity_refinement"]
        geo = cap.get("joint_receivers",{}).get("witness",{})
        record["turns"].append(dict(turn=e["turn"],admitted=part["verified_regions"],
               local_counts=Counter(q["status"] for q in part["local"]),
               hint=geo.get("status"),conflict_count=len(cap.get("repair_scope",{}).get("conflicts",[])),
               local_budget=part["local_budget"],spent=part["deterministic_local"],
               region_seeds=[q["witness"]["seed"] for q in part["local"]]))
    return record,events


def audit(d, part, arm):
    g = d["graph"]
    regions = {r["id"]:r for r in part["contract"]["regions"]}
    measured = {}
    for result in part["local"]:
        w = result["witness"]
        if w.get("mode") != "joint":
            continue
        key = result["region"]
        region = regions[key]
        assert w["deterministic"] <= part["local_budget"]+1e-6
        rows = []
        hosts = set(region["receivers"]+region["members"])
        graph = subgraph(g,hosts)
        ids = {e["id"] for e in graph["relations"] if e["level"]=="must" and e["type"] in OPENINGS}
        if arm=="recess":
            before = read(ROOT / "recess/variants.json")[key]
            assert all(a["cp"].get("boxes")==b["cp"].get("boxes") and
                       a["result"]["accepted"]==b["result"]["accepted"]
                       for a,b in zip(before,w["candidates"],strict=True))
        elif key in ("region/24","region/25"):
            case = read(ROOT / f"shape7/{key[-2:]}.json")
            assert case["candidates"][0]["cp"]["boxes"]==w["candidates"][0]["cp"]["boxes"]
            assert case["seed"]==w["seed"]
        for q in w["candidates"]:
            v = q["result"]
            summary = dict(mode=q["mode"],cp=q["cp"]["status"],post=v["grid"].get("status"),
                           accepted=v["accepted"],errors=v["errors"])
            rows.append(summary)
            if not v["accepted"]:
                continue
            plan = v["plan"]
            assert not v["errors"] and v["review"]["errors"] == v["pending_entrances"]
            assert plan["doors"] == cuts(graph,q["cp"])
            assert len(plan["doors"])==len(ids) and ids <= set(v["review"]["verified"])
            assert set(plan["boxes"])==hosts
            assert not passage_errors(plan,g,d["sizes"])
            assert not plan["courts"] and enclosure(plan)==v["enclosure"]
            assert not any(v["enclosure"][k] for k in ("axis_holes","unassigned_m2","wall_cavities_m2"))
            issues = []
            posts = check_posts(plan,union_all([box(*r) for r in plan["boxes"].values()]),issues)
            assert not issues and posts["count"]>0
            widths={k:clear_strip(r,plan["columns"]) for k,r in plan["boxes"].items()
                    if graph["nodes"][k].get("transit")}
            assert all(d["sizes"][k]["short"]<=v+1e-7 for k,v in widths.items())
            summary.update(openings=len(ids),columns=posts["count"],minimum=min(widths.values()),
                           pending=len(v["pending_entrances"]),unassigned_m2=v["enclosure"]["unassigned_m2"])
        measured[key] = dict(service=w["topology"]["feedback"]["service"],seed=w["seed"],
                    budget=w["budget"],spent=w["deterministic"],alternatives=rows,
                    domain=len(part["port_compatibility"]["domains"][key]))
    bound = wall_proof(d,part)
    print(arm,"slots",sum(r["accepted"] for q in measured.values() for r in q["alternatives"]),
          "perimeter",bound["lower_bound_dm"],bound["max_perimeter_dm"],"with tails",bound["with_tails_dm"],flush=True)
    return dict(local=measured,front_issues=front_proof(part)["conflicts"],perimeter=bound)


def main():
    paired = read(ROOT/"paired/summary.json")
    _,d = inputs(193)
    report = dict(layout={}, measured={}, packages={k:version(k) for k in ("ortools","shapely","networkx","pillow","pytest")})
    for n in (46,80,193):
        arms = report["layout"][n] = {}
        for arm in (("control","joint","corner","reverse","recess") if n==193 else ("control","joint")):
            row,events = receipt(arm,n)
            arms[arm] = row
            assert row["request"]==paired["cases"][str(n)]["input_sha256"]
            assert row["control"] == arms["control"]["control"]
            assert row["status"] == arms["control"]["status"]
            assert [t["region_seeds"] for t in row["turns"]] == [t["region_seeds"] for t in arms["control"]["turns"]]
            if n==193 and arm!="control":
                report["measured"][arm] = audit(d,events[0]["position"]["partition"],arm)
            print(n,arm,row["status"],sum(t["admitted"] for t in row["turns"]),flush=True)
    verify = read(ROOT/"checkpoints/01.json")["input_sha256"]
    after = inventory()
    assert after==verify, [k for k in set(after)|set(verify) if after.get(k)!=verify.get(k)]
    report.update(protected=len(after),measurement="Per-offer isolated assemblies, not additive across regions.",
                  protocol="Unmodified controls, original clinical graph. No full-floor geometry.")
    dest = ROOT/"checkpoints/09.json"
    if dest.exists():
        assert json.loads(json.dumps(report)) == read(dest)
    else:
        save("checkpoints/09.json",report)


if __name__=="__main__":
    main()
