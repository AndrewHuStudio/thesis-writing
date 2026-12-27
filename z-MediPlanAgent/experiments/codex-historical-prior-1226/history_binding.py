"""Commission integration only. Uses the existing Store, tools, receipts and revision checks."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from functools import partial

from agents.layer_design import Runtime
from core.tools import Tool, ToolError, SHORT_TEXT, object_schema
from tools.access_policy import digest
from tools.group_brief import BRIEF, ORG, STUDY, NAME, POS, current, seq

from history_service import QUERY, permitted

NAME_HISTORY = "consult_history"
REVIEW = object_schema(id=NAME, metric=NAME, entities=seq(NAME, 1, 24),
                       action={"enum": ["prefer", "reject", "defer"]},
                       reason=SHORT_TEXT, proposal=SHORT_TEXT)


def citations(requests, evidence, role, task_id, binding, entities):
    """Only actual, same-task successful reads are eligible. No hand-written H or borrowed P IDs."""
    facts = {}
    for event in evidence:
        if (event["agent"] != role or event["task_id"] != task_id or event["tool"] != NAME_HISTORY
                or not event["receipt"]["ok"]):
            continue
        result = event["receipt"]["data"]
        if result["binding"] == binding:
            facts.update({f["evidence"]: f for f in result["records"]})
    decisions = []
    seen = set()
    for row in requests:
        fact = facts.get(row["id"])
        if not fact or fact["status"] != "available" or row["metric"] not in fact["metrics"]:
            raise ToolError("history_citation", "Cite a returned current H identifier and available metric")
        if not set(row["entities"]) <= entities or not row["entities"]:
            raise ToolError("history_entity", "Cite specific current task entities")
        key = (row["id"], row["metric"], tuple(sorted(row["entities"])))
        if key in seen:
            raise ToolError("history_duplicate", "One disposition per evidence, metric and entity set")
        seen.add(key)
        metric = fact["metrics"][row["metric"]]
        decisions.append(dict(**row, binding=binding, query=fact["query"], archive=fact["archive"],
                              basis=fact["basis"], sources=metric["sources"], statistic=metric,
                              advisory_only=True))
    return decisions


def context(read, role, revision, archive, arm):
    if role == "topology":
        b = current(read, BRIEF, revision)
        org = None
    elif role == "layout":
        org = current(read, ORG, revision)["intent"]
        b = current(read, BRIEF)
    else:
        raise ToolError("permission_denied", "Historical evidence belongs to Topology and Layout")
    contract = b["problem"]["source_contract"]
    if org and org["contract"] != contract["source_contract_sha256"]:
        raise ToolError("history_contract", "Organization does not reference this commission")
    rooms, groups, gates = contract["rooms"], contract["groups"], contract["entrances"]
    identity = dict(archive=archive.version, exclusions=sorted(archive.excluded), arm=arm, role=role,
                    contract=contract["source_contract_sha256"], site=digest(contract["site"]),
                    revision=revision, organization=org["binding"] if org else None)
    entities = set(rooms) | set(groups) | set(gates)
    task = dict(rooms=len(rooms), inventory=dict(Counter(r["kind"] for r in rooms.values())),
                group_counts={k: len(v) for k, v in groups.items()},
                gate_roles={k: v["role"] for k, v in gates.items()}, required_contacts=len(contract["required"]),
                journeys_supplied=len(contract["journeys"]), buildable_m2=round(contract["buildable_area"], 2))
    if org:
        entities.update(org["nodes"])
        task["intent"] = dict(groups=org["groups"], public_links=org["public_links"],
                              gate_nodes={k: v["node"] for k, v in org["gates"].items()},
                              clinical_routes=org.get("clinical_routes", []))
    return digest(identity), task, entities


def consult(args, *, read, role, archive, arm):
    binding, task, _ = context(read, role, args["revision"], archive, arm)
    records = [archive.search(q, arm=arm) for q in args["queries"]]
    return dict(binding=binding, role=role, revision=args["revision"], task=task, records=records,
                boundary="本案面积只来自场地和委托。历史几何无量纲，不能设硬约束或替代模型预测。")


def scope_id(archive, arm):
    return digest([arm, archive.version, sorted(archive.excluded)])


def shape_advice(decisions, rooms):
    """Optional projection to the parallel experiment's type-only input. Never broaden a request."""
    selected = {}
    parts = {"min": 0, "q1": 1, "median": 2, "q3": 3, "max": 4}
    for row in decisions:
        reference = row.get("aspect_reference")
        if reference is None:
            continue
        query = row["query"]
        if (row["action"] != "prefer" or row["metric"] != "aspect" or query["topic"] != "space"
                or reference not in parts):
            raise ToolError("history_aspect", "Choose a statistic only for a preferred room aspect")
        for key in row["entities"]:
            if key not in rooms or rooms[key]["kind"] != query["label"] or key in selected:
                raise ToolError("history_aspect", "Need unique room IDs matching the exact queried use")
            selected[key] = dict(evidence=row["id"], reference=reference, use=query["label"],
                                 aspect=row["statistic"]["source_quantiles"][parts[reference]])
    compatible, limited = {}, []
    for use in sorted({x["use"] for x in selected.values()}):
        ids = {k for k, r in rooms.items() if r["kind"] == use}
        if not ids <= selected.keys() or len({selected[k]["aspect"] for k in ids}) != 1:
            limited.append(use)
        else:
            compatible[use] = dict(aspect=selected[min(ids)]["aspect"])
    return dict(rooms=selected, limited=limited, consumer=dict(types=compatible), applied=False)


