"""Use the shared LangGraph runtime and immutable evidence for professional delivery."""

from dataclasses import replace
from os import environ
from functools import partial
from core.runtime import Agent, Runtime
from core.completion import CompletionCheck, CompletionStandard, CompletionContext
from core.tools import object_schema, ToolError
from tools.group_brief import (
    PROJECT,
    BRIEF,
    ORG,
    EDIT,
    STUDY,
    FLOOR,
    ALL,
    POS,
    PROGRAM,
    ORGANIZE,
    EDIT_GROUP,
)
from tools.group_design import GENERATE, SELECT, comparison, ARTIFACTS, tools, handoff
from layout_engine.site import anchors
from agents.layout import LAYOUT


def matches(ctx, role, tool, key=None, revision=None):
    return [
        r
        for r in ctx.evidence
        if r["agent"] == role
        and r["tool"] == tool
        and r["receipt"]["ok"]
        and (not key or r.get("artifact") == dict(key=key, revision=revision))
    ]


def publication(ctx, role, tool):
    key = tool.publishes
    n, v = ctx.read([key])[key]
    if not v or not matches(ctx, role, tool.name, key, n):
        return CompletionCheck("Need current publication via " + tool.name)
    if any(v["sources"][k] != rev for k, (rev, _) in ctx.read(list(v["sources"])).items()):
        return CompletionCheck("Check current sources")
    if key == ORG and v["sources"][BRIEF] != ctx.scope["brief_revision"]:
        return CompletionCheck("Wrong brief")
    if key == EDIT and v["base"] != ctx.scope["floor_revision"]:
        return CompletionCheck("Wrong baseline")
    return CompletionCheck(result=dict(artifact=dict(key=key, revision=n), sources=v["sources"]))


def completion(ctx, lead):
    whole = (ctx.read([PROJECT]).get(PROJECT, (0, None))[1] or {}).get("whole_design")
    if whole and not lead:
        check = publication(ctx, "layout", GENERATE)
        if check.reason:
            return check
        study = ctx.read([STUDY])[STUDY][1]
        if study["sources"][ORG] != ctx.scope["organization_revision"]:
            return CompletionCheck("Wrong organization")
        if not any(not t["errors"] for t in study["trials"]):
            return CompletionCheck("No viable draft. Report conflicts or revise.")
        return check
    check = publication(ctx, "lead" if whole else "layout", SELECT)
    if check.reason:
        return check
    n, f = ctx.read([FLOOR])[FLOOR]
    d = f["delivery"]
    if ctx.scope.get("organization_revision", f["sources"][ORG]) != f["sources"][ORG]:
        return CompletionCheck("Wrong organization")
    s = d["study_revision"]
    if not matches(ctx, "layout", GENERATE.name, STUDY, s):
        return CompletionCheck("Need a current generated candidate in this task")
    if lead:
        if ctx.scope["operation"] == "revise":
            edit_rev, edit = ctx.read([EDIT])[EDIT]
            if edit and edit["base"] == n and matches(ctx, "topology", EDIT_GROUP.name, EDIT, edit_rev):
                return CompletionCheck("Pending edit has no selected floor yet")
            if not f["change"] or not matches(ctx, "topology", EDIT_GROUP.name, EDIT, f["change"]["edit"]):
                return CompletionCheck("Require a local revision and proposal in this task")
        elif f["change"]:
            return CompletionCheck("A local revision is not a new commission")
        elif not (
            matches(ctx, "analyst", PROGRAM.name, BRIEF, f["sources"][BRIEF])
            and matches(ctx, "topology", ORGANIZE.name, ORG, f["sources"][ORG])
        ):
            return CompletionCheck("New design needs current Analyst and Topology publications in this task")
    check.result.update(d)
    return check


