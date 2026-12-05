"""Retain separately sourced research reports outside the editable design."""

from datetime import datetime, timezone
import re
import unicodedata

from domain.floor_draft import fingerprint
from domain.standard_evidence import applicability_gaps, evidence_matches, project_conditions, site_review_items
from domain.site_capacity import site_context
from domain.quantities import CAPACITY, capacity


def normalize(text):
    normalized = unicodedata.normalize("NFKC", text or "").lower().replace("m2", "平方米")
    def measure(match):
        amount, unit = capacity(match[0])
        return f"{amount:g}{unit}"
    return re.sub(r"[\s，。？！,!?]+|(?<!\d)\.|\.(?!\d)", "", CAPACITY.sub(measure, normalized))


def conditions(project, topics):
    keys = ("hospital_type", "location", "beds", "construction", "floor", "scale", "site", "entry_requirement", "functional_scope")
    return dict(project={key: project[key] for key in keys if project.get(key)}, topics=sorted(set(topics)))


def scope_input_version(state):
    messages = [normalize(t["user"]) for t in state.get("history", []) if t.get("user")]
    messages.append(normalize(state.get("message")))
    # Keep the latest occurrence so a later correction still takes precedence.
    distinct = list(dict.fromkeys(reversed(messages)))
    return fingerprint([state.get("brief"), distinct, site_context(state)])


def evidence_query(key, state, context):
    assignment = state.get("assignment") or {}
    # Standard topics already capture the space; an explicit architectural question can further narrow the lookup.
    focus = normalize(assignment.get("focus") if key == "standards" else assignment.get("focus") or state.get("message"))
    scope = dict(context["project"])
    if key == "standards":
        scope.pop("site", None)
    if "scale" in scope:
        scope["scale"] = normalize(scope["scale"])
    return dict(context=dict(project=scope, topics=context["topics"]), focus=focus)


def adopted_items(key, floor, report):
    selected = (floor or {}).get(key) or {}
    if key == "standards":
        if not (floor or {}).get("approvals", {}).get("standards"):
            return []
        keys = {(item.get("id"), item.get("pdf_sha256"), item.get("edition")) for item in selected.get("clauses", [])}
        return [item["id"] for item in report.get("clauses", [])
                if item.get("id") and (item["id"], item.get("pdf_sha256"), item.get("edition")) in keys]
    known = {row.get("url") for row in selected.get("options", []) if row.get("id") in selected.get("selected", [])}
    return [row["id"] for row in report.get("options", []) if row.get("id") and row.get("url") and row["url"] in known]


def standards_retry(state):
    text = state.get("message") or ""
    return any(word in text for word in ("重试", "再查一次", "再检索一次", "重新检索", "重新查", "再次检索", "重新搜索"))


def reusable_standards(report):
    return (report.get("status") == "page_checked" and bool(report.get("clauses"))
            and evidence_matches(report["clauses"], report.get("topics") or [], full_catalogue=True)
            and all(item.get("evidence_status") == "page_checked" for item in report["clauses"]))


def recheck_pages(report, project, topics):
    """Keep checked source text and compute applicability for the new project."""
    if not report or set(report.get("topics") or []) != set(topics) or not reusable_standards(report):
        return None
    conditions_now = project_conditions(project)
    old_gaps = applicability_gaps(report.get("project_conditions") or {})
    gaps = [gap for gap in report.get("gaps", []) if gap not in old_gaps]
    gaps = list(dict.fromkeys([*applicability_gaps(conditions_now), *gaps]))
    clauses = [dict(row, review_status="awaiting_architect") for row in report["clauses"]]
    updated = {k: v for k, v in report.items() if k not in {"choices", "site_basis"}}
    updated.update(clauses=clauses, project_conditions=conditions_now, gaps=gaps,
                   applicability="pending" if gaps else "awaiting_architect")
    updated["site_review_items"] = site_review_items(updated)
    return updated


def prior_report(state, key, query, context=None):
    record = state.get("research") or {}
    saved = (record.get("evidence") or {}).get(key) or {}
    report = record.get(key)
    refresh = state.get("refresh_evidence") or (state.get("assignment") or {}).get("refresh")
    if key == "standards" and not refresh and not standards_retry(state) and saved.get("query") != query:
        pages = record.get("standard_pages") or report
        checked = recheck_pages(pages, query["context"]["project"], query["context"]["topics"])
        if checked:
            retain_report(state, key, checked, query, context or query["context"])
            return checked
    if (state.get("refresh_evidence") or (state.get("assignment") or {}).get("refresh") or
            saved.get("state") == "expired" or saved.get("query") != query or not report):
        return None
    if key == "standards" and (standards_retry(state) or not reusable_standards(report)):
        return None
    if saved.get("version") == fingerprint(report):
        saved["adopted"] = adopted_items(key, state.get("floor"), report)
        return report
    return None


def retain_report(state, key, report, query, context):
    research = dict(state.get("research") or {})
    prior = research.get("context")
    changed = not isinstance(prior, dict) or not isinstance(prior.get("project"), dict) or (
        not isinstance(prior.get("topics"), list) or evidence_query(key, state, prior)["context"] != query["context"])
    entries = dict(research.get("evidence") or {})
    expired = dict(research.get("superseded") or {})
    version = fingerprint(report)
    for kind, old in entries.items():
        if kind == key and (old.get("version") != version or old.get("query") != query):
            expired[kind] = dict(old, state="expired")
    if changed or prior != context:
        for kind, old in list(entries.items()):
            if old.get("query", {}).get("context") != evidence_query(kind, state, context)["context"]:
                expired[kind] = dict(old, state="expired")
                entries.pop(kind)
                research.pop(kind, None)
                if kind == "cases":
                    research.pop("reading", None)
    items = report.get("options" if key == "cases" else "clauses") or []
    urls = [row.get("url") or row.get("file") for row in items]
    verified = bool(items) and all(row.get("evidence_status") == "page_checked" if key == "standards"
                                   else row.get("source") == "project_page" for row in items)
    if key == "cases" and research.get("cases") != report:
        research.pop("reading", None)
    entries[key] = dict(query=query, version=version, state="verified" if verified else "retrieved",
                        checked_at=datetime.now(timezone.utc).isoformat(), sources=[url for url in urls if url],
                        adopted=adopted_items(key, state.get("floor"), report), gaps=list(report.get("gaps") or []))
    if key == "standards" and reusable_standards(report):
        research["standard_pages"] = report
    research.update({key: report}, project=context["project"], context=context, evidence=entries, superseded=expired)
    research["scope_input_version"] = scope_input_version(state)
    state["research"] = research
    return research
