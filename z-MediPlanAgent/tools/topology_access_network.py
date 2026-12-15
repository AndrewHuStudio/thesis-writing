"""Bound the wire size of explicit single-entry access designs. Reuse v4 publication."""

from collections import defaultdict
from itertools import product

from core.tools import REVISION, SHORT_TEXT, Tool, ToolError, object_schema
from tools.design_brief import IDENTIFIER, by_id, entries
from tools.publish_topology import build_topology
from tools.space_instances import expand_instances
from tools.spatial_topology import COLLECTIONS, TOPOLOGY_KEY, source_brief

PAIR = entries(IDENTIFIER, 2) | {"maxItems": 2, "uniqueItems": True}
ROUTE = entries(IDENTIFIER, 2) | {"uniqueItems": True}
NODE = object_schema(id=IDENTIFIER, type=SHORT_TEXT)
EXTRA = object_schema(id=IDENTIFIER, name=SHORT_TEXT, type={"enum": ["entrance", "corridor", "hall"]})


def network(args, read):
    brief = source_brief(read, args["brief_revision"])
    previous = read([TOPOLOGY_KEY])[TOPOLOGY_KEY][1] or {}
    if previous and (
        previous.get("constraints")
        or previous.get("entrance_assignments")
        or previous.get("open_questions")
        or len(previous["basis"]) != 1
        or previous["basis"][0]["id"] != "network_decision"
        or any(row["kind"] != "access" for row in previous["relations"])
    ):
        raise ToolError(
            "unsupported_network_revision", "Use the full patch tool to preserve existing design decisions"
        )
    rooms = by_id(brief["rooms"])
    labels = by_id(args["rooms"])
    if rooms.keys() != labels.keys() or any(r["count"]["value"] is None for r in rooms.values()):
        raise ToolError(
            "incomplete_network", "Specify a type for each exact brief room ID with confirmed quantity"
        )
    rationale = ["network_decision"]
    groups = [
        r | {"basis_ids": rationale}
        for r in brief["groups"]
        if any(room["group_id"] == r["id"] for room in rooms.values())
    ]
    if args["extras"]:
        groups.append({"id": "network_support", "name": "补充交通空间", "basis_ids": rationale})
    nodes = []
    for spec in [*args["rooms"], *args["extras"]]:
        kind, key = spec["type"], spec["id"]
        room = rooms.get(key)
        level = "open_space" if kind in ("hall", "corridor", "entrance") else "room"
        nodes.append(
            dict(
                id=key,
                room_id=key if room else None,
                group_id=room["group_id"] if room else "network_support",
                name=room["name"] if room else spec["name"],
                quantity=room["count"]["value"] if room else 1,
                semantics=dict(
                    type=kind, level=level, known="unknown", scope="outpatient", functional_zone="unknown"
                ),
                basis_ids=rationale,
            )
        )
    by_id(nodes)
    if sum(row["quantity"] for row in nodes if row["semantics"]["type"] == "entrance") != 1:
        raise ToolError("unsupported_network", "Use the full patch with assignments for multiple entrances")
    if sum(row["quantity"] for row in nodes) > 60:
        raise ToolError("unsupported_network", "Use full publication for larger programmes")
    ids = defaultdict(list)
    for item in expand_instances(nodes, previous)["instances"]:
        ids[item["node_id"]].append(item["id"])

    def expand(keys):
        if any(k not in ids for k in keys) or sum(len(ids[k]) > 1 for k in keys) > 1:
            raise ToolError(
                "ambiguous_network",
                "Use active IDs and at most one repeated room per edge or route",
                affected_entities=keys,
            )
        return product(*(ids[k] for k in keys))

    fields = dict(
        summary=args["decision"],
        nodes=nodes,
        groups=groups,
        relations=[],
        circulation=[],
        basis=[dict(id=rationale[0], kind="design_judgment", reference=None, statement=args["decision"])],
    )
    plan = dict(relations=[], circulation=[], via=[], blocking_questions=[])
    for i, pair in enumerate(args["access"], 1):
        fields["relations"].append(
            dict(
                id=f"link{i}", from_id=pair[0], to_id=pair[1], kind="access", via_ids=[], basis_ids=rationale
            )
        )
        plan["relations"].extend(dict(from_id=a, to_id=b, kind="access") for a, b in expand(pair))
    for i, route in enumerate(args["patient_routes"], 1):
        fields["circulation"].append(
            dict(
                id=f"patient{i}",
                kind="patient",
                route=route,
                description=args["decision"],
                basis_ids=rationale,
            )
        )
        plan["circulation"].extend(dict(flow_id=f"patient{i}", route=list(path)) for path in expand(route))
    for key in COLLECTIONS:
        if key in fields and previous:
            fields["remove_" + key + "_ids"] = sorted(by_id(previous[key]).keys() - by_id(fields[key]).keys())
    fields["instance_plan"] = plan
    return build_topology(args | {"patch": fields}, read)


PUBLISH_NETWORK = Tool(
    "publish_access_network",
    "Compact v4 publication for single-entry access-only networks with patient routes. Supply complete design "
    "using exact brief room IDs as node IDs (inherits name, quantity and group). Choose taxonomy types, named "
    "single extra spaces and explicit access pairs and routes of node IDs. Every listed pair/path expands over "
    "ALL instances of its one repeated node. Applies to initial or same compact network revisions only. "
    "Use full tool for via/separation, hard constraints, special transit assignments or splitting nodes.",
    object_schema(
        expected_revision=REVISION,
        brief_revision=REVISION | {"minimum": 1},
        decision=SHORT_TEXT,
        rooms=entries(NODE, 1),
        extras=entries(EXTRA),
        access=entries(PAIR, 1),
        patient_routes=entries(ROUTE, 1),
    ),
    network,
    publishes=TOPOLOGY_KEY,
)
