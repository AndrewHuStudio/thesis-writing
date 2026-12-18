"""Opt-in Layout12 V2 roles. Reuse Core receipts, delegation, revisions, feedback and limits."""

from dataclasses import replace
from functools import partial

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.runtime import Runtime
from mediplan import PROMPTS, load_prompt
from tools.layout10.agents_runtime import MILESTONES, check, grouped, standard

from .agents import ORG_SPEC, ORGANIZE, PROGRAM, PROGRAM_SPEC, prediction
from .agents_design import (
    ASSESS,
    EXPLORE,
    REVIEW_SPEC,
    SELECT,
    SELECTION_SPEC,
    STUDY_SPEC,
)
from .priors import load


def context(store, state):
    entries = store.describe(["project", *MILESTONES])
    client = entries["project"][1]
    site = client["project"]["layout_site"]
    result = {
        "request": client["request"],
        "site": site,
        "obstacles": client["project"].get("fixed_objects", []),
        "fixed_schedule": "schedule" in client,
        "services": client.get("services", []),
        "requested_intents": client.get("requested_intents", 1),
        "revisions": {k: v[0] for k, v in entries.items()},
    }
    if state["agent"] == "analyst":
        if client.get("use_priors", True):
            ref = load()
            result["training"] = {
                k: {"area_ratio": v["area"], "plans": v["plans"]}
                for k, v in ref["rooms"].items()
                if k in {"consultation", "imaging", "toilet", "triage", "treatment"}
            }
        if result["fixed_schedule"]:
            result["fixed_rows"] = grouped(client["schedule"])
    for key, (version, value, stale) in entries.items():
        if not version or key == "project":
            continue
        if key == "review":
            result["previous_review" if stale else "review"] = {
                k: value[k] for k in ("sources", "verdict", "issues", "return_to", "decision")
            }
        elif stale:
            result[key] = "stale"
        elif key == "program":
            case = value["case"]
            result[key] = dict(
                **case["brief"],
                arrivals=case["project"]["layout_site"]["entrance_anchors"],
                lobby_min=case["project"]["lobby_min"],
                groups=case.get("departments", {}),
                hypothesis=value["decision"],
            )
            if state["agent"] in {"analyst", "topology", "reviewer"}:
                result[key]["rows"] = grouped(case["schedule"])
        elif key == "study":
            result[key] = value["comparison"]
            result["trials"] = value["method"]["trials"]
        else:
            result[key] = value
    return result


def bundle(model, store, *, role_limit=14):
    roles = [
        (ANALYST, "依服务量策划诊室、辅助、公共需求和出入口", (PROGRAM,), "program"),
        (TOPOLOGY, "比较功能组织和入口构思，可选调用冻结模型", (prediction(store), ORGANIZE), "organization"),
        (LAYOUT, "试算实际场地几何，研判路径及服务，选案并返工", (EXPLORE, SELECT), "selection"),
        (REVIEWER, "独立复算，定位问题、发回调整或认可当前选案", (ASSESS,), "review"),
    ]
    keys = tuple(MILESTONES)
    read = ("project", *keys)
    lead = replace(
        LEAD,
        tools=(),
        read_keys=read,
        write_keys=(),
        prompt="layout12_lead",
        delegates=tuple(spec.name for spec, *_ in roles),
    )
    agents, tools, standards = [lead], [], {}
    for spec, purpose, granted, output in roles:
        name = "layout12_" + spec.name
        agents.append(
            replace(
                spec,
                tools=tuple(t.name for t in granted),
                parallel_tools=(),
                read_keys=read,
                prompt=name,
                description=purpose,
                delegated_task_type=name,
            )
        )
        tools.extend(granted)
        standards[name] = standard(
            f"发布当前有效的 {output}，核对回执后 finish。",
            partial(check, keys[: keys.index(output) + 1], specialist=True),
        )
    standards["commission"] = standard("需当前专业回执与审查通过。", partial(check, keys, deliver=True))
    common = (PROMPTS / "layout12_shared.md").read_text("utf8")
    return Runtime(
        model,
        store,
        agents,
        tools,
        load_prompt=lambda name: load_prompt(name) + "\n\n" + common,
        artifacts={
            "program": PROGRAM_SPEC,
            "organization": ORG_SPEC,
            "study": STUDY_SPEC,
            "selection": SELECTION_SPEC,
            "review": REVIEW_SPEC,
        },
        completion_standards=standards,
        max_steps=role_limit,
        task_context=partial(context, store),
    )
