"""Analyst owns the program, service evidence and authorized journeys."""
from core.contracts import Result, Role
from tools.inputs import ACTOR, NUMBER, POSITIVE, TEXT, VERSION, array, checked, record
from tools.records import issues_for_ids, require_current
from .._commission import commission
from .coverage import rejection
from .drafts import review, save, stations


pool = record(department=TEXT, first_peak=NUMBER, other_peak=NUMBER, daily=NUMBER,
              daily_share=NUMBER, minutes=POSITIVE, hourly_per_position=POSITIVE,
              hours=POSITIVE, source=TEXT,
              optional=("minutes", "hourly_per_position", "daily", "daily_share"))
scope = record(department=TEXT, function=TEXT, count=VERSION, source=TEXT)
basis = record(source=TEXT, daily=POSITIVE, first_peak=POSITIVE, departments=array(pool),
               scope=array(scope), optional=("daily", "first_peak", "scope"))
room = record(id=TEXT, name=TEXT, department=TEXT, function=TEXT,
              min_area=POSITIVE, max_area=POSITIVE, positions={"type": "integer", "minimum": 0},
              access=array(ACTOR))
journey = record(id=TEXT, actor=ACTOR, stops=array(TEXT, 2))

# Core revalidates the saved document using the same schema as the tool.
program = record(project_version=VERSION, basis=basis, rooms=array(room, 0),
                 assumptions=array(TEXT, 0), draft_version=VERSION, replace_ids=array(TEXT),
                 optional=("basis", "rooms", "assumptions", "draft_version", "replace_ids"))
program.update({
    "if": {"required": ["draft_version"]},
    "then": {"anyOf": [{"required": ["rooms"]}, {"required": ["basis"]}],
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
    problem = rejection(work, report, args["journeys"])
    if problem:
        return problem
    brief = {**draft, **args}
    return Result({"draft_version": args["draft_version"], "room_count": len(brief["rooms"]),
                   "journey_count": len(brief["journeys"])}, publish={"brief": brief})


role = Role("Analyst", "analyst.md", (
    commission,
    checked("audit_program", "先交依据、假设及分组范围，可附整套房表。按当前 draft_version 分批增补 rooms，"
            "修订时 replace_ids 与房表逐项对应。缺项只存草稿，核齐才给站点。",
            program, save, inputs=("project",), history=("draft", "revision")),
    checked("journey_stations", "查询已核算草稿的逐房表和各主体可用站点。",
            record(draft_version=VERSION), _stations, inputs=("project", "draft")),
    checked("publish_brief", "冻结本版房间、供需依据和有序室内行程，站点须有访问权。",
            record(draft_version=VERSION, journeys=array(journey)), _publish,
            inputs=("project", "draft"), history=("revision",)),
), ("project", "revision", "draft"), ("draft", "brief"))
