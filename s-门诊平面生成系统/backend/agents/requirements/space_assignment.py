"""Ground a one-row edit in identifiers, units and the architect's decision."""

import re
import unicodedata

from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from domain.quantities import NUM, number


DIMENSIONS = {"count": (r"间|处|个", r"数量|间数|处数"), "target_net_m2": (r"平方米|平方|平米|m2|平", r"面积")}


def grounded_fields(floor, text):
    words = unicodedata.normalize("NFKC", text)
    ids = {token.casefold() for token in re.findall(r"[A-Za-z][A-Za-z0-9_-]*", words)}
    targets = [row for row in floor["spaces"] if row["id"].casefold() in ids]
    if not targets:
        targets = [row for row in floor["spaces"] if row["name"] and row["name"] in words]
    measure_fields = [field for field, (units, _) in DIMENSIONS.items()
                      if re.search(rf"(?:{NUM})\s*(?:{units})", words, re.I)]
    if not measure_fields:
        measure_fields = [field for field, (_, label) in DIMENSIONS.items() if re.search(label, words)]
    return targets, measure_fields


def space_assignment(state):
    floor = state["floor"]
    decision = state.get("answered_decision") or {}
    original = decision.get("request") or state["message"]
    words = " ".join(str(x) for x in (original, decision.get("question"), state["message"]) if x)
    targets, fields = grounded_fields(floor, words)
    scope = dict(space_ids=[row["id"] for row in targets], fields=fields)
    rows = [{k: row[k] for k in ("id", "name", "count", "target_net_m2")} for row in targets or floor["spaces"]]
    return dict(message=state["message"], original_request=original, decision=decision, assignment=scope,
                spaces=rows, input_version=fingerprint(floor))


def verify_values(inputs, row, values, operations):
    """Check proposed set values/deltas against the architect's own numeric evidence."""
    if not isinstance(operations, dict):
        raise DesignError("数量和面积的调整方式须逐项说明。")
    for field, value in values.items():
        unit = DIMENSIONS[field][0]
        numbers = []
        for statement in (inputs["message"], inputs["original_request"]):
            line = unicodedata.normalize("NFKC", statement)
            line = re.sub(re.escape(row["id"]), "", line, flags=re.I)
            numbers = re.findall(rf"({NUM})\s*(?:{unit})", line, re.I)
            if not numbers and len(values) == 1:
                plain = re.findall(NUM, line)
                if len(plain) == 1:
                    numbers = plain
            if numbers:
                break
        if not numbers:
            raise DesignError("请明确本次修改的数值或增减量，现有草稿已保留。")
        amount = number(numbers[-1])
        expected = {"set": amount, "add": row[field] + amount, "subtract": row[field] - amount}
        operation = operations.get(field, "set")
        if not isinstance(operation, str) or operation not in expected or value != expected[operation]:
            raise DesignError("专业回复的数值与委托或已选选项不符，请重新核对。")
