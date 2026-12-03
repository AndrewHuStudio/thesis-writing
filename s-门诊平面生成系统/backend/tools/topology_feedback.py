"""Optional interpretation of a free-text revision. Only grounded soft proposals cross this boundary."""

from domain.inputs import DesignError, pair_key
from domain.topology_input import RELATIONS
from integrations.ai import ask_json


def feedback_proposals(api, text, rooms):
    if any(word in text for word in ("必须", "禁止", "不得")):
        return []
    response = ask_json(api, """将用户的一项拓扑修改转为可审阅的关系建议。仅当给定的两个实例与修改含义均明确时，
返回完整 JSON {"proposals":[{"pair":["ID","ID"],"relation":"near","quote":"用户原话"}]}。
relation 限于 direct、forbid_direct、near、adjacent、via_corridor、separate。不能改面积或替用户决定歧义。
无法完整表达本条修改时返回空数组。""",
                        dict(feedback=text, rooms=[[r["id"], r["name"]] for r in rooms]))
    edits = []
    known = {r["id"] for r in rooms if r["id"] in text or r["name"] in text
             and sum(n["name"] == r["name"] for n in rooms) == 1}
    items = response.get("proposals")
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        return []
    for item in items:
        if not isinstance(item, dict):
            return []
        pair, relation, quote = (item.get(k) for k in ("pair", "relation", "quote"))
        if (not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(x, str) or x not in known for x in pair)
                or pair[0] == pair[1] or relation not in RELATIONS - {"unknown"} or
                not isinstance(quote, str) or not quote.strip() or quote not in text):
            return []
        pair = list(pair_key(*pair))
        edits.append(dict(op="upsert", field="rules", id="model-feedback-" + "-".join(pair),
                          value=dict(pair=pair, relation=relation, priority="soft",
                                     source=f"模型语义建议 · {api[2]} · {quote}")))
    return edits
