"""Validate the coordinator's handoff to the architect."""

from uuid import uuid4

from domain.inputs import DesignError


REQUEST_DECISION = "request_decision"
BLOCKABLE = {"propose", "revise", "propose_floor", "revise_floor", "start_topology", "revise_topology",
             "confirm_topology", "generate_plan", "generate_concept"}


def decision_text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise DesignError("待决问题缺少有效的说明或选项。")
    return value.strip()


def decision_details(value):
    if isinstance(value, dict) and "items" in value:
        items = value["items"]
        if not isinstance(items, list) or not 2 <= len(items) <= 4:
            raise DesignError("待决列表需要二至四个可独立回答的问题。")
        rows = [_decision_item(item) for item in items]
        if len({row["question"] for row in rows}) != len(rows):
            raise DesignError("待决列表的问题不能重复。")
        return {"items": rows}
    return _decision_item(value)


def _decision_item(value, *, allow_clarification=False):
    action = value.get("blocked_action") if isinstance(value, dict) else None
    if not isinstance(action, str) or action not in BLOCKABLE:
        raise DesignError("待决问题必须关联一个支持的设计步骤。")
    options = value.get("options")
    if allow_clarification and value.get("clarification") is True and options == [] and action in {"propose_floor", "revise_floor"}:
        return dict(question=decision_text(value.get("question"), 120), reason=decision_text(value.get("reason"), 180),
                    blocked_action=action, options=[], clarification=True)
    if not isinstance(options, list) or not 2 <= len(options) <= 3:
        raise DesignError("待决问题须提供二至三个选项。")
    if any(not isinstance(option, dict) for option in options):
        raise DesignError("待决问题选项格式异常。")
    choices = [dict(id=str(index), label=decision_text(option.get("label"), 60),
                    effect=decision_text(option.get("effect"), 110))
               for index, option in enumerate(options, 1)]
    if len({item["label"] for item in choices}) != len(choices):
        raise DesignError("待决问题须提供互不相同的选项。")
    return dict(question=decision_text(value.get("question"), 120),
                reason=decision_text(value.get("reason"), 180),
                blocked_action=action, options=choices)


def create_decision(value, message):
    return dict(id=uuid4().hex, request=(message or "").strip() or None, **decision_details(value))


def floor_clarification(action, question, request, answer):
    context = request or ""
    if answer:
        context = f"{context[:1500]}\n建筑师已明确：{answer['text'][:450]}"
    item = dict(question=question[:120], reason="补充这一项后继续更新首层需求草稿。",
                blocked_action=action, options=[], clarification=True)
    return dict(id=uuid4().hex, request=context.strip() or None, **_decision_item(item, allow_clarification=True))


def decision_input(source):
    pending, answer = source.get("pending_decision"), source.get("decision_answer")
    if pending is None and answer is None:
        return None, None
    if source.get("decision_cards") is not True or not isinstance(pending, dict):
        raise DesignError("当前会话没有这条待决问题。")
    identifier = pending.get("id")
    if not isinstance(identifier, str) or len(identifier) != 32 or any(ch not in "0123456789abcdef" for ch in identifier):
        raise DesignError("待决问题编号无效。")
    original = pending.get("request")
    if original is not None:
        original = decision_text(original, 2000)
    pending = dict(id=identifier, request=original, **_decision_item(pending, allow_clarification=True))
    if answer is None:
        return pending, None
    if (not isinstance(answer, dict) or answer.get("id") != identifier or
            source.get("selection_only") or source.get("upload")):
        raise DesignError("该答复与当前待决问题不匹配，请从卡片重新提交。")
    option_id, custom = answer.get("option_id"), answer.get("text")
    if option_id is None:
        text = decision_text(custom, 2000)
    else:
        choice = next((row for row in pending["options"] if row["id"] == option_id), None)
        if choice is None or custom is not None:
            raise DesignError("答复必须选择卡片中的一项，或提交一条补充说明。")
        text = choice["label"]
    answer = dict(id=identifier, text=text)
    if option_id is not None:
        answer.update(option_id=option_id, option_effect=choice["effect"])
    return pending, answer