def publish(args, read, *, original, role, evidence, task_id, archive, arm):
    revision = args["brief_revision" if role == "topology" else "organization_revision"]
    binding, _, entities = context(read, role, revision, archive, arm)
    decisions = citations(args.get("history_review", []), evidence, role, task_id, binding, entities)
    advice = None
    if role == "layout" and any(row.get("aspect_reference") for row in decisions):
        advice = shape_advice(decisions, current(read, BRIEF)["problem"]["source_contract"]["rooms"])
    # Do not pass advisory decisions into a clinical/geometry compiler, mutate intent or loosen checks.
    result = original({k: v for k, v in args.items() if k != "history_review"}, read)
    if decisions:
        result["history_review"] = decisions
        result["history_scope"] = scope_id(archive, arm)
    if role == "layout" and decisions:
        result["history_feedback"] = dict(to="topology", organization_revision=revision,
            blockers=[err for report in result["report"] for err in report["errors"]],
            decisions=[{k: row[k] for k in ("id", "action", "entities", "reason", "proposal")}
                       for row in decisions])
        if advice:
            result["shape_advice"] = advice
            result["history_feedback"]["unrepresentable_type_scope"] = advice["limited"]
    return result


def evidence_context(summary, role, store, history):
    """Use existing artifact references only when the feedback is fresh."""
    if not history or history[1] == "A":
        return summary
    stamp = scope_id(*history)
    if role in ("topology", "layout"):
        n, o, stale = store.describe([ORG])[ORG]
        s, study, expired = store.describe([STUDY])[STUDY]
        if role == "layout" and o and not stale and o.get("history_review") and o.get("history_scope") == stamp:
            summary["organization_evidence"] = [
                {k: row[k] for k in ("id", "action", "metric", "entities", "reason", "proposal")}
                for row in o["history_review"]]
        if role == "topology" and n and not stale and s and not expired and study.get("history_scope") == stamp:
            info = study.get("history_feedback", {})
            if info.get("organization_revision") == n:
                summary["layout_feedback"] = dict(study_revision=s, **info)
    return summary


class CommissionHistory(Runtime):
    """Application-level scoping after existing permissions, no change to Core or model transport."""
    def __init__(self, *args, history, **kwargs):
        self.archive, self.arm = history
        super().__init__(*args, **kwargs)

    def scoped_tools(self, state, available):
        scope = super().scoped_tools(state, available)
        role = state["agent"]
        if NAME_HISTORY not in scope:
            return scope
        common = dict(role=role, archive=self.archive, arm=self.arm)
        query = scope[NAME_HISTORY]
        key = "brief_revision" if role == "topology" else "organization_revision"
        schema = deepcopy(query.parameters)
        schema["properties"]["revision"]["const"] = state["completion_scope"][key]
        scope[NAME_HISTORY] = replace(query, parameters=schema, run=partial(consult, read=self.store.read, **common))
        for name, tool in list(scope.items()):
            if tool.publishes in (ORG, STUDY):
                params = deepcopy(tool.parameters)
                review = deepcopy(REVIEW)
                if role == "layout" and self.arm in ("C","D"):
                    review["properties"]["aspect_reference"] = {
                        "enum": ["min","q1","median","q3","max"],
                        "description": "可不选。仅限明确选择 space 的 aspect 柔性参考。逐一列出同用途房号，"
                                       "不扩大适用范围，不承诺几何实现。"}
                params["properties"]["history_review"] = seq(review, 0, 8)
                scope[name] = replace(tool, parameters=params, run=partial(
                    publish, original=tool.run, evidence=state.get("evidence", ()), task_id=state["task_id"], **common))
        return scope


def scoped_only(_):
    raise ToolError("history_context", "Use through a current role assignment")


def register_history(grants, history):
    if not history:
        return ()
    _, arm = history
    topics = permitted(arm)
    if not topics:
        return ()
    query = deepcopy(QUERY)
    query["properties"]["topic"] = {"enum": list(topics)}
    description = ("按当前委托查历史柔性证据。revision 取委托角色对应的任务书或组织版本。"
                   "label 指用途、入口类型或单位来源，contains 只用于组团成员。可自选样本类别和室数区间。"
                   + " ".join(f"{k} {v[1]}" for k, v in topics.items()))
    tool = Tool(NAME_HISTORY, description, object_schema(revision=POS, queries=seq(query, 1, 3)),
                scoped_only, observation=True)
    if arm == "C":
        tool = replace(tool, description=description + " 本组仅几何，unit_shape 只接受 svg 且不按成员筛选。")
    for role in (("layout",) if arm == "C" else ("topology", "layout")):
        grants[role].append(tool)
    return (tool,)
