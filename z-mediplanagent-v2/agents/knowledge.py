"""Shared professional tools. Full documents and record IDs never enter model messages."""
from typing import Annotated, Literal

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from infrastructure.data import Denied, encode, fingerprint
from services import knowledge_index, knowledge_facts
from services.decisions import current_fact, decision, reference


def _reply(data):
    return encode(data).decode()


@tool(response_format="content_and_artifact")
def find_evidence(state: Annotated[dict, InjectedState], query: str,
                  kind: Literal["clause", "room", "drawing", "table", "section", "page_context"] | None = None):
    """按业务关键词、条号、表号或房间编码查询本地结构库。可用空格组合短词，可指定资料类型。
    返回 K 编号与页码。hint 是已核释义提示，仍须本人用 read_evidence 核查。
    标注部分相关时，原组合未命中，不能推断满足所有条件。未命中不代表无规定。"""
    try:
        found = knowledge_index.search(query, kind=kind, for_agent=True)
    except Denied as exc:
        if str(exc) == "ambiguous_reference":
            return "条号或来源不唯一，请加资料类别或主题词重新查询。", None
        if str(exc) == "invalid_query":
            return "请使用 1 到 120 字的业务短词或单个条号。", None
        return "结构库不可用或版本未通过校验，暂不能引用。", None
    if not found:
        return "未命中。可拆为单个业务短词分别查询，或核对资料类型与编号。", None
    refs = list(state.get("references", []))
    by_id = {r["id"]: r for r in refs}
    hits = []
    for item in found:
        fact = knowledge_facts.interpret(item)
        if item["id"] not in by_id:
            row = dict(ref=f"K{len(refs)+1}", id=item["id"], pages=item["pages"],
                       version=item["version"], read_by={}, kind=fact["kind"])
            refs.append(row)
            by_id[item["id"]] = row
        hit = {k: by_id[item["id"]][k] for k in ("ref", "kind", "pages")}
        if item.get("partial_match"):
            hit["match"] = "仅部分关键词相关，原组合未命中"
        if fact["kind"] in ("clause", "specialized"):
            hit["hint"] = fact["interpretation"]
        hits.append(hit)
    return _reply(hits), {"references": refs}


@tool(response_format="content_and_artifact")
def read_evidence(state: Annotated[dict, InjectedState], ref: str):
    """按 K 编号回读本地整条及跨页依据。只返回审阅过的检查提示和可选效果，原文留在本机。"""
    try:
        source = reference(state, ref)
        fact = current_fact(source)
    except Denied:
        return "未找到当前有效依据，先定位对应 K 编号或核对来源版本。", None
    updated = source | {"read_by": source["read_by"] | {state["role"]: fingerprint(fact)}}
    refs = [updated if r["ref"] == ref else r for r in state["references"]]
    return _reply(dict(ref=ref, pages=source["pages"], **fact)), {"references": refs}


@tool(response_format="content_and_artifact")
def record_decision(state: Annotated[dict, InjectedState], ref: str, target: str, reason: str,
                    status: Literal["adopt", "reject", "pending"],
                    effect: Literal["low_counter", "turning_clearance", "review_item", "service_window", "required_access", "note"],
                    actor: str = "", peer: str = "", basis: str = "", replaces: str = ""):
    """按房间 ID 和依据登记决定，说明适用条件。更改本人既有决定用 replaces 填原 D 编号。
    K 编号须本人读过，只能采纳返回的效果，省略 actor、peer、basis。review_item 是逐房专业复核提示。未核或拒用可选 note，不采纳时 target 可为空串。
    Analyst、Topology 可用 ref=commission 逐字摘取委托短句到 basis，提出业务判断：
    required_access 指定 actor 必须能进入 target，service_window 要求 target 与 peer 间用传递窗，省略 actor。basis 不可加前缀或改写，解释写入 reason。
    采纳会要求下游重新检查，不能将建议解释为委托硬条件。"""
    try:
        entry = decision(state, status=status, ref=ref, target=target, actor=actor, peer=peer,
                         reason=reason, effect=effect, basis=basis, replaces=replaces)
    except Denied as exc:
        return "未登记。" + str(exc), None
    return _reply({k: entry[k] for k in ("id", "ref", "status", "effect", "target")}), {"decisions": entry}


TOOLS = [find_evidence, read_evidence, record_decision]
