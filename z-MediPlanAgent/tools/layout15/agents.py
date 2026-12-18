"""Optional V2 role tools. Keep Core and the production registry unchanged."""

from dataclasses import replace

from core.runtime import Runtime
from core.tools import Tool, ToolError, object_schema
from tools.layout10.agents import BASE, current
from tools.layout10.agents_design import PRE
from tools.layout12.agents import artifact, many
from tools.layout14.agents import brief_issues, organization
from tools.layout14.agents import bundle as previous

from .generate import generate
from .measure import assess
from .program import prepare

CHOICES = many({"enum": ["fold", "bay", "court", "cross", "linked"]}, 1, 5)


def program(args, read):
    sources, raw = current(read, "project")
    if args["central"]:
        raise ToolError("commission", "按实际规模分配服务点，central 须为 false。")
    try:
        case = prepare(raw)
    except (ValueError, KeyError) as exc:
        raise ToolError("commission", str(exc)) from exc
    case["centres"] = [
        {"group": s["group"], "waiting": s["key"]} for s in case["schedule"] if s["kind"] == "hall"
    ]
    return {"sources": sources, "decision": args["decision"], "case": case, "central": False}


def explore(args, read):
    sources, raw, approved, org = current(read, *PRE)
    if not args["stitched"]:
        raise ToolError("partitions", "本版按共享边界联合分房，stitched 须为 true。")
    trials, plans, cases, comparisons = [], [], [], []
    for form in org["forms"]:
        result = generate(raw, form=form)
        trial = {"form": form, "issues": result["issues"], "trials": result["trials"], "available": False}
        trials.append(trial)
        if not result["ok"]:
            continue
        case, plan = result["case"], result["plan"]
        # Physical locations belong to the design. The approved service assignment is immutable.
        case["placements"] = case["centres"]
        case["centres"] = [
            {"group": s["group"], "waiting": s["key"]} for s in case["schedule"] if s["kind"] == "hall"
        ]
        if errors := brief_issues(approved["case"], case):
            trial["issues"] = errors
            continue
        trial["available"] = True
        plans.append(plan)
        cases.append(case)
        measured = assess(plan) | result["report"]["metrics"]
        comparisons.append(
            dict(
                candidate=len(plans),
                form=form,
                ok=True,
                issues=[],
                **{
                    k: measured[k]
                    for k in (
                        "full_m",
                        "staff_wait",
                        "waste_public",
                        "categories",
                        "distinct_consult",
                        "ratio",
                        "lobby_long",
                    )
                },
                straight_m=measured["straight"]["m"],
                drift=result["drift"],
            )
        )
    return {
        "sources": sources,
        "decision": args["decision"],
        "plans": plans,
        "comparison": comparisons,
        "method": {"trials": trials, "cases": cases, "mode": "joint", "stitched": True},
    }


def bundle(model, store):
    base = previous(model, store)
    tools = dict(base.tools)
    tools["develop_program"] = replace(
        tools["develop_program"],
        run=program,
        description="按科室需求、设备和标注分布编制功能清单。central 取 false。",
    )
    tools["organize_care"] = Tool(
        "organize_care",
        "选择 fold 前置候诊、bay 内置候诊、cross 交错、court 围院、linked 连续后场。按任务比较。",
        object_schema(**BASE, forms=CHOICES),
        organization,
        publishes="organization",
    )
    tools["explore_building"] = replace(
        tools["explore_building"],
        run=explore,
        description="联合分配开间、进深和柱网。stitched 取 true。比较面积、厅街、医护穿越与患者全程。",
    )
    specs = base.artifacts | {"organization": artifact(["project", "program"], forms=CHOICES)}
    standards = {
        k: v for k, v in base.completion_standards.items() if k not in {"conversation", "read_state"}
    }
    roles = [
        replace(r, description=tools[r.tools[0]].description) if r.tools else r for r in base.agents.values()
    ]
    return Runtime(
        model,
        store,
        roles,
        tools.values(),
        load_prompt=base.load_prompt,
        artifacts=specs,
        completion_standards=standards,
        task_context=base.task_context,
    )
