"""Opt-in research assembly. Share screened predictions through versioned Topology outputs."""

from dataclasses import replace
from functools import partial

from jsonschema import ValidationError

from core.completion import CompletionCheck
from core.runtime import Runtime
from mediplan import load_prompt, ROLE_STEP_BUDGETS
from core.tools import ToolError
from tools.layout10.agents import current
from tools.layout10.agents_design import PRE, select
from tools.layout_geometry.audit import fingerprint
from tools.layout16.agents import context
from tools.layout17.agents import assess, bundle as previous, organize_care
from tools.reviewer import scene
from tools.reviewer.changes import indoor_stats, requests

from .design import explore, proposals
from .revisions import organize_revision, recheck, refine


def organize(args, read):
    if args.get("repair_review"):
        return organize_revision(args, read)
    base = organize_care(args, read)
    _, _, program = current(read, *PRE[:2])
    c = program["case"]
    if not c["compact"]:
        try:
            base["options"]["evidence"] = proposals(c, "full")
        except (KeyError, ValueError, OSError) as error:
            raise ToolError("prediction", str(error)) from error
    return base


def choose(args, read):
    result = select(args, read)
    prior = read(["review"])["review"][1]
    if prior and prior["verdict"] == "revise":
        study = read(["study"])["study"][1]
        plan = study["plans"][result["candidate"] - 1]
        signature = fingerprint([plan[k] for k in ("rooms", "doors", "grid", "furniture", "windows")])
        if signature == prior["geometry"]:
            raise ToolError("unchanged_geometry", "实体与上一轮退回方案相同。换案、重新试排或返回组织阶段。")
    return result


def study(args, read):
    sources, _, program, organization = current(read, *PRE)
    if not args["stitched"]:
        raise ToolError("joint", "本研究接口仅支持联合分割。")
    forms = organization["forms"]
    c = program["case"]
    options = organization["options"]
    if not c["compact"] and not options.get("evidence"):
        raise ToolError("prediction", "当前组织缺少模型回执，请返回 Topology 核对。")
    revision, previous_review = read(["review"])["review"]
    seed = sum((j + 1) * int(t) for j, t in enumerate(forms))
    if previous_review and previous_review["verdict"] == "revise":
        seed += 31 * revision
    if options.get("repair"):
        results, log = refine(read, sources, c, options, forms[0])
        seed = results[0]["plan"]["params"]["seed"]
    else:
        results, log = search(c, options, forms, seed)
    return package(sources, args["decision"], forms, results, seed, log)


def search(c, options, forms, seed):
    try:
        return explore(
            c,
            weights=options[forms[0]]["weights"],
            prediction=options.get("evidence"),
            count=len(forms),
            seed=seed,
            budget=6,
            limit=min(10, 2 * len(forms) + 2),
        )
    except ValueError as exc:
        raise ToolError("study", str(exc)) from exc


def package(sources, decision, forms, results, seed, log):
    comparison = []
    for i, r in enumerate(results):
        f = r["facts"]
        comparison.append(
            dict(
                candidate=i + 1,
                form=forms[i],
                ok=True,
                issues=[],
                warnings=r["review"]["warnings"],
                outpatient_m=f["walks_m"],
                main_approach_m=f["main_approach_m"],
                clinics=f["clinic_count"],
                area_m2=f["area_m2"],
                windows=r["exposure"]["by_use"]["consultation"]["window"],
                **r["objectives"]
            )
        )
    return dict(
        sources=sources,
        decision=decision,
        plans=[r["plan"] for r in results],
        comparison=comparison,
        method=dict(
            seed=seed,
            cases=[r["case"] for r in results],
            resolved=[r["organization"] for r in results],
            mode="joint",
            stitched=True,
            trials=log["trials"],
            **{k: log[k] for k in ("repair", "edits") if k in log},
            model_checks=[r["model_check"] for r in results],
            diagnostics=[r["feedback"] for r in results],
        ),
    )


