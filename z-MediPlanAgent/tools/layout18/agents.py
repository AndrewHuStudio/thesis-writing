"""Opt-in research assembly. Share screened predictions through versioned Topology outputs."""

from dataclasses import replace
from functools import partial

from core.runtime import Runtime
from mediplan import load_prompt, ROLE_STEP_BUDGETS
from core.tools import ToolError
from tools.layout10.agents import current
from tools.layout10.agents_design import PRE, select
from tools.layout_geometry.audit import fingerprint
from tools.layout16.agents import context
from tools.layout17.agents import bundle as previous, organize_care

from .design import explore, proposals


def organize(args, read):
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
    try:
        results, log = explore(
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
        decision=args["decision"],
        plans=[r["plan"] for r in results],
        comparison=comparison,
        method=dict(
            seed=seed,
            cases=[r["case"] for r in results],
            resolved=[r["organization"] for r in results],
            mode="joint",
            stitched=True,
            trials=log["trials"],
            model_checks=[r["model_check"] for r in results],
            diagnostics=[r["feedback"] for r in results],
        ),
    )


def brief_context(store, state):
    data = context(store, state)
    org = data.get("organization")
    if isinstance(org, dict):
        pred = org["options"].get("evidence")
        data["organization"] = {
            "decision": org["decision"],
            "forms": org["forms"],
            "weights": org["options"][org["forms"][0]]["weights"],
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


def bundle(model, store):
    base = previous(model, store)
    tools = dict(base.tools)
    tools["organize_care"] = replace(
        tools["organize_care"],
        run=organize,
        description="比较一至三个数字编号的方案，设临近、紧凑、入口、分支、庭院偏好。按当前任务筛选冻结的 Frequency 通行候选。",
    )
    tools["explore_building"] = replace(
        tools["explore_building"],
        run=study,
        description="stitched 为 true。依据当前建议排布并自校，比较实门、交叉、外窗与内外行程。可再次试排或返回组织阶段。",
    )
    tools["select_plan"] = replace(tools["select_plan"], run=choose)
    roles = [
        replace(r, description=tools[r.tools[0]].description) if r.tools else r
        for r in base.agents.values()
    ]
    standards = {
        k: v for k, v in base.completion_standards.items() if k not in {"conversation", "read_state"}
    }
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
