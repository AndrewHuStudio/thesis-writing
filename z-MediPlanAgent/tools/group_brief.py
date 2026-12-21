"""Compile project obligations and Analyst additions without any layout priors."""

import json
from core.tools import Tool, ToolError, REVISION, SHORT_TEXT, object_schema
from layout_engine import Conflict, pack
from layout_engine.site import domain, validate, site_frame
from layout_engine.review import fingerprint
from layout_engine.study import replace_group
from .medigraph import FROZEN_RUN, TAXONOMY_PATH, score_instances

PROJECT, BRIEF, ORG, EDIT, STUDY, FLOOR, REPORT = (
    "project",
    "design_brief",
    "ground_organization",
    "group_edit",
    "ground_study",
    "floor_layout",
    "floor_review_report",
)
ALL = (PROJECT, BRIEF, ORG, EDIT, STUDY, FLOOR, REPORT)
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


def forecast(rooms):
    taxonomy = json.loads(TAXONOMY_PATH.read_text("utf-8-sig"))
    kindset = taxonomy[taxonomy["semantic_fields"]["type"]["vocabulary"]]
    nodes = []
    for k, r in rooms.items():
        kind = r["kind"]
        if kind not in kindset:
            raise ToolError("unknown_space_type", kind)
        zone = r.get("zone", "unknown")
        scope = r.get("scope", "unknown")
        semantic = dict(
            type=kind,
            known="confirmed" if kind != "unknown" else "unknown",
            scope=scope,
            functional_zone=zone,
            level="open_space" if kind == "hall" else "room",
        )
        nodes.append(dict(id=k, semantics=semantic))
    payload = dict(taxonomy_version=taxonomy["version"], instances=nodes)
    raw = score_instances(payload, model="GCN", frozen_run=FROZEN_RUN)
    return raw | dict(input_sha256=fingerprint(payload))


def program(args, read):
    p = current(read, PROJECT, args["project_revision"])
    if not p.get("rooms") or not p.get("trips"):
        raise ToolError("missing_obligations", "Need explicit room uses, dimensions and journey demands.")
    try:
        domain(p)
    except Conflict as exc:
        raise ToolError("site", str(exc)) from exc
    rooms = p["rooms"]
    for k, area in args["areas"].items():
        if k not in rooms or not rooms[k]["area"] <= area <= rooms[k]["cap"]:
            raise ToolError("area_range", f"{k} target cannot drop below commission or exceed cap")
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
    prediction = forecast(rooms) if args["predict"] else None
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
    intent = args["intent"]
    try:
        problem = b["problem"]
        validate(problem, intent)
        sizes, _ = site_frame(problem, intent)
        frontage = sizes[0] - 3.6 - 4.2 - 0.32
        issues = []
        projections = {}
        for g in intent["groups"]:
            try:
                item = pack(problem["rooms"], g, intent["direct"], frontage, compact=9)
                projections[g["name"]] = [item["width"], item["height"]]
            except Conflict:
                issues.append(g["name"] + " 无法分配两侧开间。合并过短 hub，避免只含一串直通房的独立 hub")
        if issues:
            raise Conflict("每段尽量让房间分布于通道两侧，减少不必要的直通门", *issues)
        if len(projections) > 1:
            largest = max(projections, key=lambda k: projections[k][0])
            peak = projections[largest][0]
            if peak + min(v[0] for v in projections.values()) > frontage:
                raise Conflict(
                    "面宽超限。将较大组拆开，小房间并入相邻服务段，候诊可作 hub.name；建议单组面宽约",
                    round(frontage / 2, 1),
                    projections,
                )

    except Conflict as exc:
        raise ToolError("invalid_intent", str(exc)) from exc
    return make(
        {**b["sources"], BRIEF: args["brief_revision"]},
        intent=intent,
        projections=projections,
        decision=args["decision"],
    )


def base_review(read, floor, report):
    f = current(read, FLOOR, floor)
    r = current(read, REPORT, report)
    if r["sources"][FLOOR] != floor or f["delivery"]["geometry_sha256"] != r["check"]["plan_id"]:
        raise ToolError("mismatched_review", "Need independent review of the current floor")
    return f, r


def edit(args, read):
    f, r = base_review(read, args["floor_revision"], args["report_revision"])
    group = args["replacement"]["name"]
    if group != f["intent"]["first"] or r["target"] != group:
        raise ToolError("protected_group", "Only the reviewed arrival group may change")
    try:
        org = replace_group(f["intent"], args["replacement"], args["direct"])
        validate(current(read, BRIEF)["problem"], org)
    except Conflict as exc:
        raise ToolError("invalid_edit", str(exc)) from exc
    return make(
        f["sources"],
        intent=org,
        decision=args["decision"],
        group=group,
        base=args["floor_revision"],
        report=args["report_revision"],
        before=r["check"]["plan_id"],
    )


HUB = object_schema(name=NAME, rooms=seq(NAME, 1, 16))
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
    main=NAME,
    staff=NAME,
    waste=NAME,
    entries=dict(type="object", additionalProperties=NAME),
)
PROGRAM = Tool(
    "program_ground_floor",
    "Set seats by clinical service, area increases by room ID (empty allowed), "
    "sharing principles, and whether to request advisory frozen GCN logits.",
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
    "Replace one reviewed arrival group with the same members, specifying all new "
    "internal direct pairs. Other groups and anchor roles stay locked.",
    object_schema(**BASE, floor_revision=POS, report_revision=POS, replacement=GROUP, direct=PAIRS),
    edit,
    publishes=EDIT,
)