def reviewed(ctx):
    from tools.cluster import REVIEW

    n, study = ctx.read([STUDY])[STUDY]
    if not study or n != ctx.scope["study_revision"]:
        return CompletionCheck("Need current study")
    rev, report = ctx.read([REVIEW.publishes])[REVIEW.publishes]
    if report and matches(ctx, "reviewer", REVIEW.name, REVIEW.publishes, rev):
        if report["study_revision"] == n and report["candidate"] == ctx.scope["candidate"]:
            return CompletionCheck(result=dict(artifact=dict(key=REVIEW.publishes, revision=rev)))
    return CompletionCheck("Review the requested candidate first")


def progress(store, state):
    rule = STANDARDS.get(state.get("completion_type"))
    if not rule:
        return {}
    ctx = CompletionContext(
        state["completion_scope"], tuple(state.get("evidence", ())), store.read, store.published_history
    )
    check = rule.check(ctx)
    return {"ready": not check.reason, "missing": check.reason}


def status(store, state):
    data = store.describe(ALL)

    def get(k):
        return data[k][1] if not data[k][2] else None

    p, b, o, e, f = map(get, (PROJECT, BRIEF, ORG, EDIT, FLOOR))
    role = state["agent"]
    view = dict(
        revisions={k: n for k, (n, v, s) in data.items()}, stale=[k for k, (_, _, s) in data.items() if s]
    )
    view["completion_check"] = progress(store, state)
    if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "cluster":
        from tools.traffic_sections import PARTS
        view["revisions"][PARTS] = store.read([PARTS])[PARTS][0]
        n, r, stale = store.describe(["cluster_review"])["cluster_review"]
        view["revisions"]["cluster_review"] = n
        if r and not stale:
            view["review_result"] = r
        if role == "reviewer":
            view["completion_check"] = {
                "ready": not reviewed(
                    CompletionContext(
                        state["completion_scope"],
                        tuple(state.get("evidence", ())),
                        store.read,
                        store.published_history,
                    )
                ).reason
            }
    draft = data[STUDY][1] or {}
    if draft.get("paired") and not f:
        ref = (o or {}).get("reference", {})
        view["paired_experiment"] = {
            "round": ref.get("round", 0),
            "guidance": "当前底图已在 Store 中。优先从 staff_face_options 选择能绕开候诊的第二工作门，不能把工作用房当作通道。"
            "首轮 Layout 试算一次后 finish blocked，说明效果和下一步，请 Lead 再委派 Topology。"
            "第二轮 Layout 核验后 select，允许回退。无需 read_artifact。",
        }
        if role == "lead" and draft.get("round") == 1:
            view["paired_experiment"]["feedback"] = (
                "未发布，首轮实测完成。请新委派 topology，使用 organize 和当前 brief_revision，不能用 edit 或 resume_from。然后新委派 layout 选案。"
            )
    if not p:
        return view
    if p.get("campus"):
        from tools.campus import view as campus_view

        obs = campus_view(data, role)
        if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") in ("weave","cluster") and "brief" in p:
            from tools.clinical_program import context

            obs = context(obs, data, role, cluster=environ.get("MEDIPLAN_BUILDING_EXPERIMENT")=="cluster")
            if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "cluster":
                from tools.traffic_design import context as traffic_context

                obs = traffic_context(obs, data, role, store, evidence=state.get("evidence", ()))
            if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "weave":
                from tools.weave import band_context
                obs = band_context(obs, data)
        return view | obs
    view["commission"] = p.get("commission")
    view["requirements"] = {
        k: p[k] for k in ("scale", "departments", "pharmacy", "lab", "imaging", "minimum_lobby") if k in p
    }
    source = b["problem"] if b else p
    trips = source.get("trips", [])
    view["journey_examples"] = {
        role: next(t["stops"] for t in trips if t["role"] == role)
        for role in dict.fromkeys(t["role"] for t in trips)
    }
    view["usage"] = "遵循委托行程，分流须顾及回程。" if trips else "拟定行程与面积必须有依据。"
    view["anchors"] = anchors(p)
    if role == "analyst":
        view["waiting_services"] = {
            r["service"]: r["area"] for r in source.get("rooms", {}).values() if r["kind"] == "hall"
        }
    if role == "topology":
        view["access_policy"] = (
            "secondary 强制第二面开门。工作房间默认已设医护门，取药与收费默认已经有窗口及工作门。direct 指同一服务段的额外直通门。"
        )
    view["dimensions"] = [s["polygon"]["exterior"] for s in p["layout_site"].get("buildable_areas", [])]
    if role == "lead":
        view["delegation_scope"] = (
            "analyst {operation:program} / topology {operation:organize,brief_revision:n} 或局改 {operation:edit,floor_revision:n} / layout {operation:compose,organization_revision:n}。"
        )
    view["basis"] = (
        "Project_work is authoritative. Read only missing details; submit one action at a time, finish promptly after verified publication."
    )
    if role in ("analyst", "topology", "layout"):
        rooms = b["problem"]["rooms"] if b else p.get("rooms", {})
        view["room_min_targets_m2"] = " ".join(
            f"{k}:{v['name']}({v['area']}–{v['cap']:.2f})" for k, v in rooms.items()
        )
    if b:
        view["analyst"] = [b["decision"][:450], b["sharing"][:250], b["waiting"]]
        if role == "topology" and b["prediction"]:
            view["advisory_logits"] = [
                (c["from_id"], c["to_id"], round(c["logit"], 2)) for c in b["prediction"]["candidates"][:10]
            ]
    if get(STUDY) and role in ("topology", "layout", "lead"):
        study = get(STUDY)
        if study.get("paired") and o and o.get("reference") and not f:
            from tools.draft import comparison_table

            view["paired_measures"] = comparison_table(study, o["reference"])
        if p.get("spatial") and not f and role in ("topology", "lead"):
            from tools.draft import report

            view["current_draft"] = {"from_study": data[STUDY][0], "results": report(study, p)}
            if role == "topology":
                view["draft_intent"] = study["intent"]
        if study["sources"].get(ORG) == data[ORG][0]:
            if role == "layout" and not view["completion_check"].get("ready"):
                view["candidates"] = comparison(study)
            else:
                view["trials"] = [(i + 1, t["errors"][:1]) for i, t in enumerate(study["trials"])]
    if o:
        if role == "layout" and o.get("reference") and not f:
            from tools.draft import feedback

            ref = o["reference"]
            view["approved_draft"] = {
                "from_study": ref["study"],
                "candidate": ref["candidate"],
                "before": feedback(ref["trial"]),
                "permit_restore": ref["restore"],
            }
        view["reason"] = o["decision"][:350]
        intent = f["intent"] if f else o["intent"]
        view["arrival_group"] = intent["first"]
        if state.get("completion_scope", {}).get("operation") == "edit" and f and not p.get("spatial"):
            first = intent["first"]
            view["lock"] = dict(
                replacement=next(g for g in intent["groups"] if g["name"] == first),
                dimensions=next([p["width"], p["height"]] for p in f["plan"]["parts"] if p["group"] == first),
                coordinates={
                    k: r for k, r in f["plan"]["boxes"].items() if f["plan"]["groups"].get(k) == first
                },
                direct=[d for d in intent["direct"] if f["plan"]["groups"].get(d[0]) == first],
            )
        elif role in ("topology", "layout"):
            view["intent"] = intent
            view["estimated_width_depth"] = o.get("projections")
    if e and f and e["base"] == data[FLOOR][0]:
        if role == "layout":
            view["intent"] = e["intent"]
        view["pending_edit"] = [data[EDIT][0], e["decision"][:380], e["group"]]
        if role == "layout" and get(STUDY) and get(STUDY)["edit"] == data[EDIT][0]:
            view["valid_trial_numbers"] = [
                i for i, t in enumerate(get(STUDY)["trials"], 1) if not t["errors"]
            ]
            view["selection_basis"] = "只有选中有效候选才会改变现行 floor。此时测旧版无法判断新提案。"
    if f:
        view["floor"] = {"revision": data[FLOOR][0], "choice": f["decision"], "change": f["change"]}
    if p.get("spatial"):
        from tools.spatial_design import context

        context(view, p, b, role)
    if p.get("whole_design"):
        from tools.architect import overview

        overview(view, p, b, role, get(STUDY), o or data[ORG][1])
    return view


