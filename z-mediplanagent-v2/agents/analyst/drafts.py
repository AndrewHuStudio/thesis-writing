"""Merge only named planning rows, then audit the whole current program."""
from collections import Counter

from shared.commission_tables import compact, table_functions
from shared.requirements import bind, clauses
from shared.spatial_program import derive, excluded_rooms
from core.contracts import Result
from core.supplements import commission_text
from core.records import issues_for_ids, require_current
from .balance import audit
from .room_batches import add_batches
from .evidence import check


def stations(rooms):
    result = {}
    for room in rooms:
        for actor in room["access"]:
            result.setdefault(actor, []).append(room["id"])
    return result


def _issue(path, code, **detail):
    return dict(path=path, code=code, **detail)


def _difference(path, expected, actual):
    return _issue(path, "total_mismatch", expected=expected, actual=actual,
                  difference=actual - expected)


def _invalid(issues):
    return Result({"owner": "Analyst", "issues": issues}, error="unbalanced_program")


def _group(item):
    return item["department"], item["function"]


def _basis_update(old, new, errors):
    # A revision identifies rows by service pool or by (department, function).
    # Omitting a previously declared target never removes it.
    basis = {**old, **new}
    for field, key in (("departments", lambda item: item["department"]), ("scope", _group)):
        if field not in new:
            continue
        rows = {key(row): row for row in old.get(field, [])}
        seen = set()
        for i, row in enumerate(new[field]):
            name = key(row)
            if name in seen:
                errors.append(_issue(f"basis.{field}[{i}].department", "duplicate"))
            seen.add(name)
            previous = rows.get(name, {})
            if field == "scope" and row["count"] < previous.get("count", 0):
                errors.append(_difference(f"basis.scope[{i}].count", previous["count"], row["count"]))
            merged = {**previous, **row}
            if field == "departments":
                # Each pair expresses one quantity. Audit both when both were submitted.
                for left, right in (("minutes", "hourly_per_position"), ("daily", "daily_share")):
                    if (left in row) != (right in row):
                        merged.pop(right if left in row else left, None)
            rows[name] = merged
        basis[field] = list(rows.values())
    return basis


def _room_update(old, args, errors):
    incoming = args.get("rooms", [])
    errors.extend(issues_for_ids(incoming, "rooms"))
    by_id = {row["id"]: row for row in old}
    targets = args.get("replace_ids")
    if targets is not None:
        if len(targets) != len(incoming):
            errors.append(_difference("replace_ids", len(incoming), len(targets)))
            return old
        seen = set()
        for i, (target, row) in enumerate(zip(targets, incoming)):
            if target not in by_id:
                errors.append(_issue(f"replace_ids[{i}]", "missing"))
            elif target in seen or (row["id"] != target and row["id"] in by_id):
                errors.append(_issue(f"replace_ids[{i}]", "duplicate"))
            else:
                by_id[target] = row
            seen.add(target)
    else:
        for i, row in enumerate(incoming):
            if row["id"] in by_id and row != by_id[row["id"]]:
                errors.append(_issue(f"rooms[{i}].id", "duplicate"))
            else:
                by_id[row["id"]] = row
    return list(by_id.values())


def _assemble(args, work):
    problem = require_current(work, project=args["project_version"])
    if problem:
        return problem
    old = work.data.get("draft")
    if "draft_version" not in args:
        return dict(project_version=args["project_version"], basis=args["basis"],
                    assumptions=args["assumptions"], rooms=args.get("rooms", []))

    problem = require_current(work, draft=args["draft_version"])
    if problem:
        return problem
    if old["project_version"] != args["project_version"]:
        return require_current(work, project=old["project_version"])
    errors = []
    basis = _basis_update(old["basis"], args.get("basis", {}), errors)
    rooms = _room_update(old["rooms"], args, errors)
    if errors:
        return _invalid(errors)
    return dict(project_version=args["project_version"], basis=basis, rooms=rooms,
                assumptions=args.get("assumptions", old["assumptions"]))


