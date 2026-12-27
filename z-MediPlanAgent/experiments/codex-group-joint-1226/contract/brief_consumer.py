"""Offline, source-locked design-brief consumer. No plan labels, no model scoring."""
from collections import Counter
from datetime import datetime
from itertools import product
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[2]
GRAPH = PLAN.parent / "m-MediGraph" / "experiments" / "codex-gcn-design-relations-1226"
sys.path[:0] = [str(PLAN), str(GRAPH)]
import brief_graph as bg
from group_scope import allocate
from tools.clinical_program import requirements
from tools.traffic_intent import matches_requirement, requirement_type


def verify(graph, expected):
    rooms = bg.validate(graph)
    # Two frozen inputs only. Compare typed fields, not just resolvable reference IDs.
    if json.dumps(graph, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("not the source reconstruction; review scope, quantities and provenance")
    return rooms


def count_options(scope):
    """Two interchangeable waiting points; no distance or capacity evidence."""
    sets = sorted(sorted(group) for group in scope["exchangeable"])
    assert sum(map(len, sets)) == len(scope["clinics"]) and scope["waiting_count"] == 2
    counts = tuple(map(len, sets))
    options = []
    for x in product(*(range(n + 1) for n in counts)):
        y = tuple(n - i for n, i in zip(counts, x))
        if any(x) and x <= y:
            options.append([x, y])
    return options


def teaching_decisions(graph, rooms, scope):
    by_action = {r["action"]: r for r in graph["relations"]}
    key = by_action["staff_door_on_common_wall"]
    project = {"rooms": {k: {"service": v["group_id"]} for k, v in rooms.items()}}
    checked = 0
    for a, b in product(key["from_ids"], key["to_ids"]):
        # Each is a separate type/permission probe, never a list of four mandatory edges.
        possibility = dict(a=a, b=b, mode="work", users=[key["controlled_for"]],
                           level="must", source="brief", reason=" / ".join(key["source"]))
        req, = requirements(project, [possibility])
        typ = requirement_type(req)
        assert typ == "door"
        edge = dict(a=a, b=b, type=typ, roles=["staff"])
        assert matches_requirement(edge, req, typ)
        assert not any(matches_requirement(edge | {"type": t}, req, typ)
                       for t in ("wall", "window", "open"))
        assert not matches_requirement(edge | {"roles": ["staff", "patient"]}, req, typ)
        checked += 1
    assert checked == 4 and key["separate_patient_entry"]
    waiting = by_action["waiting_scope"]
    public = by_action["independent_entry"]
    assert waiting["cover_all_targets"] and set(public["from_ids"]) == set(scope["clinics"])
    assert public["to_external"] == "public_circulation"
    assert public["demand"] == {"count": len(scope["clinics"]), "unit": "clinic_entries"}
    options = count_options(scope)
    assert len(options) == bg.scope_probe(graph)["type_partitions"]
    route, excluded = by_action["stretcher_route"], by_action["route_exclusion"]
    assert all(route[k] == excluded[k] for k in ("from_ids", "to_ids"))
    return dict(
        waiting=waiting["id"], required_coverage=len(scope["clinics"]),
        assumption="One primary waiting point per clinic; both used. No capacity or proximity test.",
        columns=sorted(sorted(group) for group in scope["exchangeable"]),
        two_waiting_count_options=options, selected_partition=None,
        public_entries=public["demand"]["count"], public_target=public["to_external"],
        staff_door=dict(record=key["id"], from_set=key["from_ids"], to_set=key["to_ids"],
                        valid_options=checked, minimum=key["demand"]["count"], selected=[],
                        controlled_for="staff", separate_patient_entry=True,
                        check="requirements + requirement_type + matches_requirement, per alternative"),
        nonwalkable=[r["id"] for r in graph["relations"] if r.get("pedestrian") is False],
        stretcher=dict(records=[route["id"], excluded["id"]], avoid=excluded["avoid_ids"],
                       check="route exclusion, no direct-door rule"),
        pediatric=[r["id"] for r in graph["relations"] if r["action"].startswith("pediatric_")],
        remaining="Topology selects the staff pair, separate patient entry and waiting partition. "
                  "No approved staff team split. Physical routes, interfaces and capacity unknown.")


def decide(n, source_builder):
    path = GRAPH / "briefs" / f"Topology-brief-{n}.json"
    graph = bg.read(path)
    rooms = verify(graph, source_builder())
    audit = bg.audit(graph)
    # scope_probe iterates an unordered set. Stabilize presentation only.
    if "types" in audit["waiting_probe"]:
        kinds = audit["waiting_probe"]["types"]
        audit["waiting_probe"]["types"] = dict(sorted(kinds.items()))
    scopes = allocate(rooms, graph["relations"])
    assert sum(len(s["clinics"]) for s in scopes) == audit["waiting_probe"]["scoped_clinics"]
    by_id = {r["id"]: r for r in graph["relations"]}
    # Retain every original clause by reference, including prohibitions and external stops.
    # Only scope decisions feed clinical_routes; the rest stay pending for their own checks.
    record = dict(
        input=bg.stamp(path), source={k: graph["source"][k] for k in ("kind", "file", "sha256")},
        paired_as_built=False, inventory=Counter(r["group_id"] for r in rooms.values()),
        departments=graph["departments"], role_counts=Counter(r["role"] or "unknown" for r in rooms.values()),
        unknown_users=audit["unknown_user"], role_basis="brief_graph proposals only",
        exchanges=audit["unresolved_sets"], scopes=scopes,
        requirements={k: {f: row[f] for f in ("action", "priority", "status", "endpoint_status", "source", "demand")}
                      for k, row in by_id.items()},
        status="Research group allocation only. No approval of geometric compliance or observed access.")
    special = {}
    if n == 116:
        evidence = teaching_decisions(graph, rooms, scopes[0])
        record["decisions"] = evidence
        special = dict(waiting_options=len(evidence["two_waiting_count_options"]),
                       public_entries=evidence["public_entries"], staff_door=evidence["staff_door"],
                       nonwalkable=evidence["nonwalkable"], clinical_routes_bound=0,
                       unresolved="2 waiting points and 2 staff rooms. No approved pairs. "
                                  "No separate staff/waste site anchors in the teaching schedule.")
    else:
        from campus_probe import organize
        record["decisions"], special = organize(graph, rooms, scopes)
    summary = dict(
        source=record["source"], source_verified=True, rooms=len(rooms), departments=len(graph["departments"]),
        groups=len(scopes), priorities=audit["priority"], status=audit["provenance"],
        unknown_role=audit["unknown_role"], unknown_users=audit["unknown_user"],
        exchangeable={k: val["exchangeable_rooms"] for k, val in audit["partitions"].items()},
        scope=audit["waiting_probe"], decisions=special)
    return record, summary


def main():
    print("offline contract", datetime.now().astimezone().isoformat(), sys.version, flush=True)
    results = {}
    for n, build in ((116, bg.teaching_graph), (290, bg.campus_graph)):
        data, stats = decide(n, build)
        results[str(n)] = stats
        results[f"decision-{n}.json"] = data
        print(json.dumps(stats, ensure_ascii=False), flush=True)
    files = {k: results.pop(k) for k in list(results) if k.endswith(".json")}
    files["summary.json"] = results
    for filename, payload in files.items():
        dest = HERE / filename
        content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if dest.exists():
            if dest.read_text(encoding="utf-8") != content:
                raise ValueError(f"different replay: {dest.name}")
        else:
            with dest.open("x", encoding="utf-8", newline="\n") as f:
                f.write(content)
        print(filename, bg.sha(dest))


if __name__ == "__main__":
    main()
