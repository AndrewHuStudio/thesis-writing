"""Paired, pre-layout Topology replay, with a separate post-hoc readback of four verified subsets."""
from collections import Counter
from copy import deepcopy
import json
from math import isclose, sqrt
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from jsonschema import validate

HERE = Path(__file__).resolve().parent
PREV = HERE.parents[1] / "codex-clinical-topology-1226"
MEDIGRAPH = HERE.parents[3] / "m-MediGraph/experiments/codex-gcn-design-relations-1226"
sys.path[:0] = [str(PREV), str(PREV / "local"), str(HERE.parent / "contract"), str(MEDIGRAPH)]
from cases import choose, data, proposal, replay, runtime
from routes import audit
from core.store import Store
from group_scope import allocate
from feedback import revise
import brief_graph as bg
import group_control


def review_counts(kinds):
    """Re-use published training coefficients without opening donor labels, plans or target edges.

    In each fold, all the released examples for these three use pairs are uncapped.
    A record count divided by sqrt(opportunities) is therefore the fitted coefficient.
    Preserve the five estimates separately. No threshold, rounding or added door constraint.
    """
    types = list(kinds.values())
    pair_index = np.stack(np.triu_indices(len(types), 1), axis=1)
    row = dict(sid=f"frozen-programme-{len(types)}", source="offline-design",
               types=types, n=len(types), ij=pair_index)
    evidence = []
    for fold in range(5):
        path = MEDIGRAPH / "run01/audit" / f"group{fold}.json"
        examples = [g for sample in bg.read(path).values() for g in sample["groups"]]
        keys = [("consultation", k) for k in ("hall", "office", "staff_support") if k in types]
        estimates = {}
        for key in keys:
            subset = [g for g in examples if tuple(g["types"]) == key]
            assert subset and all(g["opportunities"] > g["count"] >= 0 for g in subset)
            rate = subset[0]["count"] / sqrt(subset[0]["opportunities"])
            support, = {(g["sources"], g["positive_sources"]) for g in subset}
            assert all(isclose(rate * sqrt(g["opportunities"]), g["count"]) for g in subset)
            estimates[key] = (rate, *support)
        split = bg.read(path.with_name(f"fold{fold}.json"))
        model = dict(estimates=estimates, plans=set(split["sets"]["train"]), sources=set(split["sources"]["train"]))
        _, prediction = group_control.predict(model, row)
        relevant = [g for g in prediction["groups"] if tuple(g["types"]) in estimates]
        assert len(relevant) == len(keys)
        evidence.append(dict(source=f"run01/audit/{path.name}", sha256=bg.sha(path), estimates=relevant))
    return evidence


