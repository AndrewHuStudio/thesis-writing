"""Carry architect corrections separately from the last accepted floor draft."""

import re
from copy import deepcopy

from domain.floor_draft import fingerprint
from domain.inputs import DesignError


FIELDS = {"location", "construction", "hospital_type", "floor", "entry_requirement", "functional_scope"}
CORRECTION = re.compile(r"更正|改为|改在|改成|变更为|调整为|调整到|项目位于|项目位址为")
# Explicit assignments provide the offline migration path for existing saved conversations.
LOCATION = re.compile(r"(?:城市|地点|所在地|选址|项目)(?:更正为|改为|改在|改成|位于|变更为|是|为)[：: ]*"
                      r"([一-龥]{2,12}?)(?=市|新建|改建|扩建|社区|综合医院|，|。|、|$)")


def declared_changes(message):
    if not CORRECTION.search(message) or re.search(r"假设|假如|如果|是否|[？?]", message):
        return {}
    match = LOCATION.search(message)
    values = {"location": match[1]} if match else {}
    if match and (work := re.search(r"新建|改扩建|改建|扩建", message[match.end():])):
        values["construction"] = work[0]
    for key, label in (("entry_requirement", "入口"), ("functional_scope", "(?:功能范围|服务范围)")):
        if value := re.search(label + r"(?:改为|改成|调整为|更正为)([^，。；]{1,100})", message):
            values[key] = value[1]
    return values


def fact_record(prior, updates, message):
    prior = prior or {}
    if not isinstance(prior, dict) or not isinstance(prior.get("items", {}), dict):
        raise DesignError("项目条件记录格式无效。")
    items = deepcopy(prior.get("items") or {})
    if any(k not in FIELDS or not isinstance(row, dict) or not isinstance(row.get("value"), str) for k, row in items.items()):
        raise DesignError("已保存的项目条件缺少有效字段或取值。")
    history = list(prior.get("superseded") or [])
    for key, value in updates.items():
        if key not in FIELDS or not isinstance(value, str) or not 0 < len(value) <= 100 or value not in message:
            raise DesignError("项目更正必须引用建筑师本轮明确提供的值。")
        previous = items.get(key)
        if previous and previous["value"] == value:
            continue
        if previous:
            history.append(dict(previous, field=key, status="superseded"))
        items[key] = dict(value=value, source=message, status="confirmed")
    return dict(items=items, superseded=history[-24:], version=fingerprint(items))


def active_values(state):
    record = state.get("_task") or state.get("project_task") or state.get("task_state") or {}
    values = {k: row["value"] for k, row in (record.get("project_facts") or {}).get("items", {}).items()}
    if not record.get("project_facts") and not state.get("design_result"):
        values.update(declared_changes(state.get("message") or ""))
    return values


def unapplied(state):
    floor = state.get("floor") or {}
    return bool(floor and any(floor["project"].get(k) != v for k, v in active_values(state).items()))