def _coverage(basis, rooms, commission, errors):
    """Count against the Analyst's explicit scope, including non-service rooms."""
    if "scope" not in basis:
        # A workload can be saved before any room is specified. Submitting
        # unscoped rooms still means the entire schedule is being checked.
        if not rooms:
            return [_issue("basis.scope", "missing")], {r["department"] for r in basis["departments"]}
        return [], set()
    counts = Counter(map(_group, rooms))
    known = set()
    gaps = []
    unfinished = set()
    for i, item in enumerate(basis["scope"]):
        path = f"basis.scope[{i}]."
        group = _group(item)
        if group in known:
            errors.append(_issue(path + "function", "duplicate"))
        known.add(group)
        if item["source"] not in commission:
            errors.append(_issue(path + "source", "missing_evidence"))
        expected, actual = item["count"], counts[group]
        if expected > actual:
            gaps.append(_difference(path + "count", expected, actual))
            unfinished.add(item["department"])
        elif expected < actual:
            errors.append(_difference(path + "count", expected, actual))
    for i, room in enumerate(rooms):
        if _group(room) not in known:
            errors.append(_issue(f"rooms[{i}].function", "missing"))
    departments = {dept for dept, _ in known}
    for i, row in enumerate(basis["departments"]):
        if row["department"] not in departments:
            issue = _issue(f"basis.departments[{i}].department", "missing")
            if rooms:
                # A batch declares only the uses delivered so far. A separate
                # scope declaration without rooms must cover every given pool.
                gaps.append(issue)
                unfinished.add(row["department"])
            else:
                errors.append(issue)
    return gaps, unfinished


def _pending(issue, unfinished, basis_only, previous):
    # An unrelated unfinished group cannot explain a completed pool's shortage.
    if issue["code"] in ("hourly_shortage", "daily_shortage"):
        return issue["department"] in unfinished
    if (issue["code"] != "total_mismatch" or issue["path"] not in ("basis.daily", "basis.first_peak")
            or issue["difference"] >= 0):
        return False
    # Only a workload-first draft can introduce an unallocated floor target.
    # Later batches may carry or reduce the gap, never reopen a balanced total.
    if previous is None:
        return basis_only
    return any(old["code"] == "total_mismatch" and old["path"] == issue["path"]
               and old["difference"] <= issue["difference"] for old in previous)


def _service_terms(basis, report):
    # Use the audited rate so equivalent minutes and hourly rates compare equally.
    hours = {row["department"]: row["hours"] for row in basis["departments"]}
    return {row["department"]: dict(hours=hours[row["department"]],
                                    hourly_per_position=row["hourly_per_position"])
            for row in report["departments"]}


def _needs_assumption_review(old, draft, report, requirements):
    if not old or not old["assumptions"] or old["assumptions"] != draft["assumptions"]:
        return False
    if _issue("assumptions", "missing_evidence") in old["audit"]["issues"]:
        return True
    before = _service_terms(old["basis"], old["audit"])
    after = _service_terms(draft["basis"], report)
    # Correcting a field to the commission's explicit value is not a new estimate.
    facts = {(item["name"], key): value for item in requirements["hard"] if item["kind"] == "load"
             for key, value in item.get("targets", {}).items()}
    return any(after[name][key] not in (value, facts.get((name, key)))
               for name, terms in before.items() for key, value in terms.items())