def inventory(b):
    """The clinical scope only. No claim of a full five-channel commission document."""
    p = b["problem"]
    schedule = p["rooms"]
    classified = b.get("clinical", {}).get("rooms", schedule)
    kinds = {k: classified[k]["kind"] for k in schedule}
    journeys = p.get("trips", p.get("source_contract", {}).get("journeys", []))
    rooms = {}
    for k, r in schedule.items():
        visits = [(t["id"], i) for t in journeys for i, stop in enumerate(t["stops"]) if stop == k]
        constraints = {f: r[f] for f in ("area", "cap", "range_m2", "short", "places",
                                         "min_area", "max_area", "mindim") if f in r}
        rooms[k] = dict(id=k, group_id=r["service"], name=r["name"].rstrip("0123456789"),
                        role={"hall":"waiting", "office":"staff", "staff_support":"staff"}.get(kinds[k], kinds[k]),
                        kind=kinds[k], visits=visits, signature=replay.digest([constraints, visits]))
    doc = dict(scope="Partial clinical inventory only", rooms=list(rooms.values()), relations=[],
               departments=dict.fromkeys(r["service"] for r in schedule.values()))
    bg.membership(doc, False)
    for service in doc["departments"]:
        def select(kind):
            return [k for k, r in rooms.items() if r["group_id"] == service and kinds[k] == kind]

        clinics = select("consultation")
        if not clinics:
            continue
        waits = select("hall")
        offices = select("office") or select("staff_support")
        bg.add(doc, "同业务", "建议", "waiting_scope", waits, clinics, "services clinical sharing",
               1, "waiting_scopes", "沿用同科候诊服务假设，非实建门位。", proposal=True)
        bg.add(doc, "同业务", "建议", "staff_team", offices, clinics, "services clinical prior_policy",
               1, "staff_scope", "同科办公，未另设医办者取同科工作间。", proposal=True)
    doc["refs"] = dict(services="design_brief.problem.rooms[*].service",
                       clinical="design_brief.clinical.rooms[*].kind or problem.rooms[*].kind",
                       sharing=b["sharing"], prior_policy="codex-clinical-topology-1226/cases.py:choose")
    assert all(set(r["source"]) <= doc["refs"].keys() for r in doc["relations"])
    groups = allocate(rooms, doc["relations"])
    assert Counter(k for g in groups for k in g["clinics"]) == Counter(k for k in rooms if kinds[k] == "consultation")
    estimates = review_counts(kinds)
    for group in groups:
        # Keep clinical coverage (integer, by service) distinct from the pooled, fractional contact estimate.
        group["coverage"] = {"patient": len(group["clinics"]), "staff": len(group["clinics"])}
        kinds_to_review = {kinds[k] for k in group["waiting"] + group["office"]}
        totals = {key: sum(g["count"] for f in estimates for g in f["estimates"]
                           if g["types"][1] == key) / len(estimates) for key in kinds_to_review}
        group["review_only"] = sorted(kinds_to_review, key=lambda k: (-totals[k], k))
    return doc, groups, estimates


def inspect_prior(groups, estimates, prediction):
    """Contrast recorded direct-link proposals with the actual coverage obligation."""
    offered = [frozenset((r["from_id"], r["to_id"])) for r in prediction["candidates"]]
    tally = dict(registered_candidates=len(offered), enabled=prediction["status"] != "disabled")
    for role in ("waiting", "office"):
        pairs = {frozenset((k, c)) for g in groups for k in g[role] for c in g["clinics"]}
        tally[role] = dict(scoped_role_pairs=len(pairs), offered=sum(pair in pairs for pair in offered))
    by_use = {}
    for fold in estimates:
        for item in fold["estimates"]:
            key = "/".join(item["types"])
            bucket = by_use.setdefault(key, dict(opportunities=item["opportunities"], counts=[]))
            assert bucket["opportunities"] == item["opportunities"]
            bucket["counts"].append(item["count"])
    for bucket in by_use.values():
        bucket["mean"] = sum(bucket["counts"]) / len(bucket["counts"])
    print("registered prior direct candidates vs service endpoints", tally, flush=True)
    return dict(registered=tally, proposed_direct_records_by_use=by_use)


def bind(groups, policy):
    """Hold only the already registered trial modes, levels and rationale. Endpoints come from allocate."""
    routes = []
    for group in groups:
        if (group["waiting_count"] != 1 or group["office_count"] != 1
                or len(group["waiting"]) != 1 or len(group["office"]) != 1):
            raise ValueError("unresolved role alternatives")
        choice = policy[group["service"]]
        routes.append(dict(waiting=group["waiting"][0], office=group["office"][0],
                           clinics=group["clinics"], **choice))
    return routes


