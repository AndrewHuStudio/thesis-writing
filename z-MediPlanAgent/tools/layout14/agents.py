"""Optional V2 Layout14 tools for already quantified commissions. No changes to the default graph."""

from copy import deepcopy
from dataclasses import replace
from functools import partial

from agents.analyst import ANALYST
from agents.layout import LAYOUT
from agents.lead import LEAD
from agents.reviewer import REVIEWER
from agents.topology import TOPOLOGY
from core.runtime import Runtime
from core.tools import Tool, ToolError, object_schema
from mediplan import PROMPTS, load_prompt
from tools.layout10.agents import BASE, OBJECT, current
from tools.layout10.agents_design import PRE
from tools.layout10.agents_runtime import MILESTONES, check, grouped, standard
from tools.layout12.agents import artifact, many
from tools.layout12.agents_design import (
    ASSESS,
    REVIEW_SPEC,
    SELECT,
    SELECTION_SPEC,
    STUDY_SPEC,
)
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

from .check import inspect
from .city import FORMS
from .framework import prepare

CHOICES = many({"enum": list(FORMS)}, 1, len(FORMS))
ORG_SPEC = artifact(["project", "program"], forms=CHOICES)
BRIEF_FIELDS = ("departments", "floors", "pharmacy", "lab", "imaging", "centres", "project")
REPORT_FIELDS = ("rooms", "patient_m", "full_m", "staff_wait", "staff_m", "clean_soiled_overlap_m")


def program(args, read):
    sources, request = current(read, "project")
    try:
        case = prepare(request, central=args["central"])
    except (ValueError, KeyError) as exc:
        raise ToolError("commission", str(exc)) from exc
    return {"sources": sources, "decision": args["decision"], "case": case, "central": args["central"]}


def organization(args, read):
    sources, client, _ = current(read, *PRE[:2])
    if len(set(args["forms"])) < client.get("requested_intents", 1):
        raise ToolError("comparison", "所选构思数量少于委托要求。")
    return {"sources": sources, "decision": args["decision"], "forms": args["forms"]}


def brief_issues(approved, adjusted):
    errors = ["changed:" + k for k in BRIEF_FIELDS if approved.get(k) != adjusted.get(k)]
    old, new = approved["schedule"], adjusted["schedule"]
    if len(old) != len(new):
        return errors + ["changed:row_count"]
    for before, after in zip(old, new, strict=True):
        target = after["area"]
        if before | {"area": target} != after:
            errors.append("changed:row:" + before["key"])
        low, high = (before.get(k, before["area"]) for k in ("min_area", "max_area"))
        if not low <= target <= high or (not before.get("adjustable") and target != before["area"]):
            errors.append("changed:area:" + before["key"])
    return errors


def explore(args, read):
    from .generate import generate

    # Failed geometry can be selected for diagnosis. A missing plan cannot be selected at all.
    sources, request, approved, org = current(read, *PRE)
    trials, plans, schedules, comparisons = [], [], [], []
    for i, form in enumerate(org["forms"], 1):
        result = generate(
            deepcopy(request), form=form, mode="joint", stitched=args["stitched"], central=approved["central"]
        )
        valid = result["ok"] and result["plan"] is not None and not result["issues"]
        trial = {
            "choice": i,
            "form": form,
            "issues": result["issues"],
            "trials": result["trials"],
            "available": bool(valid),
        }
        trials.append(trial)
        if result["plan"] is None:
            continue
        adjusted, plan = result["case"], result["plan"]
        if errors := brief_issues(approved["case"], adjusted):
            trial.update(issues=errors, available=False, rejected=plan)
            continue
        report, metrics = result["report"]["metrics"], result["check"]["metrics"]
        plans.append(plan)
        schedules.append(adjusted)
        comparisons.append(
            {
                "candidate": len(plans),
                "choice": i,
                "form": form,
                "ok": bool(valid),
                "issues": trial["issues"][:6],
                **{key: report.get(key) for key in REPORT_FIELDS},
                **{key: metrics.get(key) for key in ("columns", "column_loss_m2", "grid_mode", "warnings")},
            }
        )
    return {
        "sources": sources,
        "decision": args["decision"],
        "plans": plans,
        "comparison": comparisons,
        "method": {"trials": trials, "cases": schedules, "stitched": args["stitched"], "mode": "joint"},
    }


def reassess(approved, case, plan):
    errors = brief_issues(approved, case)
    report = audit(case, plan)
    measured = inspect(case, plan, report)
    errors.extend(report["issues"])
    errors.extend(measured["issues"])
    if not report["ok"] or not measured["ok"]:
        errors.append("review_failed")
    grid = measured["metrics"]
    if grid.get("grid_mode") != "joint" or not grid.get("columns"):
        errors.append("joint_columns_required")
    if not errors:
        from .paths import clearance_paths

        rerouted = clearance_paths(plan, report)
        if not rerouted["ok"]:
            errors.extend(rerouted["issues"] or ["unverified_column_paths"])
        # Keep the original comparison intact. Publish the recomputed polylines alongside it.
        grid["rerouted"] = rerouted
    return sorted(set(errors)), report, measured


