"""Track competing sources across revisions. A human can resolve a particular field."""

from copy import deepcopy

from domain.inputs import DesignError
from domain.topology_input import FIELDS


def evidence_state(data, delta, previous, resolutions):
    before = previous["input"] if previous else {}
    provenance = deepcopy(previous.get("sources", {})) if previous else {}
    disputes = {d["field"]: deepcopy(d) for d in previous.get("disputes", [])} if previous else {}
    history = []
    meta = data.get("provenance", {})
    for field in meta:
        if field not in FIELDS - {"provenance"} or not isinstance(meta[field], dict):
            raise DesignError("provenance 字段应对应输入字段并给出来源记录。")
        rec = meta[field]
        if not isinstance(rec.get("source"), str) or not rec["source"].strip():
            raise DesignError("来源记录需要 source。")
        confidence = rec.get("confidence")
        if confidence is not None and (type(confidence) not in (int, float) or not 0 <= confidence <= 1):
            raise DesignError("来源可信度需在 0–1 之间。")
    for field in sorted(FIELDS - {"provenance"}):
        if field in disputes and field not in delta:
            continue
        if field not in data and field not in delta:
            continue
        prior = provenance.get(field)
        new_source = meta.get(field) or (prior if field not in delta else None) or dict(
            source={"cases": "案例资料", "site": "场地输入", "brief": "需求输入"}.get(field, "用户输入"))
        changed = field in before and data.get(field) != before[field]
        if changed:
            history.append(dict(field=field, previous_source=prior, current_source=new_source))
        if changed and prior and new_source["source"] != prior["source"]:
            disputes[field] = dict(field=field, previous=before[field], proposed=data.get(field),
                                   previous_source=prior, proposed_source=new_source)
            data[field] = deepcopy(before[field])
        elif field in data:
            provenance[field] = new_source
        else:
            provenance.pop(field, None)
    if not isinstance(resolutions, dict):
        raise DesignError("resolve 需要字段选择对象。")
    for field, choice in resolutions.items():
        if field not in disputes or choice not in ("previous", "proposed"):
            raise DesignError("只能确认当前存在来源分歧的字段。")
        d = disputes.pop(field)
        if d[choice] is None:
            data.pop(field, None)
            provenance.pop(field, None)
        else:
            data[field] = deepcopy(d[choice])
            provenance[field] = d[choice + "_source"]
            data.setdefault("provenance", {})[field] = provenance[field]
        history.append(dict(field=field, chosen=choice))
    return provenance, list(disputes.values()), history
