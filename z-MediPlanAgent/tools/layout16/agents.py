"""Opt-in V2 role registry. The approved floor ledger is immutable during design."""

from dataclasses import replace
from functools import partial

from core.runtime import Runtime
from core.tools import ToolError, object_schema
from tools.layout10.agents import BASE, OBJECT, current
from tools.layout10.agents_design import PRE
from tools.layout12.agents import artifact, many
from tools.layout12.review import audit
from tools.layout14.agents import MILESTONES, organization
from tools.layout14.check import inspect
from tools.layout14.paths import clearance_paths
from tools.layout15.agents import bundle as previous
from tools.layout_geometry.audit import fingerprint

from .analyst import program
from .generate import search
from .review import examine, frozen
from .topology import FORMS, organize

CHOICES = many({"enum": list(FORMS)}, 1, len(FORMS))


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
    cases = {f: organize(approved["case"], f) for f in choice["forms"]}
    if len(cases) != len(choice["forms"]):
        raise ToolError("comparison", "构思不可重复。")
    return choice | {"options": cases}


def explore(args, read):
    sources, _, approved, org = current(read, *PRE)
    if not args["stitched"]:
        raise ToolError("partitions", "stitched 须为 true。")
    plans, cases, trials, comparisons = [], [], [], []
    for f in org["forms"]:
        result = search(approved["case"], org["options"][f])
        trials.append(
            {"form": f, "issues": result["issues"], "trials": result["trials"], "available": result["ok"]}
        )
        if not result["ok"]:
            continue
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
        "method": {"cases": cases, "trials": trials, "mode": "joint", "stitched": True},
    }


def reassess(approved, case, plan, org):
    errors = frozen(approved, case, org)
    if plan["project"] != case["project"] or plan["params"]["form"] != org["form"]:
        errors.append("changed:project_or_form")
    report = audit(case, plan)
    measured = inspect(case, plan, report)
    errors += report["issues"] + measured["issues"]
    if not measured["ok"] or not report["ok"] or measured["metrics"].get("grid_mode") != "joint":
        errors.append("unchecked_geometry")
    metrics = {"layout": report["metrics"], "grid": measured["metrics"]}
    if not errors:
        paths = clearance_paths(plan, report)
        if not paths["ok"]:
            errors += paths["issues"] or ["unchecked_paths"]
        else:
            data = examine({"plan": plan, "case": case, "organization": org, "clearance": paths})
            errors += data["issues"]
            metrics["hospital"] = data
            metrics["entries"] = paths["entries"]
    return sorted(set(errors)), metrics, report["feedback"]


def assess(args, read):
    sources, _, approved, org, study, chosen = current(read, *PRE, "study", "selection")
    i = chosen["candidate"] - 1
    p, c = study["plans"][i], study["method"]["cases"][i]
    if fingerprint(p) != chosen["digest"]:
        raise ToolError("selection", "选案发生变化。")
    errors, metrics, feedback = reassess(approved["case"], c, p, org["options"][chosen["summary"]["form"]])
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


def context(store, state):
    entries = store.describe(["project", *MILESTONES])
    data = {"request": entries["project"][1], "revisions": {k: v[0] for k, v in entries.items()}}
    for key in MILESTONES:
        revision, item, stale = entries[key]
        if not revision:
            continue
        if key == "review":
            data["previous_review" if stale else key] = {
                k: item[k] for k in ("verdict", "return_to", "issues", "decision")
            }
            data["warnings"] = item["metrics"].get("hospital", {}).get("warnings", [])
        elif stale:
            data[key] = "stale"
        elif key == "program":
            data[key] = {k: item["case"][k] for k in ("brief", "vertical", "allocation", "centres")}
        elif key == "study":
            data[key] = item["comparison"]
            data["trials"] = item["method"]["trials"]
        else:
            data[key] = item
    return data


def bundle(model, store):
    base = previous(model, store)
    tools = dict(base.tools)
    for name, run, desc in [
        ("develop_program", develop, "按场地和委托编制全院分层清单及首层任务。central 取 false。"),
        (
            "organize_care",
            organize_care,
            "选择围院 ring、连桥 bridge、内候诊 twin 、折廊 court 或前翼 cross，确定分区、工作面与入口。",
        ),
        ("explore_building", explore, "按分层与分区生成，stitched 取 true，比较多主体流线和服务覆盖。"),
        ("assess_plan", assess, "重新核算分层、功能、柱网、门窗与路径，保留交叉警告，退回须列问题。"),
    ]:
        tools[name] = replace(tools[name], run=run, description=desc)
    tools["organize_care"] = replace(tools["organize_care"], parameters=object_schema(**BASE, forms=CHOICES))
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
