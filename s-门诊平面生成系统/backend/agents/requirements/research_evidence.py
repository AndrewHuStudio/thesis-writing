"""Retain separately sourced research reports outside the editable design."""

from datetime import datetime, timezone
import re
import unicodedata

from domain.floor_draft import fingerprint
from domain.quantities import CAPACITY, capacity


def normalize(text):
    normalized = unicodedata.normalize("NFKC", text or "").lower().replace("m2", "平方米")
    def measure(match):
        amount, unit = capacity(match[0])
        return f"{amount:g}{unit}"
    return re.sub(r"[\s，。？！,!?]+|(?<!\d)\.|\.(?!\d)", "", CAPACITY.sub(measure, normalized))


def conditions(project, topics):
    keys = ("hospital_type", "location", "beds", "construction", "floor", "scale")
    return dict(project={key: project[key] for key in keys if project.get(key)}, topics=sorted(set(topics)))


def evidence_query(key, state, context):
    assignment = state.get("assignment") or {}
    # Case selection and interpretation depend on the architectural question.
    focus = "" if key == "standards" else normalize(assignment.get("focus") or state.get("message"))
    scope = dict(context["project"])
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


def prior_report(state, key, query):
    record = state.get("research") or {}
    saved = (record.get("evidence") or {}).get(key) or {}
    report = record.get(key)
    if (state.get("refresh_evidence") or (state.get("assignment") or {}).get("refresh") or
            saved.get("state") == "expired" or saved.get("query") != query or not report):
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
        if changed or kind == key and (old.get("version") != version or old.get("query") != query):
            expired[kind] = dict(old, state="expired")
    if changed:
        research = {}
        entries = {}
    items = report.get("options" if key == "cases" else "clauses") or []
    urls = [row.get("url") or row.get("file") for row in items]
    verified = bool(items) and all(row.get("evidence_status") == "page_checked" if key == "standards"
                                   else row.get("source") == "project_page" for row in items)
    if key == "cases" and research.get("cases") != report:
        research.pop("reading", None)
    entries[key] = dict(query=query, version=version, state="verified" if verified else "retrieved",
                        checked_at=datetime.now(timezone.utc).isoformat(), sources=[url for url in urls if url],
                        adopted=adopted_items(key, state.get("floor"), report), gaps=list(report.get("gaps") or []))
    research.update({key: report}, project=context["project"], context=context, evidence=entries, superseded=expired)
    state["research"] = research
    return research
