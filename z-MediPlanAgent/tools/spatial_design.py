"""Specialise the existing commission tools without changing artifact identities."""

from dataclasses import replace

from core.tools import REVISION, ToolError, object_schema
from layout_engine.fronts import options
from layout_engine.packing import Conflict
from layout_engine.skeleton import check_program

from .draft import ACCESS, COORDINATE, LOCAL, PATCH, REOPEN, proposal
from .group_brief import (
    BASE,
    BRIEF,
    NAME,
    ORGANIZE,
    PAIRS,
    POS,
    PROGRAM,
    current,
    make,
    seq,
)
from .group_design import GENERATE, number
from .spatial_advice import advisory, pairs

CENTRE = object_schema(id=NAME, title=NAME, use=dict(enum=["hall", "street", "work"]), area=number(8, 300))
MAP = dict(type="object", additionalProperties=NAME)
UNIT = object_schema(group=NAME, name=NAME, to=NAME, rooms=seq(NAME, 1, 16))
INTENT = object_schema(
    units=seq(UNIT, 1, 30),
    direct=PAIRS,
    main=NAME,
    staff=NAME,
    waste=NAME,
    entries=MAP,
    staff_at=NAME,
    waste_at=NAME,
    centres=seq(CENTRE, 1, 8),
    links=PAIRS,
    court_at={"type": "string"},
    adopt=PAIRS,
    reject=PAIRS,
)


def compile_units(intent):
    grouped = {}
    result = {"allow": [], "forbid": [], "work_doors": {}} | dict(
        intent, secondary=list(intent.get("work_doors", {})), near=[], attach={}
    )
    for unit in result.pop("units"):
        grouped.setdefault(unit["group"], []).append(dict(name=unit["name"], rooms=unit["rooms"]))
        if "architecture" in intent and unit["name"] == unit["to"]:
            result.setdefault("integrated", []).append(unit["name"])
        else:
            result["attach"][unit["name"]] = unit["to"]
        if unit["to"] == "FOY":
            result.setdefault("first", unit["group"])
    if "first" not in result:
        raise ToolError("arrival", "Connect at least one service unit directly to FOY")
    result["groups"] = [dict(name=k, hubs=v) for k, v in grouped.items()]
    return result


CONTROL = object_schema(
    axes=dict(type="object", additionalProperties=dict(enum=["EW", "NS"])),
    bias=dict(type="object", additionalProperties=dict(enum=list("NSEW"))),
    depth=number(3.4, 6.5),
    pitch=number(6, 9),
    clearance=number(2.8, 6),
    court=number(4, 16),
    seed=dict(type="integer", minimum=0, maximum=99999),
)


def organize(args, read):
    b = current(read, BRIEF, args["brief_revision"])
    p = b["problem"]
    binding = {}
    from .group_brief import STUDY

    last = read([STUDY])[STUDY][1] or {}
    if last.get("paired") and "from_study" not in args["intent"]:
        raise ToolError("paired", "Use the current paired draft, not a replacement organization.")
    if "from_study" in args["intent"]:
        o, binding["reference"] = proposal(p, args["intent"], read)
    else:
        o = compile_units(args["intent"])
    if "programme" in b:
        from .architect import targets, catalogue
        from .group_brief import ORG

        prior = read([ORG])[ORG][1]
        if prior:
            targets(prior["intent"], o)
        o["programme"] = b["programme"]
        catalogue(p, o)
    try:
        hubs, _ = check_program(p, o)
        projections = {}
        for k, h in hubs.items():
            if k in o.get("integrated", []):
                continue
            sizes = options(p, h, o["direct"], 4.5)
            projections[k] = [round(x / 10, 2) for x in sizes[0][:2]]
        adopted, rejected = ({tuple(sorted(e)) for e in o[k]} for k in ("adopt", "reject"))
        unknown = (adopted | rejected) - pairs(b["prediction"])
        if unknown or adopted & rejected:
            raise Conflict(
                "review only actual distinct candidate pairs", *sorted(unknown | adopted & rejected)
            )
        edges = [
            *o["links"],
            *o["attach"].items(),
            *o["direct"],
            *o.get("work_doors", {}).items(),
            *((k, r) for k, h in hubs.items() for r in h["rooms"]),
        ]
        absent = adopted - {tuple(sorted(e)) for e in edges}
        if absent:
            raise Conflict("adoption needs actual planned access, otherwise omit", *sorted(absent))
    except Conflict as exc:
        raise ToolError("invalid_intent", str(exc)) from exc
    return make(
        {**b["sources"], BRIEF: args["brief_revision"]},
        intent=o,
        projections=projections,
        decision=args["decision"],
        **binding,
    )


