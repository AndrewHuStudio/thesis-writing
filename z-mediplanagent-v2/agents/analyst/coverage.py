"""Final check against the app's independent reading of this version of the commission."""
from collections import Counter

from shared.requirements import bind
from shared.commission_review import demand_reviews, uncovered_uses
from shared.journeys import matches, room_uses, scenario_issues
from shared.spatial_program import derive
from core.contracts import Result
from core.data import encode


def _issue(path, code, **extra):
    return dict(path=path, code=code, **extra)


def _gap(path, actual, expected):
    difference = actual - expected
    # The existing projection only admits bounded differences.
    detail = dict(difference=difference) if abs(difference) <= 999_999 else {}
    return _issue(path, "total_mismatch", **detail)


def _programme(hard, draft, report, functions):
    rooms = draft["rooms"]
    counts = Counter(name for room in rooms for name in functions[room["id"]])
    grouped = Counter((r["department"], name) for r in rooms for name in functions[r["id"]])
    rows = draft["basis"]["departments"]
    pools = {row["department"]: (i, row) for i, row in enumerate(report["departments"])}
    branches = {r["department"] for r in rooms if r["positions"] and "patient" in r["access"]}
    # Indices of missing rows refer to the original order, never a fabricated
    # department name, quote, or private free text in a correction.
    uses = [item for item in hard if item["kind"] == "function"]
    for i, item in enumerate(uses):
        name = item["name"]
        n = grouped[item["department"], name] if "department" in item else counts[name]
        if n == 0:
            yield _issue(f"basis.scope[{i}].function", "missing")
        elif "count" in item and (n < item["count"] or (not item["minimum"] and n != item["count"])):
            yield _gap(f"basis.scope[{i}].count", n, item["count"])

    for i, item in enumerate(r for r in hard if r["kind"] in ("department", "load")):
        name = item["name"]
        if name not in pools or (item["kind"] == "department" and name not in branches):
            yield _issue(f"basis.departments[{i}].department", "missing")
            continue
        index, audit = pools[name]
        for key, expected in item.get("targets", {}).items():
            actual = rows[index][key] if key in ("other_peak", "hours") else audit[key]
            if actual != expected:
                yield _gap(f"basis.departments[{index}].{key}", actual, expected)

    # The present grammar cannot establish service rates or working hours.
    # Explicit planning assumptions may accompany a brief, but cannot override a hard fact.
    if not draft["assumptions"]:
        yield _issue("assumptions", "missing_evidence")


def _journeys(hard, functions, journeys):
    for i, rule in enumerate(item for item in hard if item["kind"] == "route"):
        paths = [(j, trip) for j, trip in enumerate(journeys) if trip["actor"] == rule["actor"]]
        if not paths:
            yield _issue(f"journeys[{i}].actor", "missing")
            continue
        if not any(matches(rule, trip, functions) for _, trip in paths):
            yield _issue(f"journeys[{paths[0][0]}].stops", "unavailable_station")


def rejection(work, report, journeys):
    draft = work.data["draft"]
    contract = bind(work.data["project"], work.versions["project"])
    audit = draft.get("audit")
    saved = audit.get("requirements") if type(audit) is dict else None
    if encode(saved) != encode(contract):
        return Result(dict(owner="Analyst", key="project"), error="stale_version")
    program = derive(contract, draft["basis"], draft["rooms"])
    if encode(audit.get("spatial_program")) != encode(program):
        return Result(dict(owner="Analyst", key="draft"), error="stale_version")
    hard = contract["hard"]
    functions = room_uses(hard, draft["rooms"])
    excluded = set(contract.get("exclusions", ()))
    if (contract["unresolved"] or not hard or contract.get("conflicts")
            or any(excluded.intersection(names) for names in functions.values())):
        issues = [_issue("basis.source", "missing_evidence")]
    else:
        issues = list(_programme(hard, draft, report, functions))
        issues.extend(demand_reviews(contract, draft, report))
        issues.extend(_issue(f"basis.scope[{index}].function", "function_zone_mismatch")
                      for index, item in uncovered_uses(contract, draft)
                      if any(item["name"] in names for names in functions.values()))
    if program:
        for rule in program.get("circulation", {}).get("waiting", ()):
            if len(rule["room_indices"]) != rule["count"]:
                issues.append(_issue("rooms", "waiting_count_mismatch"))
        for count in program["floor"]["count_targets"]:
            if count["total"] != len(draft["rooms"]):
                issues.append(_gap("rooms", len(draft["rooms"]), count["total"]))
        for target in program["floor"]["observation_targets"]:
            actual = program["floor"]["observation_places"]
            if actual != target["count"]:
                issues.append(_gap("rooms", actual, target["count"]) | {"code": "observation_mismatch"})
        for allocation in program["floor"]["observation_allocations"]:
            if allocation["allocated"] == allocation["count"]:
                continue
            indices = allocation["room_indices"]
            if len(indices) != 1:
                issues.append(_issue("rooms", "observation_distribution"))
            else:
                path = f"rooms[{indices[0]}].observation_places"
                issues.append(_gap(path, allocation["allocated"], allocation["count"])
                              | {"code": "observation_mismatch"})
        for i in program["unassigned_targets"]:
            issues.append(_issue(f"basis.area_targets[{i}].department", "missing"))
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="unbalanced_program")
    issues = list(_journeys(hard, functions, journeys))
    issues.extend(scenario_issues((program or {}).get("scenarios", ()), journeys))
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="invalid_journey")