def assess(args, read):
    sources, _, program_value, _, study, chosen = current(read, *PRE, "study", "selection")
    n = chosen["candidate"] - 1
    plan, case = study["plans"][n], study["method"]["cases"][n]
    if fingerprint(plan) != chosen["digest"]:
        raise ToolError("changed_plan", "选案与当前实体不一致。")
    issues, report, measured = reassess(program_value["case"], case, plan)
    if not chosen["summary"]["ok"]:
        issues.append("generation_rejected")
    geometry = fingerprint([plan.get(k) for k in ("rooms", "doors", "furniture", "grid")])
    previous = read(["review"])["review"][1]
    if previous and previous["verdict"] == "revise" and previous["geometry"] == geometry:
        issues.append("unchanged_geometry_after_rejection")
    accepting = args["verdict"] == "accept"
    if accepting != (args["return_to"] == "none"):
        raise ToolError("review_owner", "退回应给出负责角色，通过时使用 none。")
    if accepting and (issues or args["concerns"]):
        raise ToolError("rework", f"当前选案仍有问题，须退回处理。{(issues + args['concerns'])[:5]}")
    if not accepting:
        issues.extend(args["concerns"])
        if not issues:
            raise ToolError("review_scope", "退回应给出具体问题和受影响对象。")
    return {
        "sources": sources,
        "decision": args["decision"],
        "verdict": args["verdict"],
        "return_to": args["return_to"],
        "selected": chosen["digest"],
        "geometry": geometry,
        "metrics": {"layout": report["metrics"], "grid": measured["metrics"]},
        "feedback": report["feedback"],
        "issues": issues,
    }


PROGRAM = Tool(
    "develop_program",
    "保留指定科室与负荷，计算首层任务书。central 为真时只设一个服务中心。",
    object_schema(**BASE, central={"type": "boolean"}),
    program,
    publishes="program",
)
ORGANIZE = Tool(
    "organize_care",
    "提出不同组织形式，逐一试算。使用给定 forms 枚举。",
    object_schema(**BASE, forms=CHOICES),
    organization,
    publishes="organization",
)
EXPLORE = Tool(
    "explore_building",
    "按全部构思执行联合柱网生成，stitched 指相邻辅助间是否共用后边界。",
    object_schema(**BASE, stitched={"type": "boolean"}),
    explore,
    publishes="study",
)
REVIEW = replace(
    ASSESS, run=assess, description="按当前成果复核任务、几何、柱网与路径，退回时说明责任角色和问题。"
)


def context(store, state):
    entries = store.describe(["project", *MILESTONES])
    request = entries["project"][1]
    data = {
        "departments": request["departments"],
        "site": request["project"],
        "revisions": {k: v[0] for k, v in entries.items()},
    }
    for key in MILESTONES:
        revision, item, stale = entries[key]
        if not revision:
            continue
        if key == "review":
            data["previous_review" if stale else "review"] = {
                k: item[k] for k in ("sources", "verdict", "issues", "return_to", "decision")
            }
        elif stale:
            data[key] = "stale"
        elif key == "program":
            case = item["case"]
            data[key] = {**case["brief"], "centres": case["centres"], "central": item["central"]}
            if state["agent"] in {"analyst", "reviewer"}:
                data[key]["rows"] = grouped(case["schedule"])
        elif key == "study":
            data[key] = item["comparison"]
            data["trials"] = [
                {k: t[k] for k in ("form", "available", "issues")} for t in item["method"]["trials"]
            ]
        else:
            data[key] = item
    return data


def bundle(model, store):
    """Same V2 role boundaries and acceptance receipts. The experiment supplies its own model."""
    roles = [
        (ANALYST, (PROGRAM,), "program"),
        (TOPOLOGY, (ORGANIZE,), "organization"),
        (LAYOUT, (EXPLORE, SELECT), "selection"),
        (REVIEWER, (REVIEW,), "review"),
    ]
    keys = tuple(MILESTONES)
    read = ("project", *keys)
    agents = [
        replace(
            LEAD,
            prompt="layout12_lead",
            tools=(),
            read_keys=read,
            write_keys=(),
            delegates=tuple(role.name for role, _, _ in roles),
        )
    ]
    tools, standards = [], {}
    for role, granted, key in roles:
        name = "layout14_" + role.name
        agents.append(
            replace(
                role,
                tools=tuple(t.name for t in granted),
                parallel_tools=(),
                write_keys=(),
                read_keys=read,
                prompt="layout12_" + role.name,
                delegated_task_type=name,
                description=granted[0].description,
            )
        )
        tools.extend(granted)
        standards[name] = standard(
            f"发布当前 {key} 并确认回执。", partial(check, keys[: keys.index(key) + 1], specialist=True)
        )
    standards["commission"] = standard(
        "需当前四个角色的成果回执和复验认可。", partial(check, keys, deliver=True)
    )
    common = (PROMPTS / "layout12_shared.md").read_text("utf8")
    return Runtime(
        model,
        store,
        agents,
        tools,
        load_prompt=lambda name: load_prompt(name) + "\n\n" + common,
        artifacts={
            "program": artifact(["project"], case=OBJECT, central={"type": "boolean"}),
            "organization": ORG_SPEC,
            "study": STUDY_SPEC,
            "selection": SELECTION_SPEC,
            "review": REVIEW_SPEC,
        },
        completion_standards=standards,
        task_context=partial(context, store),
    )
