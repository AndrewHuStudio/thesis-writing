"""Offline checks on decoded V2 evidence, never a sender or a journal opener.

Pass an independently verified original payload, record["versions"] and docs
from the same verified Core receipt. Supply requirements reviewed against that
original, never derived from the submitted scope. This checks the latest stored
documents, not the authenticity of a receipt or a history of superseded rows.
"""
from dataclasses import dataclass
import re

from agents.analyst import role
from app.commission import parse
from core.contracts import Work
from core.data import encode, fingerprint
from core.validation import InvalidArguments, validate_call


@dataclass(frozen=True)
class Requirement:
    """One reviewed mapping. Leave uncertain quantities and actors unspecified."""

    quote: str
    department: str
    function: str
    minimum_rooms: int = 1
    service: bool = False
    daily: float | None = None
    first_peak: float | None = None
    other_peak: float | None = None
    actor: str | None = None


def _replay(name, args, data, versions, issues):
    tool = next(t for t in role.tools if t.name == name)
    try:
        validate_call(tool.schema, args)
    except InvalidArguments as error:
        issues.extend(dict(code="invalid_arguments", tool=name, **item) for item in error.issues)
        return None
    work = Work(role.name, "offline", "核验", role.reads, role.writes, data, versions)
    result = tool.run(args, work)
    if result.error:
        issues.extend(result.output.get("issues") or [dict(code=result.error, **result.output)])
        return None
    return result.publish


def _coverage(report, requirements, project, draft, journeys):
    basis = draft["basis"]
    text = project["commission"]
    issues, manual = report["issues"], report["manual"]
    extras = {d["department"]: d["other_peak"] for d in basis["departments"]}
    pools = {row["department"]: dict(row, other_peak=extras[row["department"]])
             for row in report["audit"]["departments"]}
    groups = {(g["department"], g["function"]): g for g in basis.get("scope", [])}
    visited = {(trip["actor"], stop) for trip in journeys or () for stop in trip["stops"]}
    for req in requirements:
        group = req.department, req.function
        if not req.quote.strip() or req.quote not in text:
            issues.append(dict(code="requirement_not_in_original", quote=req.quote))
            continue
        ids = [r["id"] for r in draft["rooms"] if (r["department"], r["function"]) == group]
        row = groups.get(group)
        detail = dict(quote=req.quote, department=req.department, function=req.function)
        if "scope" in basis and (not row or row["count"] < req.minimum_rooms):
            issues.append(dict(code="scope_shortfall", expected=req.minimum_rooms,
                               actual=row["count"] if row else 0, **detail))
        if row and req.quote not in row["source"] and row["source"] not in req.quote:
            manual.append(dict(code="check_scope_quote", source=row["source"], **detail))
        if len(ids) < req.minimum_rooms:
            issues.append(dict(code="room_shortfall", expected=req.minimum_rooms, rooms=ids, **detail))
        if journeys and req.actor and not any((req.actor, key) in visited for key in ids):
            issues.append(dict(code="missing_visit", actor=req.actor, rooms=ids, **detail))

        targets = {"daily": req.daily, "first_peak": req.first_peak, "other_peak": req.other_peak}
        pool = pools.get(req.department)
        if not pool:
            if req.service or any(v is not None for v in targets.values()):
                issues.append(dict(code="missing_pool", **detail))
            continue
        for field, expected in targets.items():
            if expected is None:
                continue
            actual = pool[field]
            if actual != expected:
                issues.append(dict(code="demand_mismatch", field=field, expected=expected,
                                   actual=actual, **detail))

    _manual_checks(manual, requirements, project, draft, journeys)


def _manual_checks(manual, requirements, project, draft, journeys):
    text = project["commission"]
    basis = draft["basis"]
    # Punctuation only suggests review prompts. Quotation or word overlap
    # cannot establish coverage, a service rate, or clinical validity.
    fragments = re.split(r"[、；。\n（）]+", text)
    pending = [s.strip() for s in fragments if s.strip()
               and not any(s.strip() in req.quote for req in requirements)]
    if pending or not requirements:
        manual.append(dict(code="unmapped_commission", fragments=pending))
    if "scope" not in basis:
        manual.append(dict(code="implicit_scope"))
    sources = [("basis", basis)]
    sources.extend((f"basis.departments[{i}]", row) for i, row in enumerate(basis["departments"]))
    for path, item in sources:
        manual.append(dict(code="verify_evidence", path=path + ".source",
                           quoted=item["source"] in text, source=item["source"]))
    manual.append(dict(code="verify_assumptions" if draft["assumptions"] else "no_assumptions",
                       assumptions=draft["assumptions"]))
    manual.append(dict(code="verify_room_uses_and_areas"))
    if journeys:
        entrance_roles = {entry["role"] for entry in project["layout_site"]["entrances"]}
        manual.append(dict(code="verify_indoor_routes", unrepresented=sorted(
            entrance_roles - {trip["actor"] for trip in journeys})))


def check_delivery(original, versions, docs, requirements=()):
    """Return concrete failures and separate human checks. Never certify free text."""
    project = parse(original)
    issues = []
    report = dict(issues=issues, manual=[], project=fingerprint(original), versions=versions)
    for key in ("project", "draft", "brief", "revision"):
        if key not in docs:
            if key != "revision" or versions.get(key):
                issues.append(dict(code="missing_document", key=key))
            continue
        version, _, dependencies, _, _ = docs[key]
        if type(version) is not int or version < 1 or version != versions.get(key):
            issues.append(dict(code="stale_version", key=key))
        parents = {"draft": ("project",), "brief": ("project", "draft")}.get(key, ())
        if any(dependencies.get(k) != versions.get(k) for k in parents):
            issues.append(dict(code="stale_dependency", key=key))
    if "project" in docs and fingerprint({"project": docs["project"][1]}) != report["project"]:
        issues.append(dict(code="wrong_project"))
    if any(issue.get("key") != "brief" for issue in issues):
        return report

    draft = docs["draft"][1]
    history = docs["draft"][4]
    if "revision" in docs:
        revision = docs["revision"][1]
        if (revision["target"] == role.name
                and versions.get("brief", 0) <= revision["replace_version"]):
            issues.append(dict(code="revision_pending", key="brief"))
    # Rebuild the merged draft as a complete submission, without trusting
    # saved totals or interpreting an unfinished batch as a final schedule.
    args = {k: v for k, v in draft.items() if k != "audit"}
    published = _replay("audit_program", args, {"project": project},
                        {"project": versions["project"], "revision": history.get("revision", 0)}, issues)
    if not published:
        return report
    rebuilt = published["draft"]
    report["audit"] = rebuilt["audit"]
    issues.extend(rebuilt["audit"]["issues"])
    if encode(draft) != encode(rebuilt):
        issues.append(dict(code="draft_mismatch"))
        return report
    if rebuilt["audit"]["issues"]:
        return report
    if issues:
        _coverage(report, tuple(requirements), project, rebuilt, None)
        return report

    brief = docs["brief"][1]
    args = {k: brief[k] for k in ("draft_version", "journeys") if k in brief}
    published = _replay("publish_brief", args, {"project": project, "draft": rebuilt}, versions, issues)
    if not published:
        return report
    if encode(published["brief"]) != encode(brief):
        issues.append(dict(code="brief_mismatch"))
        return report
    _coverage(report, tuple(requirements), project, rebuilt, brief["journeys"])
    return report