def review_selection(args, read):
    result = assess(args, read)
    metrics = result["metrics"]
    if not metrics.get("hospital", {}).get("ok"):
        return result
    versions, _, program, _, study, chosen = current(read, *PRE, "study", "selection")
    i = chosen["candidate"] - 1
    plan = study["plans"][i]
    if versions != result["sources"] or fingerprint(plan) != result["selected"]:
        raise ToolError("stale_source", "选案已变更，请重新审查。")
    method = study["method"]
    try:
        metrics["scene"] = scene(
            program["case"], method["cases"][i], plan, method["resolved"][i], metrics,
            candidate=i + 1, sources=versions,
        )
        metrics["requests"] = requests(metrics["scene"])
        metrics["indoor"] = indoor_stats(metrics["scene"])
        if method.get("repair"):
            metrics["recheck"] = recheck(read, method["repair"], plan, metrics["scene"])
            if metrics["recheck"]["open"] and result["verdict"] == "accept":
                raise ToolError("remaining", "改案仍有穿候诊或洁污接触，请退回复核。")
    except ToolError:
        raise
    except ValidationError as exc:
        raise ToolError("review_geometry", f"审查几何未满足契约，位置 {exc.json_path}") from exc
    except (KeyError, ValueError) as exc:
        raise ToolError("review_geometry", str(exc)) from exc
    return result


def brief_context(store, state):
    data = context(store, state)
    if "review" in data:
        rev, review = store.read(["review"])["review"]
        if rev == data["revisions"]["review"]:
            data["review"]["requests"] = [
                dict(owner=q["suggested_agent"], code=q["code"], targets=q["evidence"]["targets"],
                     spaces=q["evidence"]["roomIds"], routes=q["evidence"]["routeIds"],
                     request=q["evidence"]["request"])
                for q in review["metrics"].get("requests", [])
            ]
    org = data.get("organization")
    if isinstance(org, dict):
        pred = org["options"].get("evidence")
        data["organization"] = {
            "decision": org["decision"],
            "forms": org["forms"],
            "weights": org["options"][org["forms"][0]]["weights"],
            "repair": org["options"].get("repair"),
            "advisory": (
                None
                if not pred
                else {
                    "version": pred["global"]["version"],
                    "links": pred["links"],
                    "blocked": len(pred["global"]["blocked"]),
                }
            ),
        }
    if "trials" in data:
        data["trials"] = [
            {k: t[k] for k in ("index", "ok", "issues", "objectives", "decision") if k in t}
            for t in data["trials"]
        ]
    return data


def review_completion(check, context):
    """Keep the inherited blocking verdict and add route-specific specialist feedback."""
    completed = check(context)
    if completed.reason or not completed.result or not completed.result.get("feedback"):
        return completed
    result = completed.result
    revision, review = context.read(["review"])["review"]
    ref = {"key": "review", "revision": revision}
    if ref not in result["verified"]:
        return CompletionCheck("审查回执已过期，请按当前选案复核。")
    rows = [
        q | {"artifact_refs": [*q["artifact_refs"], ref]}
        for q in review["metrics"].get("requests", [])
    ]
    return replace(completed, result=result | {"feedback": [*result["feedback"], *rows]})


def bundle(model, store):
    base = previous(model, store)
    tools = dict(base.tools)
    params = tools["organize_care"].parameters
    tools["organize_care"] = replace(
        tools["organize_care"],
        parameters=params | {"properties": params["properties"] | {
            "repair_review": {"type": "integer", "minimum": 1}
        }},
        run=organize,
        description="设构思和组织偏好。定向改案时沿用 forms 和 weights，另填 repair_review 为本轮退回版本，按证据组织接入廊和洁污端点。",
    )
    tools["explore_building"] = replace(
        tools["explore_building"],
        run=study,
        description="stitched 为 true。依据当前建议排布并自校，比较实门、交叉、外窗与内外行程。可再次试排或返回组织阶段。",
    )
    tools["select_plan"] = replace(tools["select_plan"], run=choose)
    tools["assess_plan"] = replace(
        tools["assess_plan"], run=review_selection,
        description="复核当前选案、柱网与流线，按空间定位问题并在 review.metrics.scene 保存米制几何。退回须说明责任与问题。",
    )
    roles = [
        replace(r, description=tools[r.tools[0]].description) if r.tools else r
        for r in base.agents.values()
    ]
    standards = {
        k: v for k, v in base.completion_standards.items() if k not in {"conversation", "read_state"}
    }
    key = base.agents["reviewer"].delegated_task_type
    standards[key] = replace(standards[key], check=partial(review_completion, standards[key].check))
    common = load_prompt("layout18")
    return Runtime(
        model,
        store,
        roles,
        tools.values(),
        load_prompt=lambda name: common,
        agent_step_budgets=ROLE_STEP_BUDGETS,
        artifacts=base.artifacts,
        completion_standards=standards,
        task_context=partial(brief_context, store),
    )
