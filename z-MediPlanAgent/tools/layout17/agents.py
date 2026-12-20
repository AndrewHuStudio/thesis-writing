"""Opt-in V2 role registry. The approved floor ledger is immutable during design."""

from dataclasses import replace
from functools import partial

from core.runtime import Runtime
from core.tools import ToolError, object_schema
from tools.layout10.agents import BASE, OBJECT, current
from tools.layout10.agents_design import PRE
from tools.layout12.agents import artifact, many
from tools.layout14.agents import organization
from tools.layout15.agents import bundle as previous
from tools.layout16.agents import context
from tools.layout16.agents import reassess as compact_reassess
from tools.layout_geometry.audit import fingerprint

from .design import design
from .generate import check
from .topology import intent, program

CHOICES = many({"type": "string", "pattern": "^[0-9]{1,4}$"}, 1, 6)


def develop(args, read):
    sources, raw = current(read, "project")
    if args["central"]:
        raise ToolError("commission", "首层需求应分区服务，central 须为 false。")
    try:
        case = program(raw)
    except (ValueError, KeyError) as exc:
        raise ToolError("commission", str(exc)) from exc
    return {"sources": sources, "decision": args["decision"], "case": case, "central": False}


def organize_care(args, read):
    choice = organization(args, read)
    _, _, approved = current(read, *PRE[:2])
    cases = {f: intent(approved["case"], args["weights"]) for f in choice["forms"]}
    if len(cases) != len(choice["forms"]):
        raise ToolError("comparison", "构思不可重复。")
    return choice | {"options": cases}


def explore(args, read):
    sources, _, approved, org = current(read, *PRE)
    if not args["stitched"]:
        raise ToolError("partitions", "stitched 须为 true。")
    plans, cases, trials, comparisons = [], [], [], []
    resolved = []
    keys = org["forms"]
    selected, attempts = design(
        approved["case"],
        org["options"][keys[0]],
        count=len(keys),
        seed=sum((i + 1) * int(x) for i, x in enumerate(keys)),
        samples=len(keys) + 1,
        limit=4 * len(keys) + 2,
    )
    trials.append({"forms": keys, "trials": attempts, "available": len(selected)})
    for f, result in zip(keys, selected):
        resolved.append(result["organization"])
        plans.append(result["plan"])
        cases.append(result["case"])
        v = result["review"]
        comparisons.append(
            dict(
                candidate=len(plans),
                form=f,
                ok=True,
                issues=[],
                warnings=v["warnings"],
                **{
                    k: v["metrics"][k]
                    for k in (
                        "ground",
                        "clinics",
                        "staff_wait",
                        "waste_public",
                        "outpatient_m",
                        "repeat_fraction",
                        "service_max_m",
                        "area_m2",
                    )
                },
            )
        )
    return {
        "sources": sources,
        "decision": args["decision"],
        "plans": plans,
        "comparison": comparisons,
        "method": {"cases": cases, "resolved": resolved, "trials": trials, "mode": "joint", "stitched": True},
    }


def reassess(approved, case, plan, org):
    if approved["compact"]:
        return compact_reassess(approved, case, plan, org)
    result = check(approved, case, org, plan)
    metrics = {"layout": result["report"]["metrics"], "grid": result["check"]["metrics"]}
    if "review" in result:
        metrics["hospital"] = result["review"]
        metrics["entries"] = result["clearance"]["entries"]
    return sorted(set(result["issues"])), metrics, result["report"]["feedback"]


def assess(args, read):
    sources, _, approved, _org, study, chosen = current(read, *PRE, "study", "selection")
    i = chosen["candidate"] - 1
    p, c = study["plans"][i], study["method"]["cases"][i]
    if fingerprint(p) != chosen["digest"]:
        raise ToolError("selection", "选案发生变化。")
    errors, metrics, feedback = reassess(approved["case"], c, p, study["method"]["resolved"][i])
    geometry = fingerprint([p[k] for k in ("rooms", "doors", "grid", "furniture", "windows")])
    prior = read(["review"])["review"][1]
    if prior and prior["verdict"] == "revise" and prior["geometry"] == geometry:
        errors.append("unchanged_geometry")
    accept = args["verdict"] == "accept"
    errors.extend(args["concerns"])
    if accept != (args["return_to"] == "none") or accept == bool(errors):
        raise ToolError("review", f"请核查退回对象与未解决问题 {errors[:5]}")
    return {
        "sources": sources,
        "decision": args["decision"],
        "verdict": args["verdict"],
        "return_to": args["return_to"],
        "selected": chosen["digest"],
        "geometry": geometry,
        "metrics": metrics,
        "feedback": feedback,
        "issues": errors,
    }


def bundle(model, store):
    base = previous(model, store)
    tools = dict(base.tools)
    for name, run, desc in [
        ("develop_program", develop, "按场地和委托编制全院分层清单及首层任务。central 取 false。"),
        (
            "organize_care",
            organize_care,
            "forms 填入候选编号，联合决定种子。weights 设临近、紧凑、入口、分支、庭院偏好，1 为中性。",
        ),
        ("explore_building", explore, "按分层与分区生成，stitched 取 true，比较多主体流线和服务覆盖。"),
        ("assess_plan", assess, "重新核算分层、功能、柱网、门窗与路径，保留交叉警告，退回须列问题。"),
    ]:
        tools[name] = replace(tools[name], run=run, description=desc)
    tools["organize_care"] = replace(
        tools["organize_care"],
        parameters=object_schema(
            **BASE,
            forms=CHOICES,
            weights=object_schema(
                **{
                    k: {"type": "number", "minimum": 0.1, "maximum": 4.0}
                    for k in ("proximity", "concentration", "edge", "branch", "garden")
                }
            ),
        ),
    )
    specs = base.artifacts | {"organization": artifact(["project", "program"], forms=CHOICES, options=OBJECT)}
    roles = [
        replace(r, description=tools[r.tools[0]].description) if r.tools else r for r in base.agents.values()
    ]
    standards = {
        k: v for k, v in base.completion_standards.items() if k not in {"conversation", "read_state"}
    }
    return Runtime(
        model,
        store,
        roles,
        tools.values(),
        load_prompt=base.load_prompt,
        artifacts=specs,
        completion_standards=standards,
        task_context=partial(context, store),
    )