def negative_controls(doc, groups, policy):
    rooms = {r["id"]: r for r in doc["rooms"]}
    failures = {}
    for case in ("cross_service", "promote_proposal", "excess_count", "overlap", "unknown_count"):
        rows = deepcopy(doc["relations"])
        waits = [r for r in rows if r["action"] == "waiting_scope"]
        if case == "cross_service":
            waits[0]["from_ids"] = waits[1]["from_ids"]
        if case == "promote_proposal":
            waits[0]["priority"] = "必需"
        if case == "excess_count":
            waits[0]["demand"]["count"] = 2
        if case == "overlap":
            waits[0]["to_ids"].append(waits[0]["to_ids"][0])
        if case == "unknown_count":
            waits[0]["demand"]["count"] = None
        try:
            bind(allocate(rooms, rows), policy)
        except ValueError as err:
            failures[case] = str(err)
        else:
            raise AssertionError(f"accepted bad input: {case}")
    reversed_rooms = dict(reversed(list(rooms.items())))
    rev = allocate(reversed_rooms, doc["relations"])
    assert [set(r["clinics"]) for r in rev] == [set(r["clinics"]) for r in groups]
    return failures


def organize(n, frozen, routes):
    seed = {k: value for k, (_, value) in frozen.items() if k != "ground_organization"}
    with TemporaryDirectory(dir=HERE) as temp:
        store = Store(Path(temp) / "working.sqlite3")
        store.seed(seed)
        rt = runtime(n, store)
        assert "organize_ground_floor" in rt.agents["topology"].tools
        tool = rt.tools["organize_ground_floor"]
        args = proposal(n) | dict(clinical_routes=routes)
        validate(args, tool.parameters)
        result = tool.run(args, store.read)
        assert all(store.read([k])[k] == frozen[k] for k in seed)
        return result, args


def run(n):
    frozen, call = replay.source(n)
    b = frozen["design_brief"][1]
    doc, groups, estimates = inventory(b)
    control = choose(b)
    policy = {b["problem"]["rooms"][r["waiting"]]["service"]:
              {k: r[k] for k in ("mode", "level", "basis")} for r in control}
    failed = negative_controls(doc, groups, policy)
    routes = bind(groups, policy)
    org, args = organize(n, frozen, routes)
    revised = frozen | {"ground_organization": (1, org)}
    reference = bg.read(PREV / f"inputs/{n}-new.json")
    base_org, base_call = organize(n, frozen, control)
    assert base_call == reference["args"] and base_org == reference["organization"]
    assert routes == control and base_org == org and args == base_call
    assert replay.digest([frozen, call]) == reference["source_hash"]
    assert replay.digest([revised, call]) == reference["input_sha256"]
    baseline = bg.read(PREV / "checkpoints/08.json")["cases"][str(n)]["new"]
    assert baseline["input_sha256"] == reference["input_sha256"]
    variants = {}
    for v in range(2 if n == 46 else 1):
        p, d = data(n, v, revised)
        source = f"{n}-new" + ("-v1" if v else "")
        prev = bg.read(PREV / "inputs" / (source + "-compiled.json"))
        assert replay.digest(d) == replay.digest(prev)
        audit_result = audit(p, d)
        fields = reference["variants"][str(v)]
        assert replay.digest(p["layout_site"]) == fields["site_hash"]
        assert replay.digest(p["rooms"]) == fields["room_hash"]
        assert p["gross"] == fields["gross"] and len(p["rooms"]) == n
        assert audit_result["graph_id"] == fields["graph_id"]
        assert not audit_result["patient_controlled_exposure"] and fields["roles"] == audit_result["roles"]
        counts = audit_result["counts"]
        assert counts == fields["counts"]
        assert counts["staff_office_to_clinic_no_wait"] == counts["patient_via_wait"] == counts["clinics"]
        rel = [e for e in d["graph"]["relations"] if e["level"] == "must"]
        contacts = [e for e in rel if e["type"] in ("door", "open", "window", "wall", "interface")]
        work = [e for e in contacts if e["id"].startswith("clinical/door/") and e["roles"] == ["staff"]]
        clinics = {k for g in groups for k in g["clinics"]}
        direct = [e for e in work if {e["a"],e["b"]} & clinics]
        bypass = [c for c in audit_result["clinics"] if any(r["no_wait"] for r in c["staff"])]
        assert len(bypass) == len(clinics) and len(direct) == sum(r["mode"] == "independent" for r in routes)
        assert all(e["type"] == "door" for e in work)
        nominal = {e["id"] for e in contacts if e["type"] in ("window","wall")}
        for c in bypass:
            for route in c["staff"]:
                assert not nominal.intersection(route["no_wait"]["cuts"])
        variants[v] = dict(compiled_sha256=replay.digest(d), graph_id=fields["graph_id"],
                           same_as_control=True, counts=counts, roles=audit_result["roles"],
                           must=Counter(e["type"] for e in contacts), direct_clinic_staff=len(direct),
                           staff_contacts=[e["id"] for e in work], exposure=audit_result["patient_controlled_exposure"])
    pred = b["prediction"]
    meta = dict(model=pred["model"], prediction_sha256=replay.digest(pred), checkpoint=pred.get("checkpoint_sha256"),
                prior_comparison=inspect_prior(groups, estimates, pred),
                prediction_seed=pred.get("seed"), layout_seed=baseline["seed"], gross=p["gross"],
                source_hash=reference["source_hash"], input_sha256=reference["input_sha256"],
                control=f"codex-clinical-topology-1226/inputs/{n}-new.json", same_registered_input=True,
                variants=variants, services=len(groups), clinical_waits=sum(len(g["waiting"]) for g in groups),
                clinics=len(clinics), scope_options_before=len(clinics)*sum(len(g["waiting"]) for g in groups),
                scope_options_after=sum(len(g["waiting"])*len(g["clinics"]) for g in groups),
                exchangeable=sum(len(s) for g in groups for s in g["exchangeable"]),
                negative_controls=failed, rooms_delta=0, required_contact_delta=0)
    print("paired", n, meta["services"], "services", meta["scope_options_before"], "->",
          meta["scope_options_after"], "same input", meta["input_sha256"],
          "work contacts", len(work), "independent", len(direct), "rejections", failed, flush=True)
    package = dict(organization=org, args=args, source_hash=meta["source_hash"], input_sha256=meta["input_sha256"],
                   variants=reference["variants"], clinical_scope=doc, allocated=groups, fixed_policy=policy,
                   historical_counts_only=estimates)
    return meta, package