STANDARDS = {
    "requirements": CompletionStandard(
        "Publish the sized programme with explicit sharing and seats.",
        object_schema(operation={"const": "program"}),
        lambda c: publication(c, "analyst", PROGRAM),
    ),
    "topology": CompletionStandard(
        "Publish organization or scoped alternative. Keep every required room ID.",
        {
            "oneOf": [
                object_schema(operation={"const": "organize"}, brief_revision=POS),
                object_schema(operation={"const": "edit"}, floor_revision=POS),
            ]
        },
        lambda c: publication(c, "topology", EDIT_GROUP if c.scope["operation"] == "edit" else ORGANIZE),
    ),
    "layout": CompletionStandard(
        "Generate and select a valid floor. If infeasible return concrete feedback.",
        object_schema(operation={"const": "compose"}, organization_revision=POS),
        lambda c: completion(c, False),
    ),
    "ground_delivery": CompletionStandard(
        "Coordinate programme, organization and geometrically valid layout.",
        object_schema(operation={"enum": ["design", "revise"]}),
        lambda c: completion(c, True),
    ),
}


def roles():
    return (
        Agent(
            "lead",
            "Coordinate current versions.",
            "group/lead",
            (),
            ALL,
            delegates=("analyst", "topology", "layout"),
        ),
        Agent(
            "analyst",
            "program: plan capacity and sharing",
            "group/analyst",
            (PROGRAM.name,),
            (PROJECT, BRIEF),
            delegated_task_type="requirements",
        ),
        Agent(
            "topology",
            "organize via brief_revision or edit via floor_revision",
            "group/topology",
            (ORGANIZE.name, EDIT_GROUP.name),
            ALL,
            delegated_task_type="topology",
        ),
        LAYOUT,
    )


