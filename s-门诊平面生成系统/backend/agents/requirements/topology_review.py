"""Review topology evidence against the requirements currently in scope."""

from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from domain.standard_evidence import topics_in


def candidates(graph):
    return bool(graph.get("amendments") or graph.get("routes") or graph.get("constraints")
                or (graph.get("input") or {}).get("standards"))


def review_constraints(graph):
    nodes = {row["id"]: row for row in graph.get("nodes", []) if row.get("id")}
    items = []
    for clause in (graph.get("input") or {}).get("standards", []):
        topic = clause.get("topic")
        if clause.get("evidence_status") != "page_checked" or not topic:
            continue
        related = [row for row in nodes.values() if topic in topics_in(row.get("name") or "")]
        if not related:
            continue
        items.append(dict(id=clause["id"], title=clause["constraint"], scope=clause.get("applies_to"),
                          required=clause.get("strength") == "required", source=clause,
                          spaces=[dict(id=row["id"], name=row.get("name") or row["id"]) for row in related],
                          detail="按所列空间核对连接与流线。涉及净宽、面积及实际距离的内容留待几何核验。"))
    for rule in graph.get("constraints", []):
        pair = rule.get("pair") or []
        if len(pair) != 2 or any(key not in nodes for key in pair) or rule.get("priority") == "pending":
            continue
        if rule.get("origin") not in {None, "standard", "brief", "architect"}:
            continue
        relation = rule.get("relation")
        label = {"direct": "需要直连", "near": "需要邻近", "separate": "需要分隔",
                 "forbid_direct": "应避免直连", "via_corridor": "需经走廊连通"}.get(relation)
        if not label:
            continue
        spaces = [dict(id=key, name=nodes[key].get("name") or key) for key in pair]
        items.append(dict(id=fingerprint([pair, relation, rule.get("source")]), title="与".join(r["name"] for r in spaces) + label,
                          required=rule.get("priority") == "hard", spaces=spaces,
                          detail=str(rule.get("source") or "本轮已记录的空间关系")))
    items = sorted({item["id"]: item for item in items}.values(), key=lambda row: not row["required"])
    return dict(items=items[:5], amendments=graph.get("amendments", []), routes=graph.get("routes", []),
                status="awaiting_review" if items else "reviewed")


def save_choice(items, choices, request):
    item = next((row for row in items if row["id"] == request.get("item_id")), None)
    choice = request.get("choice")
    if not item or choice not in ("adopt", "decline"):
        raise DesignError("请选择本版中仍待核对的要求。")
    if item["id"] in choices and not (choices[item["id"]] == "disputed" and choice == "adopt"):
        raise DesignError("此项已记录，请使用本版最新核对结果。")
    return dict(choices, **{item["id"]: ("disputed" if choice == "decline" and item["required"] else choice)})
