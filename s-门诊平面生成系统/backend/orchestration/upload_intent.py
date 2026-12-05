"""Authorize replacing an active design separately from reading an attachment."""

import re

from orchestration.planning_scope import HOLD, QUERY, advice_only_reply


def upload_intent(state):
    relation = state["attachment_relation"]
    mode = state.get("upload_mode")
    if mode in {"replace", "reanalyze", "reference"}:
        return mode
    text = state.get("message") or ""
    if advice_only_reply(state) and mode is None:
        return "reference"
    for clause in re.split("[，,。；;]", text):
        if HOLD.search(clause) or QUERY.search(clause) or re.search(r"[？?]|能否|是否|可否", clause):
            continue
        if re.search(r"(?:替换|覆盖|取代)(?:当前|现有|原有|原来|旧|这个|上一版)*(?:项目|草稿|任务书|设计)", clause):
            return "replace"
        if re.search(r"(?:重新|再次|重做)(?:分析|解读|解析)", clause):
            return "reanalyze"
    if re.search(r"(?:别|不要|暂不)(?:解析|解读|读|分析)(?:这份|这个)?附件", text):
        return "skip"
    if relation in {"same", "unverified"} or re.search(r"(?:只|仅)(?:作|用作)?参考|对照|对比|保留(?:原|现有|当前)稿", text):
        return "reference"
    from agents.requirements.brief_intake import pristine_import
    return "import" if relation == "first" or pristine_import(state) else "undecided"
