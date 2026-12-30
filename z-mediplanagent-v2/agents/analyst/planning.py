"""Scoped workload arithmetic for Analyst. No publication, approval or inferred room schedule."""
from fractions import Fraction
from math import ceil
import re
from unicodedata import normalize

from core.contracts import Result
from core.data import Denied, require
from core.schema import POSITIVE, TEXT, array, checked, record
from shared.knowledge import read_many
from shared.requirements import bind
from .balance import position_bounds
from .evidence import identifier


proposal = record(department=TEXT, hours=POSITIVE | {"maximum": 24},
                  minutes=POSITIVE | {"maximum": 1440}, room_rate_evidence=identifier,
                  optional=("hours", "minutes", "room_rate_evidence"))
proposal["minProperties"] = 2
RATE = re.compile(r"单间诊室日均诊疗人次可按(\d{1,4})人次/\(d[·⋅]间\)[~至–—-]"
                  r"(\d{1,4})人次/\(d[·⋅]间\)")


def _room_reference(work, key, daily):
    require(key in work.evidence, "evidence_denied")
    require(key in work.consulted, "evidence_unread")
    row = read_many([key])[key]
    matches = RATE.findall("".join(normalize("NFKC", row["text"]).split()))
    require(len(matches) == 1 and row["scope"] in ("body", "commentary"), "invalid_proposal")
    low, high = map(int, matches[0])
    require(0 < low <= high, "invalid_proposal")
    result = dict(slot=sorted(work.evidence).index(key), page=row["page"], offset=row["offset"],
                  scope=row["scope"], visits_per_room_day=[low, high])
    if daily is not None:
        result["daily_rooms"] = [ceil(Fraction(str(daily)) / high), ceil(Fraction(str(daily)) / low)]
    return result


def _derive(values):
    numbers = {k: Fraction(str(v)) for k, v in values.items()}
    minutes = numbers.get("minutes")
    rate = numbers.get("hourly_per_position")
    result = {}
    if minutes:
        rate = 60 / minutes
        result["hourly_per_position"] = float(rate)
    elif rate:
        result["minutes"] = float(60 / rate)
    if rate and {"daily", "first_peak", "other_peak", "hours"} <= numbers.keys():
        peak = numbers["first_peak"] + numbers["other_peak"]
        result["positions"] = position_bounds(numbers["daily"], peak, numbers["hours"], rate)
    return result


def _department(work, name, contract, proposed, conflict):
    facts, sources = {}, {}
    versions = contract.get("source_versions")
    for item in contract["hard"]:
        if item["kind"] != "load" or item["name"] != name:
            continue
        i = item["source"]
        for field, value in item["targets"].items():
            facts[field] = value
            sources[field] = dict(clause=i, version=versions[i] if versions else 1)
    missing = set(contract["unprovided"][name])
    confirm = set()
    scenario = {}
    inputs = {k: proposed[k] for k in ("hours", "minutes") if k in proposed}
    for key in inputs:
        category = "service_rate" if key == "minutes" else key
        require(category in missing, "invalid_proposal")
        confirm.add(category)
    if not conflict and inputs:
        scenario = dict(assumptions=inputs, **_derive(facts | inputs))
    if not conflict and "room_rate_evidence" in proposed:
        scenario["room_reference"] = _room_reference(work, proposed["room_rate_evidence"], facts.get("daily"))
        confirm.add("room_basis")
    if scenario:
        scenario.update(source="Analyst", status="needs_confirmation")
    if conflict:
        confirm.clear()
    return dict(department=name, facts=facts, sources=sources,
                conflicting_clauses=contract.get("load_conflicts", {}).get(name, []),
                derived={} if conflict else _derive(facts),
                needs_user=sorted(missing - confirm), confirm=sorted(confirm), scenario=scenario)


def _assess(args, work):
    version = work.versions["project"]
    contract = bind(work.data["project"], version)
    proposals = {}
    names = [name for name in contract["unprovided"] if name not in ("医院", "全院", "本层", "门诊", "全院门诊")]
    for row in args["proposals"]:
        name = row["department"]
        require(name in names and name not in proposals, "invalid_proposal")
        proposals[name] = row
    local_conflicts = contract.get("load_conflicts", {})
    attributed = {index for indices in local_conflicts.values() for index in indices}
    global_conflict = bool(set(contract["unresolved"]) - attributed or contract.get("conflicts"))
    conflict = bool(local_conflicts) or global_conflict
    departments = [_department(work, name, contract, proposals.get(name, {}),
                               global_conflict or name in local_conflicts) for name in names]
    open_categories = {k for row in departments for k in row["needs_user"] + row["confirm"]}
    if not departments or len(names) != len(contract["unprovided"]):
        open_categories.add("floor_scope")
    if not departments:
        open_categories.update(("daily", "first_peak", "other_peak", "hours", "service_rate"))
    if conflict:
        open_categories.add("conflicting_evidence")
    total = sum(Fraction(str(row["facts"].get("daily", 0))) for row in departments)
    if conflict or not total or "daily" in open_categories:
        open_categories.add("department_share")
    else:
        for row in departments:
            row["derived"]["share_of_listed_daily"] = float(Fraction(str(row["facts"]["daily"])) / total)
    if not any(r["kind"] == "route" for r in contract["hard"]):
        open_categories.add("journey")
    open_categories.add("room_basis")
    return Result(dict(project_version=version, departments=departments,
                       unresolved=contract["unresolved"], open_categories=sorted(open_categories)))


def assess(args, work):
    try:
        return _assess(args, work)
    except Denied as error:
        if str(error) != "invalid_proposal":
            raise
        return Result({"owner": "Analyst"}, error="invalid_proposal")


plan_demand = checked("plan_demand", "从当前委托核对分科负荷和工位下限。proposals 可为空数组，仅对缺项提出"
                      "待确认的开诊小时或每人次分钟数。引用已读单间诊室日均人次区间时填 room_rate_evidence。"
                      "不发布房表，不改变委托。", record(proposals=array(proposal, 0) | {"maxItems": 64}),
                      assess, inputs=("project",))
