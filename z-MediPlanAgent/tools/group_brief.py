"""Compile project obligations and Analyst additions without any layout priors."""

import json
from core.tools import Tool, ToolError, REVISION, SHORT_TEXT, object_schema
from layout_engine import Conflict, pack
from layout_engine.site import domain, validate
from layout_engine.validation import fingerprint, geometry_id
from layout_engine.study import replace_group
from .medigraph import FROZEN_RUN, TAXONOMY_PATH, score_instances

PROJECT, BRIEF, ORG, EDIT, STUDY, FLOOR = (
    "project",
    "design_brief",
    "ground_organization",
    "group_edit",
    "ground_study",
    "floor_layout",
)
ALL = (PROJECT, BRIEF, ORG, EDIT, STUDY, FLOOR)
POS = dict(type="integer", minimum=1)
NAME = dict(type="string", minLength=1, maxLength=40, pattern=r"^[^$\s]+$")
BASE = dict(expected_revision=REVISION, decision=SHORT_TEXT)


def seq(item, minimum=0, maximum=100):
    return dict(type="array", items=item, minItems=minimum, maxItems=maximum)


def current(read, key, revision=None):
    rev, data = read([key])[key]
    if not rev or revision is not None and rev != revision:
        raise ToolError("revision_mismatch", f"Need current {key} r{rev}, requested {revision}")
    if key != PROJECT:
        if data.get("engine") != "independent":
            raise ToolError("wrong_schema", "Use a separate project for archived designs")
        for src, (n, _) in read(list(data["sources"])).items():
            if data["sources"][src] != n:
                raise ToolError("stale_source", f"Outdated {key} depends on {src}")
    return data


def make(sources, **fields):
    return dict(engine="independent", sources=sources, **fields)


def forecast(rooms, *, model=None, public=False):
    taxonomy = json.loads(TAXONOMY_PATH.read_text("utf-8-sig"))
    kindset = taxonomy[taxonomy["semantic_fields"]["type"]["vocabulary"]]
    from .access_policy import semantics, physical_access
    excluded = sorted(k for k,r in rooms.items() if not physical_access(r))
    rooms = {k:r for k,r in rooms.items() if physical_access(r)}
    from .medigraph import configured_package
    public = public and configured_package() == "legacy-74/1"
    if public:
        if {"FOY", "SPINE"} & rooms.keys():
            raise ToolError("proxy_id", "Reserved public inference proxy ID collides with a room")
        rooms |= dict(FOY=dict(kind="hall", zone="Z01", scope="shared_public_service"),
                      SPINE=dict(kind="corridor", zone="Z14", scope="outpatient"))
    nodes = []
    for k, r in sorted(rooms.items()):
        kind = r["kind"]
        if kind not in kindset:
            raise ToolError("unknown_space_type", kind)
        zone = r.get("zone", "unknown")
        scope = r.get("scope", "unknown")
        semantic = semantics(kind, zone=zone, scope=scope)
        if r.get("level"):
            semantic["level"] = r["level"]
        node = dict(id=k, semantics=semantic)
        if configured_package() in ("hierarchical-165-47/1", "query-path-153-47-12/1"):
            node["name"] = r.get("name", kind)
        nodes.append(node)
    payload = dict(taxonomy_version=taxonomy["version"], instances=nodes)
    raw = score_instances(payload, model=model)
    return raw | dict(instances=nodes, proxy_ids=["FOY", "SPINE"] if public else [],
                      excluded_nonphysical_ids=excluded)


def program(args, read):
    p = current(read, PROJECT, args["project_revision"])
    from .commission_input import complete

    complete(p, args)
    try:
        domain(p)
    except Conflict as exc:
        raise ToolError("site", str(exc)) from exc
    if p.get("seats") and (p["seats"] != args["waiting"] or args["areas"]):
        raise ToolError("fixed_program", "Use the frozen seats and empty areas")
    rooms = p["rooms"]
    for k, area in args["areas"].items():
        if k not in rooms or not rooms[k]["area"] <= area <= rooms[k]["cap"]:
            raise ToolError(
                "area_range",
                f"{k} area needs {rooms.get(k, {}).get('area')} to {rooms.get(k, {}).get('cap')}. Omit the area key to keep its target.",
            )
        rooms[k]["area"] = area
    for service, seats in args["waiting"].items():
        items = [r for r in rooms.values() if r["service"] == service and r["kind"] == "hall"]
        if not items:
            raise ToolError("unknown_waiting", service)
        # A planning assumption, not an occupancy or code check.
        room = items[0]
        room["area"] = max(room["area"], seats * 1.7)
        if room["area"] > room["cap"]:
            raise ToolError("capacity_bound", service)
    if set(args["waiting"]) != {v["service"] for v in rooms.values() if v["kind"] == "hall"}:
        raise ToolError("waiting", "State the planned seats for each waiting service")
    prediction = forecast(rooms, model=None if args["predict"] else "none", public=bool(p.get("spatial")))
    return make(
        {PROJECT: args["project_revision"]},
        problem=p,
        decision=args["decision"],
        waiting=args["waiting"],
        sharing=args["sharing"],
        prediction=prediction,
    )