def feedback_check(pack):
    """Accept only the diagnosed services. These suggestions are not placement certificates."""
    frozen, _ = replay.source(193)
    _, d = data(193, 0, frozen | {"ground_organization": (1, pack["organization"])})
    graph, sizes = d["graph"], d["sizes"]
    cases = {}
    for n in (24, 25):
        failed = bg.read(HERE.parent / f"red/{n}.json")
        assert replay.digest(graph) == failed["graph_hash"] and pack["input_sha256"] == failed["input_hash"]
        region = failed["group"]
        proposal = revise(graph, sizes, region, failed=failed)
        assert proposal["service"] == failed["service"]
        scope, = [g for g in pack["allocated"] if g["service"] == proposal["service"]]
        assert scope["waiting"] == [proposal["waiting"]] and scope["office"] == [proposal["office"]]
        assert set(scope["clinics"]) == set().union(*proposal["clinics"].values())
        options = proposal["options"]
        assert len(options) == 12 and len({tuple(sorted(o["faces"].items())) for o in options}) == 12
        a, b, c, h, trunk = [e["id"] for e in proposal["contacts"]]
        assert options[0]["faces"] == {a:3, b:3, c:1, h:1, trunk:2}
        for option in options:
            f = option["faces"]
            assert set(f) == set(failed["sufficient"])
            assert f[a] == f[b] == (f[c]+2) % 4 == (f[h]+2) % 4 and f[trunk] != f[a]
        # Rotation and reflection preserve the incident angles at each distributor.
        # No old pair of clinic templates has opposite waiting and staff faces.
        old_separations = {}
        for i, branch in enumerate(proposal["branches"]):
            old = failed["offers"][graph["nodes"][branch]["group"]]
            def angle(o):
                first, second = [o["ports"][k] for k in ((a, b)[i], (c, h)[i])]
                d = abs("WSEN".index(first) - "WSEN".index(second))
                return min(d, 4-d) * 90
            old_separations[branch] = [angle(item) for item in old]
            assert 180 not in old_separations[branch]
        for change in (dict(type="window"), dict(type="wall"), dict(level="prefer"), dict(roles=["patient"])):
            bad = graph | dict(relations=[e | change if e["id"] == c else e for e in graph["relations"]])
            assert revise(bad, sizes, region) is None
        flipped = graph | dict(relations=[e | dict(a=e["b"], b=e["a"]) if e["id"] in failed["sufficient"]
                                         else e for e in graph["relations"]])
        reverse = revise(flipped, sizes, region)
        assert reverse["options"][0]["faces"] == {k:(v+2)%4 for k,v in options[0]["faces"].items()}
        assert replay.digest(graph) == failed["graph_hash"]
        print("feedback", n, proposal["service"], old_separations, "-> 180; proposals", len(options),
              "rejected window/wall/preference/wrong role, reversed orientation valid", flush=True)
        cases[n] = dict(**proposal, source=f"red/{n}.json", graph_hash=failed["graph_hash"],
                        old_incident_degrees=old_separations, new_incident_degrees=180)
    return cases


