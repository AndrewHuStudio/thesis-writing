"""Analyst owns the program, service evidence and authorized journeys."""
from core.contracts import PLANNING_GAPS, Result, Role
from core.schema import ACTOR, NUMBER, POSITIVE, TEXT, VERSION, array, checked, record
from core.records import issues_for_ids, require_current
from .._commission import commission
from .coverage import rejection
from .drafts import review, save, stations
from .evidence import check, decision, knowledge_tools
from .planning import plan_demand
from .room_batches import batch_schema
from .availability import waiting_tools


pool = record(department=TEXT, first_peak=NUMBER, other_peak=NUMBER, daily=NUMBER,
              daily_share=NUMBER, minutes=POSITIVE, hourly_per_position=POSITIVE,
              hours=POSITIVE, source=TEXT, service={"type": "boolean"},
              optional=("minutes", "hourly_per_position", "daily", "daily_share", "service"))
scope = record(department=TEXT, function=TEXT, count=VERSION, source=TEXT)
area_target = record(department=TEXT, group=TEXT, min_area=POSITIVE, max_area=POSITIVE,
                     source=TEXT, optional=("group",))
basis = record(source=TEXT, daily=POSITIVE, first_peak=POSITIVE, departments=array(pool),
               scope=array(scope), decisions=array(decision, 0), area_targets=array(area_target, 0),
               optional=("daily", "first_peak", "scope", "decisions", "area_targets"))
room = record(id=TEXT, name=TEXT, department=TEXT, function=TEXT,
              min_area=POSITIVE, max_area=POSITIVE, positions={"type": "integer", "minimum": 0},
              access=array(ACTOR), min_side=POSITIVE, group=TEXT, observation_places={"type": "integer", "minimum": 0},
              optional=("min_side", "group", "observation_places"))
journey = record(id=TEXT, actor=ACTOR, stops=array(TEXT, 2),
                 scenario_source={"type": "integer", "minimum": 0}, optional=("scenario_source",))

# Core revalidates the saved document using the same schema as the tool.
program = record(project_version=VERSION, basis=basis, rooms=array(room, 0),
                 room_batches=array(batch_schema(room)), assumptions=array(TEXT, 0),
                 draft_version=VERSION, replace_ids=array(TEXT),
                 optional=("basis", "rooms", "room_batches", "assumptions", "draft_version", "replace_ids"))
program.update({
    "if": {"required": ["draft_version"]},
    "not": {"required": ["rooms", "room_batches"]},
    "then": {"anyOf": [{"required": [key]} for key in ("rooms", "room_batches", "basis", "assumptions")],
             "properties": {"rooms": {"minItems": 1}}},
    "else": {"required": ["basis", "assumptions"]},
    "dependentRequired": {"replace_ids": ["draft_version", "rooms"]},
})


def _current(args, work):
    problem = require_current(work, draft=args["draft_version"])
    if problem:
        return problem
    draft = work.data["draft"]
    problem = require_current(work, project=draft["project_version"])
    if problem:
        return problem
    return review(draft, work.data["project"])


def _stations(args, work):
    report = _current(args, work)
    if isinstance(report, Result):
        return report
    draft = work.data["draft"]
    return Result({"draft_version": args["draft_version"], "stations": stations(draft["rooms"]),
                   "rooms": draft["rooms"], "audit": report})


def _publish(args, work):
    report = _current(args, work)
    if isinstance(report, Result):
        return report
    draft = work.data["draft"]
    allowed = stations(draft["rooms"])
    issues = list(issues_for_ids(args["journeys"], "journeys"))
    for i, trip in enumerate(args["journeys"]):
        actor = trip["actor"]
        for j, key in enumerate(trip["stops"]):
            if key not in allowed.get(actor, ()):
                issues.append(dict(path=f"journeys[{i}].stops[{j}]", code="unavailable_station",
                                   actor=actor, room=key, available=allowed.get(actor, [])))
            elif j and key == trip["stops"][j - 1]:
                issues.append(dict(path=f"journeys[{i}].stops[{j}]", code="repeated_station"))
    if issues:
        return Result({"issues": issues, "owner": "Analyst"}, error="invalid_journey")
    evidence = check(work, draft, args["journeys"])
    if isinstance(evidence, Result):
        return evidence
    problem = rejection(work, report, args["journeys"])
    if problem:
        return problem
    brief = {**draft, **args}
    return Result({"draft_version": args["draft_version"], "room_count": len(brief["rooms"]),
                   "journey_count": len(brief["journeys"])}, publish={"brief": brief})


role = Role("Analyst", "analyst.md", (
    commission,
    *knowledge_tools,
    plan_demand,
    checked("report_planning_gaps", "明确向 Lead 交接尚缺的策划依据类别并结束委派。不发布草稿或任务书。",
            record(gaps=array({"enum": list(PLANNING_GAPS)}) | {"uniqueItems": True}),
            lambda args, work: Result({"gaps": args["gaps"]}), inputs=("project",),
            history=("revision", "draft")),
    checked("audit_program", "首批可只交 project_version、basis、assumptions，先存部分科室负荷与全层目标。"
            "续批带 project_version、draft_version，补 basis 或用 room_batches 按用途、数量、原文依据和单间参数生成房表与范围。"
            "也可用 rooms 逐房提交，或单独用 assumptions 完整替换假设列表。"
            "group 是科内组团。area_targets 仅用于科室或组团的使用面积核对。"
            "修订时 replace_ids 与房表逐项对应。缺项只存草稿，核齐才给站点。",
            program, save, inputs=("project",), history=("draft", "revision")),
    checked("journey_stations", "查询已核算草稿的逐房表和各主体可用站点。",
            record(draft_version=VERSION), _stations, inputs=("project", "draft"), offer_when_ready=True),
    checked("publish_brief", "冻结本版房间、供需依据和有序室内行程，站点须有访问权。",
            record(draft_version=VERSION, journeys=array(journey)), _publish,
            inputs=("project", "draft"), history=("revision",), offer_when_ready=True),
), ("project", "revision", "draft"), ("draft", "brief"), stage_rules={"wait_for_user": waiting_tools})
