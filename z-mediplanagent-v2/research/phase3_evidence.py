"""Read-only counts and event references from a Project or result.json, without free text."""
from collections import Counter
import re

from graph.state import DEPENDENTS, OWNERS
from infrastructure.data import Denied, decode
from research.collaboration import ACTIONS, LABELS, ROLES


def _versions(record):
    return {k: v for k, v in record.get("versions", {}).items() if (k in OWNERS or k == "decisions") and type(v) is int}


def _role(value):
    return value if value in ROLES else None


def _outcome(event):
    action, note = event["action"], event.get("note", "")
    if action == "invalid":
        return dict(failure="incomplete_response" if event.get("failure") == "incomplete_response" else "invalid")
    if "published" not in event:
        return {}
    # A ToolNode rejection can precede the solver or any other professional tool.
    if not event["published"] and note.startswith("工具执行失败"):
        return dict(failure="tool_error")
    if action in ("publish_brief", "predict_access", "publish_topology", "inspect_plan") and not event["published"]:
        return dict(failure=action + "_unpublished")
    if action != "solve" or "candidate" in event["published"]:
        return {}
    # Only numeric measurements from the solver's structured receipt may leave the task.
    status = note.partition(" ")[0]
    if status not in ("unknown", "infeasible", "invalid"):
        return dict(failure="unclassified")
    result = dict(failure="invalid_input" if status == "invalid" else status)
    if "{" not in note:
        return result
    try:
        details = decode(note[note.index("{"):])
    except Denied:
        return result
    if not isinstance(details, dict):
        return result
    if status == "unknown" and details.get("code") == "attempt_limit":
        result["failure"] = "attempt_limit"
    for key in ("deepest_placed", "attempts"):
        if type(details.get(key)) is int:
            result[key] = details[key]
    return result


def _timeline(events):
    active = {}
    for event in events:
        action = event["action"] if event["action"] in ACTIONS else "unknown"
        row = dict(turn=int(event["turn"]), role=_role(event["role"]), action=action, **_outcome(event))
        if action == "transfer":
            row["target"] = _role(event.get("target"))
        if "versions" in event:
            row["versions"] = _versions(event)
        if action == "record_decision":
            for key in event.get("invalidated", []):
                if key in ("topology", "candidate", "review") and key in active:
                    row.setdefault("invalidated", {})[key] = active.pop(key)
        for product in event.get("published", ()):
            if product not in OWNERS and product != "decisions":
                continue
            row.setdefault("published", []).append(product)
            version = row.get("versions", {}).get(product)
            if version is None or active.get(product) == version:
                continue
            for name in DEPENDENTS.get(product, ()):
                if name in active:
                    row.setdefault("invalidated", {})[name] = active.pop(name)
            active[product] = version
        yield event, row


def _changes(event):
    if event.get("issue"):
        yield "opened", f'Q{event["turn"]}'
    for name in ("answers", "checks", "reopen", "refer", "rulings"):
        for key in event.get(name, ()):
            yield name, key
    # Early events used resolved alone. Later ones also record the actual answers separately.
    for key in event.get("resolved", ()):
        if key not in event.get("answers", {}) and key not in event.get("checks", {}):
            yield "legacy_resolved", key


def evidence(state: dict) -> dict:
    """Count recorded events, without assigning credit for intent or professional correctness."""
    issues, transfers, timeline = {}, {}, []
    failures, human = Counter(), Counter(feedback=0, resume=0)
    counts = dict.fromkeys(("opened", "answers", "checks", "reopen", "refer", "rulings", "legacy_resolved"), 0)
    for event, row in _timeline(state["events"]):
        timeline.append(row)
        if row["role"] in ("operator", "user") and row["action"] in human:
            human[row["action"]] += 1
        if row["action"] == "transfer" and row["role"] and row["target"]:
            transfers.setdefault(row["role"], Counter())[row["target"]] += 1
        if "failure" in row:
            failures[row["failure"]] += 1
        for change, key in _changes(event):
            if not re.fullmatch(r"Q[0-9]+", key):
                continue
            counts[change] += 1
            item = issues.setdefault(key, dict(history=[], status="unconfirmed"))
            item["history"].append(dict(row, action=change))
            if change == "opened":
                item["source"] = row["role"]
            if change in ("opened", "refer"):
                item["target"] = row.get("target")
            if change in ("checks", "legacy_resolved"):
                item["status"] = "check_recorded" if change == "checks" else change

    versions = _versions(state)
    status = state.get("status")
    report = dict(turn=int(state["turn"]), status=status if status in LABELS else None, review=None,
                  versions=versions, current_versions={k: v for k, v in versions.items() if state.get(k)},
                  timeline=timeline, issues=issues, issue_counts=counts, human=dict(human),
                  transfers={k: dict(v) for k, v in transfers.items()}, failures=dict(failures))
    review, candidate = state.get("review"), state.get("candidate")
    if review and type(review.get("ok")) is bool:
        matches = bool(candidate and candidate.get("id") and candidate["id"] == review.get("candidate_id"))
        report["review"] = dict(ok=review["ok"], matches_candidate=matches)
    for field, status in (("issues", "active"), ("awaiting", "awaiting")):
        report[status] = []
        for item in state.get(field, []):
            key = item["id"]
            if re.fullmatch(r"Q[0-9]+", key):
                report[status].append(key)
                issues.setdefault(key, dict(history=[])).update(status=status, source=_role(item["source"]),
                                                                target=_role(item["target"]))
    return report