def tools(store):
    from .commission_input import bind
    from .group_design import SELECT, EDIT_GROUP

    program = bind(store, PROGRAM)
    site = store.read(["project"])["project"][1]
    intent = INTENT
    if site.get("approaches"):
        a = site["approaches"]
        props = dict(INTENT["properties"])
        props.update(
            main=dict(enum=a["public"]),
            staff=dict(enum=a["work"]),
            waste=dict(enum=a["work"]),
            entries=dict(type="object", additionalProperties=dict(enum=a["public"])),
        )
        intent = object_schema(**props)
    intent = intent | {
        "properties": intent["properties"] | {"allow": PAIRS, "forbid": PAIRS, "work_doors": MAP}
    }
    if site.get("whole_design"):
        from .architect import ARCHITECTURE, planning_schema, plan

        program = replace(
            program,
            run=plan,
            parameters=planning_schema(site, program.parameters["properties"]),
            description="Publish the brief with a justified clear hall target, ceiling, short side, aspect ratio and public service room IDs directly fronting the hall. Keep frozen demands.",
        )
        intent = object_schema(**intent["properties"], architecture=ARCHITECTURE)
        if site.get("approaches") and site.get("seats"):
            intent["properties"]["entries"] = {
                "type": "object",
                "additionalProperties": False,
                "properties": {k: {"enum": site["approaches"]["public"]} for k in site["seats"]},
                "description": "Optional separate patient entrances. Keys are clinical service names, values are road anchors. Empty object if none. Never put an anchor key or a room value here.",
            }
    org = replace(
        ORGANIZE,
        run=organize,
        parameters=object_schema(**BASE, brief_revision=POS, intent={"oneOf": [intent, PATCH]}),
        description="Design a spatial network. centres include arrival FOY. links connect centre IDs. "
        "units: group=business group, name=waiting ID or NEW hub ID (with architecture, name=to=FOY for direct lobby service), rooms=served IDs, to=centre ID. staff_at,waste_at target hub or centre ID. "
        "court_at centre ID or empty string. adopt/reject only exact advisory pairs. Direct pairs must share a hub. "
        "Alternatively revise a current draft via from_study and candidate. work_doors is room ID -> second STAFF port on a corridor, "
        "allow/forbid are extra corridor pairs. permit_restore authorizes rollback to the untouched parent.",
    )
    study = replace(
        GENERATE,
        parameters=object_schema(
            **BASE,
            organization_revision=POS,
            edit_revision=REVISION,
            controls=seq({"oneOf": [CONTROL, ACCESS, LOCAL, REOPEN, COORDINATE]}, 1, 3),
        ),
        description="Jointly solve up to three design alternatives. axes maps selected centre IDs to EW or NS. "
        "bias maps hub or centre IDs to preferred site edge N/S/E/W. Both can be empty. "
        "depth, pitch, clearance, court in metres. edit_revision=0. For approved draft: mode=access rebuilds doors only; "
        "mode=local reopens focused rooms with radius (m), neighbor rings, shared faces (align), optional swap pairs.",
    )
    return program, org, EDIT_GROUP, study, SELECT


def context(view, p, b, role):
    view["spatial"] = dict(
        approaches=p.get("approaches"),
        fixed_seats=p.get("seats"),
        training="第三章表3-1的形制特征可以组合。训练88图，459间门诊诊室中439间直连廊或厅。"
        "有主入口的46例首达厅18、前室13。仅作经验，尺度不转用。",
    )
    if role == "topology" and b:
        view["access_policy"] = (
            "最多8个业务组，一个组可含多个单元。"
            "入口 main/entries 填公众接驳点，staff/waste 填工作接驳点。"
            "每个预设候诊厅本身用作 unit.name，不要放入 rooms。direct 仅限必要的内部直通门，"
            "不要填已分配的候诊与诊室关系。无必要直通门、无明确采纳或否决的模型边时分别使用空数组。"
            "优先精简接入关系，每个公共节点需占地，形成闭环要留意无用途内洞。"
        )
        view["advisory_logits"] = advisory(b)
        view["room_services"] = {k: r["service"] for k, r in b["problem"]["rooms"].items()}
    if role == "layout" and "intent" in view and "estimated_width_depth" in view:
        budget = {}
        for hub, centre in view["intent"]["attach"].items():
            budget.setdefault(centre, []).append([hub, min(view["estimated_width_depth"][hub])])
        view["approx_short_sides_by_centre"] = budget
        for row in view.get("candidates", []):
            if row["valid"]:
                row["check_first"] = "以实际入口为准，未分配的接驳点不会自动接入"
    return view