def organize(args, read):
    b = current(read, BRIEF, args["brief_revision"])
    intent = {"secondary": [], **args["intent"]}
    try:
        problem = b["problem"]
        validate(problem, intent)
        from layout_engine.assembly import modules

        parts = modules(problem, intent, 4.8, 2).values()
        projections = {p["group"]: [p["width"], p["height"]] for p in parts}
    except Conflict as exc:
        raise ToolError("invalid_intent", str(exc)) from exc
    return make(
        {**b["sources"], BRIEF: args["brief_revision"]},
        intent=intent,
        projections=projections,
        decision=args["decision"],
    )


def edit(args, read):
    f = current(read, FLOOR, args["floor_revision"])
    group = args["replacement"]["name"]
    try:
        org = replace_group(f["intent"], args["replacement"], args["direct"])
        problem = current(read, BRIEF)["problem"]
        validate(problem, org)
        locked = next(p for p in f["plan"]["parts"] if p["group"] == group)
        target = (locked["width"], locked["height"])
        pack(problem["rooms"], args["replacement"], args["direct"], target[0], target=target)
    except Conflict as exc:
        raise ToolError("invalid_edit", str(exc)) from exc
    return make(
        f["sources"],
        intent=org,
        decision=args["decision"],
        group=group,
        base=args["floor_revision"],
        before=geometry_id(f["plan"]),
    )


HUB = object_schema(
    name=NAME
    | dict(
        description="Unique new hub name or exact waiting hall ID only. Never a counter or other room ID."
    ),
    rooms=seq(NAME, 1, 16) | dict(description="1–16 distinct rooms excluding the hub itself."),
)
GROUP = object_schema(name=NAME, hubs=seq(HUB, 1, 6))
PAIRS = seq(seq(NAME, 2, 2))
INTENT = object_schema(
    groups=seq(GROUP, 1, 8),
    direct=PAIRS
    | dict(
        description="Only indispensable internal doors. Disjoint short chains of room ID pairs within same hub. No clinic-to-clinic shortcut."
    ),
    near=PAIRS | dict(description="Pairs of group.name only."),
    first=NAME | dict(description="Use an exact group.name for the public arrival group."),
    main=NAME | dict(description="public entrance anchor ID"),
    staff=NAME | dict(description="staff entrance anchor ID"),
    waste=NAME | dict(description="waste entrance anchor ID"),
    entries=dict(type="object", additionalProperties=NAME),
)
INTENT["properties"]["secondary"] = seq(NAME) | dict(
    description="Room IDs requiring another staff door facing adjacent circulation. Empty for single access."
)
PROGRAM = Tool(
    "program_ground_floor",
    "Set seats by clinical service, area increases by room ID (empty allowed), "
    "sharing principles, and whether to request advisory selected-model logits.",
    object_schema(
        **BASE,
        project_revision=POS,
        areas=dict(type="object", additionalProperties={"type": "number"}),
        waiting=dict(type="object", additionalProperties=POS),
        sharing=SHORT_TEXT,
        predict={"type": "boolean"},
    ),
    program,
    publishes=BRIEF,
)
ORGANIZE = Tool(
    "organize_ground_floor",
    "Commit access hubs, room membership and order, room direct pairs, near group pairs, "
    "first arrival group, main/staff/waste approach IDs and any split clinical arrivals (service:anchor).",
    object_schema(**BASE, brief_revision=POS, intent=INTENT),
    organize,
    publishes=ORG,
)
EDIT_GROUP = Tool(
    "redesign_arrival",
    "Redesign one selected group with the same members, specifying all new "
    "internal direct pairs. Other groups and anchor roles stay locked.",
    object_schema(**BASE, floor_revision=POS, replacement=GROUP, direct=PAIRS),
    edit,
    publishes=EDIT,
)