class GroundRuntime(Runtime):
    def completion_scope(self, task_type, scope):
        if task_type == "ground_delivery":
            scope = {"operation": "design", **(scope or {})}
        return super().completion_scope(task_type, scope)

    def finish_result(self, state, args):
        result = super().finish_result(state, args)
        if (
            state.get("completion_type") != "ground_delivery"
            or state["agent"] != "lead"
            or args["status"] != "completed"
        ):
            return result
        binding = result["completion"]
        revision = binding["artifact"]["revision"]
        scene = handoff(self.store)
        if scene["floor_revision"] != revision:
            raise ToolError("stale_source", "Selected floor has changed")
        check = scene["check"]
        return result | dict(
            handoff_details=dict(
                floor_revision=revision,
                plan_id=check["plan_id"],
                change=scene["floor"]["change"],
                net=check["net"],
                footprint=check["footprint"],
                **({"transfer": check["transfer"]} if "transfer" in check else {"reachable": check["reachable"]}),
            )
        )

    def scoped_tools(self, state, available):
        registered = super().scoped_tools(state, available)
        if state.get("completion_type") not in STANDARDS and state.get("completion_type") != "cluster_review":
            return registered
        # Complete role views are regenerated from Store. Keep paged records available for targeted checks.
        own = [r["tool"] for r in state.get("evidence", []) if r["agent"] == state["agent"]]
        omit = {"record_context"}
        if "read_state" not in own or own.count("read_artifact") >= 3:
            omit.add("read_artifact")
        if own.count("read_state") >= 1:
            omit.add("read_state")
        whole = self.store.read([PROJECT])[PROJECT][1].get("whole_design")
        if progress(self.store, state).get("ready") and not (whole and state["agent"] == "layout"):
            return {"finish": registered["finish"]}
        registered = {k: v for k, v in registered.items() if k not in omit}
        if state["agent"] == "topology":
            op = state["completion_scope"]["operation"]
            omit = ORGANIZE.name if op == "edit" else EDIT_GROUP.name
            registered.pop(omit, None)
        if state["agent"] == "layout":
            own_study = any(
                r["tool"] == GENERATE.name and r["receipt"]["ok"] for r in state.get("evidence", [])
            )
            if not own_study:
                registered.pop(SELECT.name, None)
        if whole and state["agent"] == "lead":
            n, study, stale = self.store.describe(ALL)[STUDY]
            if stale or not study or not any(not t["errors"] for t in study["trials"]):
                registered.pop(SELECT.name, None)
        writers = [t for t in registered.values() if t.publishes]
        if writers:
            versions = self.store.describe(tuple(dict.fromkeys([*ALL, *(t.publishes for t in writers)])))
            from tools.draft import paired_tools

            paired_tools(registered, versions)
            if whole and not versions[PROJECT][1].get("campus"):
                from tools.architect import scope_organization, scope_trials

                scope_trials(registered, versions)
                if ORGANIZE.name in registered:
                    scope_organization(registered, versions)
            writers = [t for t in registered.values() if t.publishes]
            for tool in writers:
                props = dict(tool.parameters["properties"])
                for field, key in (
                    ("expected_revision", tool.publishes),
                    ("project_revision", PROJECT),
                    ("study_revision", STUDY),
                    ("brief_revision", BRIEF),
                    ("organization_revision", ORG),
                    ("floor_revision", FLOOR),
                ):
                    if field in props:
                        props[field] = {**props[field], "const": versions[key][0]}
                registered[tool.name] = replace(tool, parameters={**tool.parameters, "properties": props})
        return registered

    def assignment_scope(self, args, state=None):
        scope = super().assignment_scope(args, state)
        if state and state["completion_scope"].get("operation") == "design":
            # Protect a published first design from implicit rework.
            if any(row["tool"] == SELECT.name and row["receipt"]["ok"] for row in state.get("evidence", [])):
                raise ToolError(
                    "published", "Finish the published design. Changes need a separate commission."
                )
            if scope.get("operation") == "edit":
                raise ToolError(
                    "separate_revision",
                    "Local redesign is a separate revise commission. Report the current floor and open issues.",
                )
        if state and state["completion_scope"].get("operation") == "revise":
            if args["agent"] == "layout" and not any(
                row["tool"] == EDIT_GROUP.name and row["receipt"]["ok"] for row in state.get("evidence", [])
            ):
                raise ToolError(
                    "new_edit_required", "Use a new Topology edit in this commission before layout."
                )
            if args["agent"] == "analyst" or scope.get("operation") == "organize":
                raise ToolError("locked", "Only edit the requested group. Do not replace upstream sources.")
        for name, key in [
            ("brief_revision", BRIEF),
            ("organization_revision", ORG),
            ("floor_revision", FLOOR),
        ]:
            if name in scope:
                n, _, stale = self.store.describe([key])[key]
                if stale or scope[name] != n:
                    raise ToolError("stale_source", f"Check {key} r{n} and upstream sources.")
        if scope.get("operation") == "edit" and self.store.read([PROJECT])[PROJECT][1].get("spatial"):
            raise ToolError(
                "joint_design", "Joint geometry requires a new organization, not a locked local edit"
            )
        return scope