def local_recheck():
    from readback import readback

    results = {}
    receipts = bg.read(PREV / "checkpoints/04.json")["pairs"]
    for label, item in receipts.items():
        path = PREV / item["receipt"]
        assert bg.sha(path) == item["sha256"]
        pair = bg.read(path)
        assert pair["new"]["common_sha256"] == pair["old"]["common_sha256"]
        for arm in ("old", "new"):
            readback(pair[arm])
        record = pair["new"]
        legs = record["walks"]["clinics"]
        results[label] = dict(source=item["receipt"], sha256=item["sha256"], rooms=record["rooms"],
                              clinics=len(legs), bypass=sum(bool(v["no_wait"]["polyline"]) for v in legs.values()),
                              openings=len(record["assembled"]["plan"]["doors"]),
                              unassigned_m2=record["summary"]["unassigned_m2"])
    assert sum(v["bypass"] for v in results.values()) == sum(v["clinics"] for v in results.values()) == 13
    return results


if __name__ == "__main__":
    result = {}
    packages = {}
    for n in (46, 80, 193):
        result[n], packages[n] = run(n)
    assert sum(case["clinics"] for case in result.values()) == 91
    checks = local_recheck()
    feedback = feedback_check(packages[193])
    summary = dict(comparison="Previous clinical 91/91 arm vs allocated scopes, fixed office-entry policy.",
                   scope="Consultation services only. Candidate counts compare unscoped roles against service scope, "
                         "not a difference from the clinical control. Visits distinguish named endpoints.",
                   demand="Five GroupDemand folds re-applied only to selected use pairs for review order. "
                          "No target labels or geometry, no change to model, hard requirements or budget.",
                   outcome="Exact same registered Layout inputs. Four paired local receipts independently re-read, "
                           "not new geometry. No whole-floor evaluation in this script.",
                   cases=result, local_recheck=checks, feedback="feedback.json")
    files = {f"{n}-group.json": record for n, record in packages.items()}
    files.update({"feedback.json": feedback, "summary.json": summary})
    for name, record in files.items():
        path = HERE / name
        if path.exists():
            # JSON keys are strings, even for task and variant indices.
            serialized = json.loads(json.dumps(record, allow_nan=False))
            assert replay.digest(bg.read(path)) == replay.digest(serialized), name
        else:
            replay.save(path, record)
        print("verified", name, bg.sha(path), flush=True)
    print("PASS paired scope control, 91/91 graph, 13/13 historical local cuts; no full floor.", flush=True)
