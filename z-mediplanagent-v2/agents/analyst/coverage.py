"""Final check against the app's independent reading of this version of the commission."""
from collections import Counter

from app.requirements import bind
from core.contracts import Result
from core.data import encode


def _issue(path, code, **extra):
    return dict(path=path, code=code, **extra)


def _gap(path, actual, expected):
    difference = actual - expected
    # The existing projection only admits bounded differences.
    detail = dict(difference=difference) if abs(difference) <= 999_999 else {}
    return _issue(path, "total_mismatch", **detail)


def _uses(hard, rooms):
    joint = {}
    for item in hard:
        if "joint" in item:
            joint.setdefault(item["joint"], set()).add(item["name"])
    return {r["id"]: {r["function"]}.union(joint.get(r["function"], ())) for r in rooms}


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
            actual = rows[index][key] if key == "other_peak" else audit[key]
            if actual != expected:
                yield _gap(f"basis.departments[{index}].{key}", actual, expected)

    # The present grammar cannot establish service rates or working hours.
    # Explicit planning assumptions may accompany a brief, but cannot override a hard fact.
    if not draft["assumptions"]:
        yield _issue("assumptions", "missing_evidence")


def _journeys(hard, functions, journeys):
    for i, rule in enumerate(item for item in hard if item["kind"] == "route"):
        paths = [(j, trip["stops"]) for j, trip in enumerate(journeys) if trip["actor"] == rule["actor"]]
        if not paths:
            yield _issue(f"journeys[{i}].actor", "missing")
            continue
        for j, stops in paths:
            # Ordered subsequence of one journey, not a union across different people.
            actual = iter(functions[key] for key in stops)
            if all(any(stop in names for names in actual) for stop in rule["stops"]):
                break
        else:
            yield _issue(f"journeys[{paths[0][0]}].stops", "unavailable_station")


def rejection(work, report, journeys):
    draft = work.data["draft"]
    contract = bind(work.data["project"], work.versions["project"])
    audit = draft.get("audit")
    saved = audit.get("requirements") if type(audit) is dict else None
    if encode(saved) != encode(contract):
        return Result(dict(owner="Analyst", key="project"), error="stale_version")
    hard = contract["hard"]
    functions = _uses(hard, draft["rooms"])
    if contract["unresolved"] or not hard:
        issues = [_issue("basis.source", "missing_evidence")]
    else:
        issues = list(_programme(hard, draft, report, functions))
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="unbalanced_program")
    issues = list(_journeys(hard, functions, journeys))
    if issues:
        return Result(dict(owner="Analyst", issues=issues), error="invalid_journey")
