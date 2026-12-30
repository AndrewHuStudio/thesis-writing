"""Scoped workload arithmetic for Analyst. No publication, approval or inferred room schedule."""
from fractions import Fraction
from math import ceil
import re
from unicodedata import normalize

from core.contracts import Result
from core.data import require
from core.schema import POSITIVE, TEXT, array, checked, record
from shared.knowledge import read_many
from shared.requirements import bind
from shared.spatial_program import planning_context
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
    if len(matches) != 1 or row["scope"] not in ("body", "commentary"):
        return None
    low, high = map(int, matches[0])
    if not 0 < low <= high:
        return None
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


PLANNING_INPUTS = {"daily", "first_peak", "other_peak", "hours", "service_rate"}


def _daily_scope(contract):
    """Count floor visits and named subsets, never an external or repeat service."""
    floor, estimates, duplicate = set(), {}, set()
    for row in contract.get("spatial", {}).get("demand", ()):
        if row["metric"] != "daily":
            continue
        if row["scope"] == "single_storey":
            floor.add(row["value"])
        elif row["scope"] == "department":
            name = row["name"]
            if name in estimates:
                duplicate.add(name)
            estimates[name] = row
    for name in duplicate:
        del estimates[name]
    total = next(iter(floor)) if len(floor) == 1 else None
    balanced = total and not duplicate and sum(row["value"] for row in estimates.values()) == total
    return total, estimates, balanced


def _department(work, name, contract, proposed, conflict, estimate):
    facts, sources = {}, {}
    versions = contract.get("source_versions")
    for item in contract["hard"]:
        if item["kind"] != "load" or item["name"] != name:
            continue
        i = item["source"]
        for field, value in item["targets"].items():
            facts[field] = value
            sources[field] = dict(clause=i, version=versions[i] if versions else 1)
    missing = set(contract["unprovided"].get(name, PLANNING_INPUTS))
    confirm = set()
    scenario = {}
    inputs = {k: proposed[k] for k in ("hours", "minutes") if k in proposed}
    for key in inputs:
        category = "service_rate" if key == "minutes" else key
        confirm.add(category)
    if not conflict and estimate and "daily" not in facts:
        inputs["daily"] = estimate["value"]
        scenario["estimate_source"] = estimate["source"]
        missing.discard("daily")
    if not conflict and inputs:
        scenario.update(assumptions=inputs, **_derive(facts | inputs))
    if not conflict and "room_rate_evidence" in proposed:
        daily = facts.get("daily", inputs.get("daily"))
        reference = _room_reference(work, proposed["room_rate_evidence"], daily)
        if reference is None:
            return None
        scenario["room_reference"] = reference
        confirm.add("room_basis")
    if scenario:
        scenario.update(source="Analyst", status="needs_confirmation")
    if conflict:
        confirm.clear()
    return dict(department=name, facts=facts, sources=sources,
                conflicting_clauses=contract.get("load_conflicts", {}).get(name, []),
                derived={} if conflict else _derive(facts),
                needs_user=sorted(missing - confirm), confirm=sorted(confirm), scenario=scenario)


def _proposal_issues(proposals, eligible, contract):
    """Paths refer to the submitted rows, never the order of the parsed departments."""
    seen = set()
    for i, row in enumerate(proposals):
        name = row["department"]
        prefix = f"proposals[{i}]."
        if name not in eligible:
            yield dict(path=prefix + "department", code="unknown_department")
            continue
        if name in seen:
            yield dict(path=prefix + "department", code="duplicate")
            continue
        seen.add(name)
        missing = contract["unprovided"].get(name, PLANNING_INPUTS)
        for key, category in (("hours", "hours"), ("minutes", "service_rate")):
            if key in row and category not in missing:
                yield dict(path=prefix + key, code="already_specified")


def assess(args, work):
    version = work.versions["project"]
    contract = bind(work.data["project"], version)
    floor, estimates, balanced = _daily_scope(contract)
    names = [name for name in contract["unprovided"] if name not in ("医院", "全院", "本层", "门诊", "全院门诊")]
    issues = list(_proposal_issues(args["proposals"], set(names) | estimates.keys(), contract))
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="invalid_proposal")
    proposals = {row["department"]: row for row in args["proposals"]}
    names.extend(name for name in proposals if name not in names)
    local_conflicts = contract.get("load_conflicts", {})
    attributed = {index for indices in local_conflicts.values() for index in indices}
    global_conflict = bool(set(contract["unresolved"]) - attributed or contract.get("conflicts"))
    conflict = bool(local_conflicts) or global_conflict
    departments = []
    for name in names:
        department = _department(work, name, contract, proposals.get(name, {}),
                                 global_conflict or name in local_conflicts, estimates.get(name))
        if department is None:
            i = list(proposals).index(name)
            issues.append(dict(path=f"proposals[{i}].room_rate_evidence", code="missing_evidence"))
        else:
            departments.append(department)
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="invalid_proposal")
    open_categories = {k for row in departments for k in row["needs_user"] + row["confirm"]}
    if not floor and (not departments or set(contract["unprovided"]) - set(names)):
        open_categories.add("floor_scope")
    if not departments:
        open_categories.update(PLANNING_INPUTS)
        if floor:
            open_categories.discard("daily")
    if conflict:
        open_categories.add("conflicting_evidence")
    total = sum(Fraction(str(row["facts"].get("daily", 0))) for row in departments)
    complete = total and all("daily" in row["facts"] for row in departments)
    if conflict or not (balanced or complete) or "daily" in open_categories:
        open_categories.add("department_share")
    elif complete:
        for row in departments:
            row["derived"]["share_of_listed_daily"] = float(Fraction(str(row["facts"]["daily"])) / total)
    if not contract.get("spatial", {}).get("scenarios") and not any(r["kind"] == "route" for r in contract["hard"]):
        open_categories.add("journey")
    open_categories.add("room_basis")
    return Result(dict(project_version=version, departments=departments,
                       unresolved=contract["unresolved"], open_categories=sorted(open_categories),
                       **planning_context(contract)))


plan_demand = checked("plan_demand", "从当前委托核对分科负荷和工位下限。proposals 可为空数组，仅对缺项提出"
                      "待确认的开诊小时或每人次分钟数。引用已读单间诊室日均人次区间时填 room_rate_evidence。"
                      "不发布房表，不改变委托。", record(proposals=array(proposal, 0) | {"maxItems": 64}),
                      assess, inputs=("project",))