def build(model, store, load_prompt, checkpointer, **limits):
    limits.setdefault("history_bytes", 32000 if environ.get("MEDIPLAN_BUILDING_EXPERIMENT")=="cluster" else 5100)
    active = roles()
    if store.read([PROJECT])[PROJECT][1].get("spatial"):
        active = tuple(
            replace(a, prompt="group/spatial_" + a.name) if a.name in ("topology", "layout") else a
            for a in active
        )
    artifacts = ARTIFACTS
    standards = dict(STANDARDS)
    if store.read([PROJECT])[PROJECT][1].get("whole_design"):
        if not store.read([PROJECT])[PROJECT][1].get("spatial"):
            raise ToolError("whole_design", "Whole-building planning needs a spatial commission")
        active = tuple(
            replace(
                a,
                prompt="group/whole_" + a.name,
                tools={"lead": (SELECT.name,), "layout": (GENERATE.name,)}.get(a.name, a.tools),
                read_keys=ALL if a.name == "analyst" else a.read_keys,
            )
            for a in active
        )
        standards = {
            **STANDARDS,
            "layout": CompletionStandard(
                "Publish a measured draft and explain unresolved design issues to Lead.",
                object_schema(operation={"const": "compose"}, organization_revision=POS),
                lambda c: completion(c, False),
            ),
        }
    campus = store.read([PROJECT])[PROJECT][1].get("campus")
    entry = "lead"
    if campus:
        from tools.campus import analyst_tool

        project = store.read([PROJECT])[PROJECT][1]
        active = tuple(replace(a, prompt="group/campus_" + a.name) for a in active)
        if "brief" not in project:
            entry = "analyst"
            active = tuple(a for a in active if a.name == "analyst")
            if "agent_step_budgets" in limits:
                limits["agent_step_budgets"] = {"analyst": limits["agent_step_budgets"]["analyst"]}
            registered = (analyst_tool(project),)
        else:
            from tools.campus import design_tools

            active = tuple(replace(a, tools=(ORGANIZE.name,)) if a.name == "topology" else a for a in active)
            if environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "weave":
                from tools.weave import design_tools

                active = tuple(replace(a, prompt="group/weave_" + a.name) for a in active)
            elif environ.get("MEDIPLAN_BUILDING_EXPERIMENT") == "cluster":
                from tools.cluster import REVIEW
                from tools.traffic_design import TOPOLOGY, design_tools as intent_tools
                from tools.traffic_sections import PARTS

                design_tools = partial(intent_tools, store=store)

                from tools.group_design import artifact

                standards["topology"] = CompletionStandard(
                    "Organize or rework the current brief before selection.",
                    object_schema(operation={"const": "organize"}, brief_revision=POS),
                    lambda c: publication(c, "topology", ORGANIZE),
                )
                active = tuple(
                    (
                        replace(a, description="Design on the current brief via organize", tools=TOPOLOGY)
                        if a.name == "topology"
                        else a
                    )
                    for a in active
                )
                artifacts = ARTIFACTS | {
                    REVIEW.publishes: artifact(["candidate", "study_revision", "errors"]),
                    PARTS: artifact(["groups", "links", "missing"])
                }
                active = tuple(
                    replace(
                        a,
                        prompt="group/intent_" + a.name,
                        read_keys=ALL + (REVIEW.publishes,PARTS),
                        delegates=a.delegates + ("reviewer",) if a.name == "lead" else a.delegates,
                    )
                    for a in active
                )
                active += (
                    Agent(
                        "reviewer",
                        "Independent relation review",
                        "group/cluster_reviewer",
                        (REVIEW.name,),
                        ALL + (REVIEW.publishes,PARTS),
                        delegated_task_type="cluster_review",
                    ),
                )
                standards = standards | dict(
                    cluster_review=CompletionStandard(
                        "Review one current candidate",
                        object_schema(study_revision=POS, candidate=POS),
                        reviewed,
                    )
                )
            registered = design_tools(project)
    else:
        registered = tools(store)
    return GroundRuntime(
        model,
        store,
        active,
        registered,
        artifacts=artifacts,
        load_prompt=load_prompt,
        completion_standards=standards,
        task_context=partial(status, store),
        **limits,
    ).graph(entry, checkpointer=checkpointer)


def delivery_state(store, state):
    ref = (state.get("completion_result") or {}).get("artifact")
    if not ref or state.get("status") != "completed":
        return dict(current=False)
    try:
        n = handoff(store)["floor_revision"]
    except ToolError:
        return dict(current=False)
    return dict(current=ref == dict(key=FLOOR, revision=n), revision=n)
