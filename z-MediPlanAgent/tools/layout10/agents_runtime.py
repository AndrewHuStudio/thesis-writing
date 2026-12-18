"""Opt-in V2 role bundle. Core decides delegation, publication, retries and invalidation."""

from dataclasses import replace
from functools import partial

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.completion import CompletionCheck, CompletionStandard
from core.feedback import issue_id
from core.runtime import Runtime
from core.tools import ToolError, object_schema
from mediplan import load_prompt

from .agents import ARTIFACTS, ORGANIZE, PROGRAM, current

MILESTONES = {
    "program": ("analyst", PROGRAM.name),
    "organization": ("topology", ORGANIZE.name),
    "study": ("layout", "explore_building"),
    "selection": ("layout", "select_plan"),
    "review": ("reviewer", "assess_plan"),
}


def check(keys, context, *, deliver=False, specialist=False, amendment=False):
    try:
        versions, _project, *records = current(context.read, "project", *keys)
    except ToolError as error:
        return CompletionCheck(str(error))
    refs = []
    needed = keys[-1:] if specialist else keys[2:] if amendment else keys
    for key in needed:
        role, name = MILESTONES[key]
        if amendment and key == "study":
            name = (
                "exchange_rooms"
                if records[keys.index(key)]["method"].get("action") == "exchange"
                else "amend_opening"
            )
        ref = {"key": key, "revision": versions[key]}
        receipt = next(
            (
                r
                for r in context.evidence
                if r["agent"] == role
                and r["tool"] == name
                and r.get("artifact") == ref
                and r["receipt"]["ok"]
            ),
            None,
        )
        if receipt is None:
            return CompletionCheck(f"Need {role} execution evidence for current {key} via {name}")
        refs.append(ref)
    result = {"verified": refs}
    if keys[-1] == "review":
        review = records[-1]
        result.update(verdict=review["verdict"], issues=review["issues"])
        if review["verdict"] != "accept" or review["issues"]:
            if deliver:
                return CompletionCheck(
                    "Review rejected this selection. Revise and recheck or report blocked."
                )
            result["feedback"] = [
                {
                    "issue_id": issue_id("selection", "review", review["issues"]),
                    "source_agent": "reviewer",
                    "artifact_refs": refs[-2:],
                    "affected_entities": review["issues"][:6],
                    "affected_count": len(review["issues"]),
                    "severity": "blocking",
                    "suggested_agent": review["return_to"],
                    "status": "open",
                    "evidence": {"tool": name, "call_id": receipt["call_id"], "check": review["decision"]},
                }
            ]
    return CompletionCheck(result=result)


def grouped(schedule):
    rows = {}
    for room in schedule:
        key = tuple(room[k] for k in ("name", "kind", "count", "area"))
        rows.setdefault(key, []).append(room["group"])
    return [["|".join(groups), *k] for k, groups in rows.items()]


def summary(store, keys, order, state):
    values = store.describe(["project", *keys])
    case = values["project"][1]
    site = case["project"]["layout_site"]
    result = {
        "request": case["request"],
        "client_schedule": "schedule" in case,
        "envelope_m": site["buildable_areas"][0]["polygon"]["exterior"],
        "entrances": {a["id"]: a["point"] for a in site["entrance_anchors"]},
        "revisions": {key: ver for key, (ver, _, _) in values.items()},
    }
    if order:
        result.update(change=order["request"], parent=order["parent"])
    if "schedule" in case and state["agent"] == "analyst":
        result.update(client_rows=grouped(case["schedule"]))
    for key, (version, value, stale) in values.items():
        if not version or key == "project":
            continue
        if stale:
            result[key] = "stale"
        elif key == "program":
            result[key] = {"rooms": value["rooms"], "halls": value["halls"], "net_m2": value["net_m2"]}
            if state["agent"] in ("analyst", "topology", "reviewer"):
                result[key]["rows"] = grouped(value["schedule"])
        elif key == "study":
            result[key] = value["comparison"][:5]
            result["method"] = {k: v for k, v in value["method"].items() if k != "journal"}
            if not value["comparison"]:
                journal = value["method"].get("journal", {})
                result["attempts"] = {k: v for k, v in journal.items() if k != "attempts"}
                result["rejections"] = [v.get("rejected") for v in journal.get("attempts", [])[:3]]
        else:
            result[key] = value
    return result


def standard(description, fn):
    return CompletionStandard(description, object_schema(), fn)


def bundle(model, store, *, pilot=False, order=None, role_limit=14):
    roles = [
        (ANALYST, "负责功能策划和数量、面积核算", (PROGRAM,), "program"),
        (TOPOLOGY, "决定组团关系、硬邻接与空间组织策略，可根据实测调整", (ORGANIZE,), "organization"),
    ]
    if not pilot:
        from .agents_design import (
            ASSESS,
            EXPLORE,
            SELECT,
            amendment_tool,
            exchange_tool,
        )

        build = (EXPLORE,)
        if order:
            roles = []
            build = (amendment_tool(order), exchange_tool(order))

        roles.extend(
            [
                (LAYOUT, "几何探索，实测比较，选择或修订建筑方案", (*build, SELECT), "selection"),
                (REVIEWER, "独立核对委托、当前方案实测和风险，决定通过或发回", (ASSESS,), "review"),
            ]
        )
    keys = tuple(MILESTONES)[:2] if pilot else tuple(MILESTONES)
    read = ("project", *keys)
    entry = replace(
        LEAD,
        tools=(),
        write_keys=(),
        read_keys=read,
        prompt="layout10_lead",
        delegates=tuple(spec.name for spec, *_ in roles),
    )
    agents, tools, standards = [entry], [], {}
    for spec, description, allowed, key in roles:
        name = "layout10_" + spec.name
        agents.append(
            replace(
                spec,
                tools=tuple(t.name for t in allowed),
                parallel_tools=(),
                read_keys=read,
                prompt=name,
                description=description,
                delegated_task_type=name,
            )
        )
        tools.extend(allowed)
        chain = keys[: keys.index(key) + 1]
        standards[name] = standard(
            f"完成职责，发布当前有效的 {key}，核对回执后 finish。",
            partial(check, chain, specialist=True, amendment=bool(order)),
        )
    standards["commission"] = standard(
        "只需形成有效功能策划和组织方案，不进入几何设计。"
        if pilot
        else "保留已确认任务书和组织方案，需新的局部修订、选案、复验通过回执方可交付。"
        if order
        else "须有当前有效的功能任务书、组织决策、实测候选、选案和审查通过回执，方可交付。",
        partial(check, keys, deliver=not pilot, amendment=bool(order)),
    )

    def instructions(role):
        return load_prompt(role) + "\n\n" + load_prompt_shared()

    return Runtime(
        model,
        store,
        agents,
        tools,
        load_prompt=instructions,
        artifacts={k: ARTIFACTS[k] for k in keys},
        completion_standards=standards,
        max_steps=role_limit,
        task_context=partial(summary, store, keys, order),
    )


def load_prompt_shared():
    from mediplan import PROMPTS

    return (PROMPTS / "layout10_shared.md").read_text("utf8")
