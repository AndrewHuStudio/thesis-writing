"""Versioned professional obligations, without private source text."""
from infrastructure.data import Denied, fingerprint, require

ACCESS = {"required_access", "service_window"}
FACILITIES = {"low_counter", "turning_clearance", "review_item"}


def reference(state, ref):
    for row in state.get("references", []):
        if row["ref"] == ref:
            return row
    raise Denied("请先用 find_evidence 定位资料，引用本任务的 K 编号。")


def current_fact(row):
    from .knowledge_index import read
    from .knowledge_facts import interpret
    item = read(row["id"])
    require(item["version"] == row["version"] and item["pages"] == row["pages"]
            and item["id"] == row["id"], "stale_reference")
    facts = interpret(item)
    check = {key: facts[key] for key in ("kind", "interpretation", "effects")}
    if check["kind"] == "clause" and not check["effects"]:
        check["effects"] = ["review_item"]
    return check


def blockers(state):
    """A changed brief or withdrawn evidence cannot silently deactivate an obligation."""
    if not state.get("decisions"):
        return []
    failed, checked = [], {}
    digest = fingerprint(state.get("brief"))
    for row in state.get("decisions", []):
        if row["status"] != "adopt":
            continue
        reason = ""
        ref = row.get("ref")
        if row.get("brief_digest") != digest:
            reason = "房表换版"
        elif ref == "commission":
            if not row.get("basis") or row["basis"] not in state.get("commission", ""):
                reason = "委托依据已变"
        elif ref:
            try:
                if ref not in checked:
                    checked[ref] = current_fact(reference(state, ref))
                if (row["effect"] not in checked[ref]["effects"] or
                        row.get("fact_digest") != fingerprint(checked[ref]) or
                        row.get("check") != checked[ref]["interpretation"]):
                    reason = "释义已变"
            except Denied:
                reason = "本地证据不可用"
        else:
            reason = "依据缺失"
        if reason:
            failed.append(dict(decision=row["id"], owner=row["owner"], reason=reason))
    return failed


def apply_review(state, report):
    if not state.get("decisions"):
        return
    failures = blockers(state)
    if failures:
        report.update(ok=False, invalid_decisions=failures)
    pending = list(report.get("pending", []))
    for row in state["decisions"]:
        if row["status"] == "reject":
            continue
        if row["status"] == "pending" or row["effect"] in FACILITIES:
            # A room polygon alone cannot verify a counter or the free area in front.
            label = f'{row["effect"]}:{row["target"]}:{row["id"]}'
            if label not in pending:
                pending.append(label)
    report["pending"] = pending


def decision(state, *, status, ref, target, actor, peer, reason, effect, basis, replaces):
    owner = state["role"]
    existing = state.get("decisions", [])
    previous = next((r for r in existing if r["id"] == replaces), None)
    require(not replaces or previous and previous["owner"] == owner, "只有原决定人可按 D 编号改判。")
    require(4 <= len(reason.strip()) <= 240, "说明适用条件和判断理由，限 4 至 240 字。")
    rooms = {r["id"]: r for r in (state.get("brief") or {}).get("rooms", [])}
    require(status in {"adopt", "pending", "reject"}, "需说明采纳、待核或拒用。")
    require(effect in ACCESS | FACILITIES | {"note"}, "未知检查项。")
    item = dict(id=replaces or f"D{len(existing)+1}", owner=owner, target=target, peer=peer,
                status=status, actor=actor, reason=reason.strip(), effect=effect, ref=ref,
                brief_digest=fingerprint(state.get("brief")), basis=basis)
    if previous and status == "reject" and previous["ref"] == ref:
        return {k: v for k, v in previous.items() if k != "check"} | dict(status="reject", reason=reason.strip())
    if ref == "commission":
        require(4 <= len(basis.strip()) <= 120 and basis in state["commission"],
                "请引用本任务已披露委托内的连续原句（4 至 120 字）。")
        require(effect in ACCESS, "委托判断仅用于必要通路或物品传递窗。")
        require(owner in {"analyst", "topology"}, "请交 Analyst 或 Topology 判断通行需求。")
    else:
        source = reference(state, ref)
        require(owner in source["read_by"], "请本人先用 read_evidence 核查对应 K 编号。")
        require(not basis, "知识引用只需 K 编号。")
        fact = current_fact(source)
        require(source["read_by"][owner] == fingerprint(fact), "释义已变，请重新核查。")
        require(effect in fact["effects"] or effect == "note" and status != "adopt",
                "来源不支持该检查项。无法采纳时用 note 登记拒用或待核。")
        item["fact_digest"] = fingerprint(fact)
        if status == "adopt":
            item["check"] = fact["interpretation"]
    require(target in rooms or not target and status != "adopt", "需绑定现行房表里的房间 ID。")
    if effect == "required_access":
        require(not peer and actor and actor in rooms.get(target, {}).get("access", []),
                "通行主体必须有目标房间权限，若缺权限请先退修房表。")
    elif effect == "service_window":
        require(peer in rooms and peer != target and not actor, "传递窗需不同的两个房间，不得登记通行主体。")
    else:
        require(not actor and not peer, "该检查不需要 actor 和 peer。")
    key = ("ref", "effect", "target", "peer", "actor")
    for other in existing:
        if other is previous or other["owner"] != owner:
            continue
        if all(other[k] == item[k] for k in key):
            raise Denied(f'已有同项决定，请用 replaces={other["id"]} 修订。')
    return item


def merge_decision(state, role, row):
    """Keep only the latest decision per number. Previous versions survive in checkpoints."""
    saved = list(state.get("decisions", []))
    old = next((r for r in saved if r["id"] == row["id"]), None)
    if row.get("owner") != role or old and old["owner"] != role:
        raise ValueError("role_cannot_publish")
    if old:
        saved[saved.index(old)] = row
    else:
        saved.append(row)
    if saved == state.get("decisions"):
        return {}
    changes = dict(decisions=saved, review=None)

    def obligations(rows):
        return {(v["target"], v["peer"], v["actor"], v["effect"], v["brief_digest"])
                for v in rows if v["status"] == "adopt" and v["effect"] in ACCESS}

    if obligations(saved) != obligations(state.get("decisions", [])):
        changes.update(topology=None, candidate=None)
    return changes
