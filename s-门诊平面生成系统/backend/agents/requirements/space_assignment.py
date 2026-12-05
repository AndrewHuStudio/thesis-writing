"""Ground a one-row edit in identifiers, units and the architect's decision."""

import re
import unicodedata

from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from domain.quantities import NUM, number


DIMENSIONS = {"count": (r"间|处|个", r"数量|间数|处数"), "target_net_m2": (r"平方米|平方|平米|m2|平", r"面积")}
SINGULAR_REFERENCE = re.compile(r"(?:刚才|刚刚|前面|上次|前述|上述)?(?:提到|说过|选中|选的)?的?"
                                r"(?:它|(?:这|那|该|同一)(?:一)?(?:个|间|处|项|个空间|个房间|间房)?"
                                r"(?:空间|房间)?)")


class UnresolvedValue(DesignError):
    """The architect's words leave more than one possible numeric edit."""


def current_reference(message, reference):
    if not isinstance(reference, str) or reference not in message or not SINGULAR_REFERENCE.fullmatch(reference):
        return False
    coordinated = r"(?:和|与|以及|连同|、)\s*(?:另外?|其他|其余|这|那)"
    return not re.search(rf"它们|(?:这|那)[两几](?:个|间|处)|{coordinated}", message)


def grounded_fields(floor, text):
    words = unicodedata.normalize("NFKC", text)
    ids = {token.casefold() for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", words)}
    targets = [row for row in floor["spaces"] if row["id"].casefold() in ids]
    if not targets:
        targets = [row for row in floor["spaces"] if row["name"] and row["name"] in words]
    words = re.sub(r"(?:这|那|每)一(?:间|处|个)", "", words)
    measure_fields = [field for field, (units, _) in DIMENSIONS.items()
                      if re.search(rf"(?:{NUM})\s*(?:{units})", words, re.I)]
    if not measure_fields:
        measure_fields = [field for field, (_, label) in DIMENSIONS.items() if re.search(label, words)]
    return targets, measure_fields


def single_row_scope(request):
    assignment = request.get("assignment") or {}
    current = request.get("current_draft")
    if not current or assignment.get("routes"):
        return None
    original = (request.get("answered_decision") or {}).get("request") or ""
    effect = (request.get("answered_decision") or {}).get("option_effect") or ""
    words = " ".join((original, request["message"], effect))
    rows, fields = grounded_fields(current, words)
    ids = {token.casefold() for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", words)}
    if len(rows) == 1 and fields and (rows[0]["id"].casefold() in ids or assignment.get("space_ids") == [rows[0]["id"]]):
        return dict(space_ids=[rows[0]["id"]], fields=fields)
    return None


def space_assignment(state):
    floor = state["floor"]
    decision = state.get("answered_decision") or {}
    original = decision.get("request") or state["message"]
    words = " ".join(str(x) for x in (original, decision.get("question"), state["message"], decision.get("option_effect")) if x)
    targets, fields = grounded_fields(floor, words)
    scope = dict(space_ids=[row["id"] for row in targets], fields=fields)
    version = fingerprint(floor)
    task = state.get("_task") or state.get("task_state") or {}
    focus = task.get("focus") or {}
    candidate = None
    if not targets and isinstance(focus, dict) and focus.get("floor_version") == version:
        candidate = next((row for row in floor["spaces"] if row["id"] == focus.get("space_id")), None)
    rows = [{k: row[k] for k in ("id", "name", "count", "target_net_m2")} for row in targets or floor["spaces"]]
    return dict(message=state["message"], original_request=original, decision=decision, assignment=scope,
                spaces=rows, input_version=version, current_focus=focus if candidate else None)


def verify_values(inputs, row, values, operations):
    """Check proposed set values/deltas against the architect's own numeric evidence."""
    if not isinstance(operations, dict):
        raise DesignError("数量和面积的调整方式须逐项说明。")
    for field, value in values.items():
        unit = DIMENSIONS[field][0]
        matches = []
        selected = (inputs.get("decision") or {}).get("option_effect")
        for statement in (selected, inputs["message"], inputs["original_request"]):
            if not statement:
                continue
            line = unicodedata.normalize("NFKC", statement)
            line = re.sub(re.escape(row["id"]), "", line, flags=re.I)
            if re.search(rf"(?:{NUM})\s*(?:{unit})?\s*(?:或(?:者)?|还是|至多|到)\s*(?:{NUM})", line, re.I):
                if not re.search(r"(?:从|由|原来|原有)", line):
                    raise UnresolvedValue("请确定一个目标数值，草稿保留原值。")
            if re.search(r"(?:增减|加或减|加减)\s*$", re.split(NUM, line, maxsplit=1)[0]):
                raise UnresolvedValue("需要增加还是减少？草稿保留原值。")
            matches = list(re.finditer(rf"({NUM})\s*(?:{unit})", line, re.I))
            if not matches and len(values) == 1 and (
                    re.search(DIMENSIONS[field][1], line) or re.fullmatch(rf"\s*(?:{NUM})\s*[。！!]?", line)):
                plain = list(re.finditer(rf"({NUM})", line))
                if len(plain) == 1:
                    matches = plain
            if matches:
                break
        if not matches:
            raise UnresolvedValue("请明确本次修改的数值或增减量，现有草稿已保留。")
        match = matches[-1]
        amount = number(match[1])
        before = line[:match.start()].rstrip()
        if re.search(r"(?:[+＋]|增(?:加|设)?|加(?:上)?|多(?:设|开|留)?)\s*(?:了)?$", before):
            operation = "add"
        elif re.search(r"(?:[-−]|减(?:少|去)?|扣(?:减|除)?|少(?:设|开|留)?|撤掉)\s*(?:了)?$", before):
            operation = "subtract"
        else:
            operation = "set"
        if operation != "set" and row[field] is None:
            raise UnresolvedValue("原数量或面积待定，请给出目标数值。")
        expected = amount if operation == "set" else row[field] + (amount if operation == "add" else -amount)
        if operations.get(field, operation) != operation or value != expected:
            raise DesignError("专业回复的数值与委托或已选选项不符，请重新核对。")
