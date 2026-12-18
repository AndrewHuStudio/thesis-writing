"""Attach Layout11 tools to V2. Delivery still depends on current specialist receipts."""

from dataclasses import replace
from functools import partial

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.runtime import Runtime
from mediplan import PROMPTS, load_prompt
from tools.layout10.agents import ARTIFACTS, PROGRAM
from tools.layout10.agents_design import ASSESS
from tools.layout10.agents_runtime import (
    MILESTONES,
    check,
    standard,
    summary,
)

from .agents import ORGANIZATION, ORGANIZE
from .agents_design import EXPLORE, SELECT


def table(rows, trials):
    # Exclude other plan metadata. Keep identifiers next to all quantities the model compares.
    fields = (
        "rooms",
        "net_m2",
        "clinics",
        "direct_wait",
        "same_wait",
        "patient_m",
        "patient_max_m",
        "staff_m",
        "staff_wait",
        "approach_m",
        "delivery_m",
        "shared_staff_corridors",
        "clean_soiled_corridors",
        "traffic_share",
        "cycles",
        "design_cost",
    )
    result = {f"I{item['choice']}": [] for item in trials}
    for item in rows:
        row = {key: item[key] for key in ("reference", "structure", "n_issues", "measured")}
        row.update({k: item["metrics"][k] for k in fields})
        result[f"I{item['choice']}"].append(row)
    return result


def context(store, state):
    result = summary(store, tuple(MILESTONES), None, state)
    case = store.read(["project"])["project"][1]
    project = case["project"]
    result.update(
        required=case.get("required", []),
        fixed=[{"kind": p["kind"], "polygon": p["polygon"]} for p in project.get("fixed_objects", ())],
        axes=project["layout_site"].get("frame"),
        buildable=[p["polygon"] for p in project["layout_site"]["buildable_areas"]],
    )
    for field in ("envelope_m", "attempts", "rejections"):
        result.pop(field, None)
    rows = result.get("study")
    if isinstance(rows, list):
        if len(rows) >= 5:
            # The baseline summary shows only the first five. Expose all alternatives here.
            version, study = store.read(["study"])["study"]
            if version == result["revisions"]["study"]:
                rows = study["comparison"]
        result["study"] = table(rows, result["method"]["trials"])
    return result


def bundle(model, store, *, role_limit=14):
    """Versioned research commission. No generic writes and no parallel publication."""
    roles = [
        (ANALYST, "功能策划和面积核算", (PROGRAM,), "program"),
        (TOPOLOGY, "场地构思、组团关系和公共空间，依据反馈调整", (ORGANIZE,), "organization"),
        (LAYOUT, "选择探索范围、实测几何与选案", (EXPLORE, SELECT), "selection"),
        (REVIEWER, "独立复查，说明偏好与实测的差距，决定通过或发回", (ASSESS,), "review"),
    ]
    keys = tuple(MILESTONES)
    read = ("project", *keys)
    lead = replace(
        LEAD,
        tools=(),
        read_keys=read,
        write_keys=(),
        prompt="layout10_lead",
        delegates=tuple(spec.name for spec, *_ in roles),
    )
    agents, tools, standards = [lead], [], {}
    for spec, purpose, granted, output in roles:
        name = "layout11_" + spec.name
        agents.append(
            replace(
                spec,
                tools=tuple(t.name for t in granted),
                parallel_tools=(),
                read_keys=read,
                prompt=name if spec in (TOPOLOGY, LAYOUT) else "layout10_" + spec.name,
                description=purpose,
                delegated_task_type=name,
            )
        )
        tools.extend(granted)
        standards[name] = standard(
            f"发布当前有效的 {output}，核对回执后 finish。",
            partial(check, keys[: keys.index(output) + 1], specialist=True),
        )
    standards["commission"] = standard(
        "需功能策划、组织构思、几何探索、选案及审查通过的当期回执。",
        partial(check, keys, deliver=True),
    )
    shared = (PROMPTS / "layout11_shared.md").read_text("utf8")
    return Runtime(
        model,
        store,
        agents,
        tools,
        load_prompt=lambda name: load_prompt(name) + "\n\n" + shared,
        artifacts={key: ORGANIZATION if key == "organization" else ARTIFACTS[key] for key in keys},
        completion_standards=standards,
        max_steps=role_limit,
        task_context=partial(context, store),
    )
