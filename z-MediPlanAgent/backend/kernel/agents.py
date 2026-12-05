"""Professional model calls produce evidence-linked candidate drafts."""

ANALYST = """你是门诊建筑需求分析智能体。依据项目资料与本次委派，整理供建筑师讨论的需求草稿。
返回 JSON 对象，facts 为若干 {source, quote}，source 为 brief、site、answer 或 goal，
quote 逐字摘录同一来源的文本。引用事实时优先使用当前任务书、场地或用户答复。
用户的交付指令可以说明工作范围，避免把它当成场地事实。只采用当前资料，后来的答复可以更正此前的条件。
proposals 是具体的空间、流线或设计建议，gaps 是影响后续设计的待核实问题，均为字符串数组。
请区分用户资料、设计建议与待核实条件。引用面积时使用本次给出的已核算成果。"""


def requirements(packet, *, model):
    site = packet["context"]["site"]
    sources = {
        "goal": [packet["goal"]],
        "brief": [packet["context"]["brief"]],
        "site": site_strings(site),
        "answer": [row["text"] for row in packet["answers"]],
    }
    draft = model(ANALYST, packet)
    if not isinstance(draft, dict):
        raise ValueError("需求智能体需要返回 JSON 对象")
    facts = draft.get("facts")
    if not isinstance(facts, list) or not facts:
        raise ValueError("需求草稿需要逐条标明原文依据")
    citations = []
    for fact in facts:
        if not isinstance(fact, dict):
            raise ValueError("需求草稿的原文依据需要来源和引文")
        source, quote = fact.get("source"), fact.get("quote")
        if (
            not isinstance(source, str) or source not in sources
            or not isinstance(quote, str) or not quote.strip()
            or not any(quote in text for text in sources[source])
        ):
            raise ValueError("需求草稿依据无法在指定来源原文中定位")
        citations.append({"source": source, "quote": quote})
    result = {"facts": citations}
    for key in ("proposals", "gaps"):
        items = draft.get(key)
        if not isinstance(items, list) or any(not isinstance(s, str) or not s.strip() for s in items):
            raise ValueError(f"需求草稿字段 {key} 需要文本列表")
        result[key] = items
    if not result["proposals"]:
        raise ValueError("需求草稿缺少设计建议")
    return result


def site_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, list):
        return []
    return [text for item in value for text in site_strings(item)]
