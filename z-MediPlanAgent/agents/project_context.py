"""Bounded role-visible summaries from the authoritative Store, never a second project state."""

from collections import Counter

from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, ORG, REPORT, STUDY


def compact(value):
    if len(value) <= 12:
        return value
    return {"count": len(value), "sample": dict(list(value.items())[:6])}


def summary(key, item):
    if key == BRIEF_KEY and "ground_program" in item:
        case = item["ground_program"]["case"]
        return dict(kind="ground_program", departments=compact(case["departments"]),
                    hospital=compact(case["hospital"]), brief=case["brief"], project_revision=item["project_revision"],
                    assumptions=item["open_questions"][:3], published=True)
    if key == ORG:
        intent = item["intent"]
        return dict(sources=item["sources"], weights=intent["weights"], mode=item["mode"],
                    entrances=dict(Counter(a["role"] for a in intent["entrances"])),
                    proposed=len(intent["proposed"]), geometry="unverified")
    if key == STUDY:
        return dict(sources=item["sources"], candidates=len(item["comparison"]), seed=item["method"]["seed"])
    if key == LAYOUT_KEY and item.get("schema_version") == 2:
        binding = item["delivery"]
        return dict(sources=item["sources"], method=binding["method"], study_revision=binding["study_revision"],
                    candidate=binding["candidate"], rooms=len(item["plan"]["rooms"]),
                    doors=len(item["plan"]["doors"]), decision=binding["decision"][:160])
    if key == REPORT:
        return dict(sources=item["sources"], indoor=item["indoor"], skipped=len(item["skipped"]),
                    not_evaluated=list(item["not_evaluated"]), findings=dict(Counter(i["code"] for i in item["issues"])),
                    actionable=len(item.get("requests", [])), unverified=item["unverified"])
    return {}


def project_context(store, roles, state):
    role = roles[state["agent"]]
    scope = state.get("completion_scope", {})
    if (state.get("completion_type") not in ("ground_delivery", "floor_review")
            and scope.get("operation") not in ("program", "organize", "compose")
            and "floor_revision" not in scope):
        return {}
    keys = [k for k in (BRIEF_KEY, ORG, STUDY, LAYOUT_KEY, REPORT) if k in role.read_keys]
    result = {}
    for key, (revision, item, stale) in store.describe(keys).items():
        row = dict(revision=revision, stale=stale)
        if revision and not stale:
            row.update(summary(key, item))
        result[key] = row
    return result
