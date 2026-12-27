"""Build readable route, local and macro checkpoints without altering any receipt."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys

from cases import HERE, OUT, inputs, replay

CP = HERE / "checkpoints"


def read(path):
    return json.loads(path.read_bytes())


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def floor(stage, overrides=None):
    records = {}
    previous = read(CP/"01.json")
    for n in (46,80,193):
        records[n] = {}
        for arm in ("old","new"):
            label = (overrides or {}).get((n,arm),stage)
            path = CP/f"{label}-{n}-{arm}.json"
            meta = read(path)
            assert meta["original"] == previous["cases"][str(n)]["metadata"]["input_sha256"]
            assert meta["seed"] == previous["cases"][str(n)]["metadata"]["seed"]
            raw = replay.ACCEPTANCE/meta["receipt"]
            study = read(raw)["study"]
            searches = [study["geometry_trial"]["search"]] if n == 193 else [q["solver"] for q in study["search"]]
            entries = []
            for j,search in enumerate(searches):
                for ev in search["events"]:
                    pos = ev["position"]
                    partition = pos["partition"]
                    root = partition["joint_macro"]
                    capacity = root["capacity_refinement"]
                    hint = capacity.get("joint_receivers",{})
                    problems = capacity.get("repair_scope",{}).get("conflicts",[])
                    regional = Counter(q["status"] for q in partition["local"])
                    entries.append(dict(variant_index=j, turn=ev["turn"], area_seed=root["seed"],
                                        solver=pos["status"], regions=regional,
                                        region_accepted=partition["verified_regions"],
                                        rigid_symmetry=[q["region"] for q in partition["local"]
                                                        if "local_orientation" in q["witness"]],
                                        hint_status=hint.get("witness",{}).get("status"),
                                        hint_nodes=len(hint.get("nodes",[])), hint_pair=hint.get("service_pair"),
                                        mismatched_hint_contacts=len(problems),
                                        affected=[r["id"] for r in problems[:5]],
                                        pharmacy_slots=ev["options"].get("_dispense_0")))
            summary = {k:meta[k] for k in ("input_sha256","original","model","seed","plan","status","floor_errors")}
            summary.update(source=path.name, receipt=meta["receipt"], receipt_sha256=fingerprint(raw), events=entries,
                           regional_counts=sum(e["region_accepted"] for e in entries),
                           conditional_placements=sum(e["hint_status"] in ("OPTIMAL","FEASIBLE") for e in entries),
                           physical_checks=meta["measured"] or {k:"not measured, no floor coordinates" for k in
                           ("boundary","doors","posts","clearance","area","voids","courtyard","patient",
                            "staff","logistics","waste")})
            records[n][arm] = summary
            print(n,arm,summary["status"],"regional",summary["regional_counts"],"hints",
                  summary["conditional_placements"],"mismatch", [x["mismatched_hint_contacts"] for x in entries])
        for key in ("seed","model","original"):
            assert records[n]["old"][key] == records[n]["new"][key]
        for key in ("site_hash","room_hash","gross","roles"):
            a,b = [read(HERE/"inputs"/f"{n}-{arm}.json")["variants"]["0"][key] for arm in ("old","new")]
            assert a == b
    result = dict(stage=stage, handler="runtime.tools[study_ground_floor].run → layer_search.solve → "
                  "regional_portfolio.solve_portfolios → capacity_refinement._refine → coordination_graph.coordinate",
                  fixes="port_compatibility.receiver_conflicts, layer_search.solve, receiver_projection.joint_hint",
                  previous="cleanup batch 08, 16 UNKNOWN and 1 INFEASIBLE (80-room turn 1, zero-based)",
                  regression="macro/green.log; projection-green.log; role-green.log; regional-green.log",
                  note="No certified geometry from subproblems. A budget timeout is not infeasibility.",
                  remaining="Whole-floor column grid, occupied shape and role paths require all rooms simultaneously.",
                  conflict="macro/cycle.json", cases=records)
    if stage != "03":
        result.update(regional_change="regional_portfolio.local_portfolio D4 symmetry and compact occupied cells",
                      precursor="03.json", diagnostic="macro/clinic-ports.json")
    updates = {
        "06": ("05", "receiver_projection.joint_hint uses explicit clinical scope for untyped registers",
               "branch-red.log, branch-green.log, regression-final.log"),
        "07": ("06", "port_compatibility._frontage_gaps checks 2-end overhang, minimum overlap and short side",
               "front-red.log, front-green.log, regression-07.log"),
        "08": ("07", "layer_search.solve keeps ranked surviving slots instead of raw order after screening",
               "regression-08.log, v11-check07.log, macro/recheck.log"),
    }
    if stage in updates:
        earlier, change, tests = updates[stage]
        result.update(precursor=earlier+".json", change=change, regression=tests,
                      evidence=["macro/region24.json","macro/region25.json","macro/geometry-proof.json"])
        before = read(CP/(earlier+".json"))["cases"]
        for n, pair in records.items():
            for arm, row in pair.items():
                prior = before[str(n)][arm]
                assert row["input_sha256"] == prior["input_sha256"]
                keys = ("regional_counts", "conditional_placements", "status")
                row["previous"] = {k:prior[k] for k in keys}
                row["excluded_slots"] = [sum(map(len,s.values())) for s in read(CP/row["source"])["blocked"]]
                if stage == "08":
                    study = read(replay.ACCEPTANCE / row["receipt"])["study"]
                    searches = ([study["geometry_trial"]["search"]] if n == 193
                                else [q["solver"] for q in study["search"]])
                    affected = set()
                    for search in searches:
                        groups = search["events"][0]["position"]["partition"]["contract"]["regions"]
                        joint = {u for r in groups if len(r["units"]) > 1 for u in r["units"]}
                        affected.update(joint.intersection(search.get("receiver_conflicts", {})))
                        for event in search["events"]:
                            for u, blocked in search.get("receiver_conflicts",{}).items():
                                assert not set(map(int,blocked)).intersection(event["options"][u])
                    assert bool(affected) == row["source"].startswith("08-")
                    row["joint_units_affected_by_ranking"] = sorted(affected)
    replay.save(CP/f"{stage}.json", result)


def local():
    pairs = {}
    for label in ("46","80","80-ent","193"):
        path = HERE/"local"/"verified"/(label+".json")
        raw = read(path)
        rows = {k:raw[k] for k in ("old","new")}
        old,new = rows.values()
        for field in ("rooms","common_sha256","source_sha256","seed","pitch","boundary","gross","anchors"):
            assert old[field] == new[field]
        pair = {k:old[k] for k in ("rooms","common_sha256","source_sha256","seed","pitch","gross")}
        pair.update(receipt=path.relative_to(HERE).as_posix(), sha256=fingerprint(path))
        for arm,rec in rows.items():
            s = rec["summary"]
            assert s["clinical_walk_pass"] == (arm == "new") and s["verified"] == s["openings"]
            assert not s["floor_pass"]
            pair[arm] = s
        pairs[label] = pair
    replay.save(CP/"04.json",dict(pairs=pairs, diagnostics="local/probe.py → coordinate → assemble → posts → "
                "traffic_review.review → routes._trace; independently replayed by local/readback.py",
                before="0/13 staff after office bypass waiting", after="13/13, one independent, 12 shared",
                controls="Local CP only. Same branch, all anchors and physical rooms. 80 reserves 0.13 m² post allowance "
                         "inside the target area band. 193 tests a two-branch orientation.",
                remaining="All partial enclosures fail. Logistics/waste measured to gate receivers only.",
                verification="local/readback-final.log", images=["local/joint.png","local/independent.png"]))


if __name__ == "__main__":
    for stage in sys.argv[1:]:
        if stage=="04":
            local()
        elif stage in ("06","08"):
            prior, affected = ("05",(46,)) if stage=="06" else ("07",(46,193))
            reuse = {(n,a):prior for n in (46,80,193) for a in ("old","new")
                     if not (a=="new" and n in affected)}
            floor(stage, reuse)
        else:
            floor(stage)