def review(draft, project, *, allow_partial=False, requirements=None, previous=None):
    basis, rooms = draft["basis"], draft["rooms"]
    requirements = requirements or bind(project, draft["project_version"])
    excluded = {i for rule in excluded_rooms(requirements.get("spatial", {}), rooms)
                for i in rule["room_indices"]}
    invalid = [_issue(f"rooms[{i}].positions", "unconfirmed_capacity")
               for i in sorted(excluded) if rooms[i]["positions"]]
    if invalid:
        return _invalid(invalid)
    report = audit(basis, rooms)
    errors = report["issues"]
    for issue in errors:
        if not issue["path"].startswith("rooms"):
            issue["path"] = "basis." + issue["path"]
    commission = commission_text(project)
    if not basis["source"].strip():
        errors.append(_issue("basis.source", "missing_evidence"))
    missing = _issue("assumptions", "missing_evidence")
    if (missing in draft.get("audit", {}).get("issues", ())
            or (not draft["assumptions"] and any(item["source"] not in commission
                                                 for item in [basis, *basis["departments"]]))):
        errors.append(missing)
    errors.extend(issues_for_ids(rooms, "rooms"))
    seen = set()
    for i, target in enumerate(basis.get("area_targets", ())):
        key = target["department"], target.get("group")
        if key in seen:
            errors.append(_issue(f"basis.area_targets[{i}].department", "duplicate"))
        if target["max_area"] < target["min_area"]:
            errors.append(_issue(f"basis.area_targets[{i}].max_area", "inverted_area"))
        seen.add(key)
    for i, item in enumerate(rooms):
        if item["min_area"] > item["max_area"]:
            errors.append(_issue(f"rooms[{i}].max_area", "inverted_area"))
        if len(set(item["access"])) != len(item["access"]):
            errors.append(_issue(f"rooms[{i}].access", "duplicate_access"))
    gaps, unfinished = _coverage(basis, rooms, commission, errors)
    basis_only = not rooms and "scope" not in basis
    pending = allow_partial and all(_pending(issue, unfinished, basis_only, previous) for issue in errors)
    errors.extend(gaps)
    if errors and not pending:
        return Result({"owner": "Analyst", **report}, error="unbalanced_program")
    return report


def _scope_names(basis, requirements, commission):
    """An explicit count in the cited clause identifies the use before it becomes a merge key."""
    uses = {item["source"]: item["name"] for item in requirements["hard"]
            if item["kind"] == "function" and "count" in item}
    quotes = {}
    for item in table_functions(requirements):
        name, quote = item["name"], item["quote"]
        quotes.setdefault(name, set()).add(quote)
        if name in quote:
            quotes[name].add(name)
        quotes.setdefault(compact(quote), set()).add(quote)
    if not uses and not quotes:
        return
    lines = clauses(commission)
    for i, row in enumerate(basis.get("scope", ())):
        source = row["source"]
        allowed = quotes.get(row["function"])
        if allowed and source not in allowed:
            yield _issue(f"basis.scope[{i}].source", "source_function_mismatch")
            continue
        parts = clauses(source)
        if source not in commission or len(parts) != 1:
            continue
        named = {name for index, name in uses.items() if name in parts[0] and parts[0] in lines[index]}
        if len(named) == 1 and row["function"] not in named:
            yield _issue(f"basis.scope[{i}].function", "source_function_mismatch")


def save(args, work):
    draft = _assemble(args, work)
    if isinstance(draft, Result):
        return draft
    if "room_batches" in args:
        issues = add_batches(draft, args["room_batches"])
        if issues:
            return _invalid(issues)
    old = work.data.get("draft")
    # Compare the complete expansion so only a true replay may omit the version.
    if old and "draft_version" not in args and any(old[k] != v for k, v in draft.items()):
        return require_current(work, draft=0)
    project = work.data["project"]
    requirements = bind(project, work.versions["project"])
    issues = list(_scope_names(draft["basis"], requirements, commission_text(project)))
    if issues:
        return _invalid(issues)
    report = review(draft, project, allow_partial=True, requirements=requirements,
                    previous=old["audit"]["issues"] if old else None)
    if isinstance(report, Result):
        return report
    if _needs_assumption_review(old, draft, report, requirements):
        report["issues"].append(_issue("assumptions", "missing_evidence"))
    evidence = check(work, draft)
    if isinstance(evidence, Result):
        return evidence
    output = {"audit": report, "stations": {} if report["issues"] else stations(draft["rooms"])}
    # A revision addressed elsewhere cannot invalidate that role's own evidence.
    revision = work.versions.get("revision", 0)
    if old and all(old[k] == v for k, v in draft.items()):
        request = work.data.get("revision")
        if (not request or request.get("target") not in (None, work.role)
                or old["audit"].get("revision_version", 0) == revision):
            return Result(output)
    # Local evidence only. The external projection of a draft excludes audit.
    draft["audit"] = dict(report, revision_version=revision, requirements=requirements)
    program = derive(requirements, draft["basis"], draft["rooms"])
    if program is not None:
        draft["audit"]["spatial_program"] = program
    if evidence:
        draft["audit"]["evidence"] = evidence
    return Result(output, publish={"draft": draft})
