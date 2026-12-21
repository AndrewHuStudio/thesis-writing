"""Use the shared LangGraph runtime and immutable evidence for professional delivery."""

from functools import partial
from core.delegation import delegation_tools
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
    REPORT,
    ALL,
    POS,
    PROGRAM,
    ORGANIZE,
    EDIT_GROUP,
)
from tools.group_design import GENERATE, SELECT, REVIEW, INSPECT, MEASURE, ARTIFACTS, tools, handoff
from layout_engine.site import anchors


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
    if key == REPORT:
        if v["sources"][FLOOR] != ctx.scope["floor_revision"]:
            return CompletionCheck("Wrong floor version")
        if not any(r["arguments"]["revision"] == v["sources"][FLOOR] for r in matches(ctx, role, MEASURE)):
            return CompletionCheck("Measure the floor independently")
    if key == ORG and v["sources"][BRIEF] != ctx.scope["brief_revision"]:
        return CompletionCheck("Wrong brief")
    if key == EDIT and v["base"] != ctx.scope["floor_revision"]:
        return CompletionCheck("Wrong baseline")
    return CompletionCheck(result=dict(artifact=dict(key=key, revision=n), sources=v["sources"]))


def completion(ctx, lead):
    check = publication(ctx, "layout", SELECT)
    if check.reason:
        return check
    n, f = ctx.read([FLOOR])[FLOOR]
    d = f["delivery"]
    if ctx.scope.get("organization_revision", f["sources"][ORG]) != f["sources"][ORG]:
        return CompletionCheck("Wrong organization")
    s = d["study_revision"]
    if not matches(ctx, "layout", GENERATE.name, STUDY, s) or not any(
        r["arguments"]["study_revision"] == s
        and any(
            row["valid"] and row["candidate"] == d["candidate"] for row in r["receipt"]["data"]["comparison"]
        )
        for r in matches(ctx, "layout", INSPECT)
    ):
        return CompletionCheck("Need generation, inspection and verified selection in this task")
    for role in ["layout", "lead"] if lead else ["layout"]:
        if not any(
            r["arguments"]["revision"] == n
            and r["receipt"]["data"]["assessment_sha256"] == d["assessment_sha256"]
            for r in matches(ctx, role, MEASURE)
        ):
            return CompletionCheck(role + " must measure_floor_layout on this revision")
    if lead:
        if ctx.scope["operation"] == "revise":
            edit_rev, edit = ctx.read([EDIT])[EDIT]
            if edit and edit["base"] == n and matches(ctx, "topology", EDIT_GROUP.name, EDIT, edit_rev):
                return CompletionCheck("Pending edit has no selected and re-reviewed floor yet")
            if not f["change"] or not matches(ctx, "topology", EDIT_GROUP.name, EDIT, f["change"]["edit"]):
                return CompletionCheck("Require a reviewed local revision and proposal in this task")
        elif f["change"]:
            return CompletionCheck("A local revision is not a new commission")
        elif not (
            matches(ctx, "analyst", PROGRAM.name, BRIEF, f["sources"][BRIEF])
            and matches(ctx, "topology", ORGANIZE.name, ORG, f["sources"][ORG])
        ):
            return CompletionCheck("New design needs current Analyst and Topology publications in this task")
        if ctx.scope["review"]:
            from dataclasses import replace

            audit = publication(replace(ctx, scope={"floor_revision": n}), "reviewer", REVIEW)
            if audit.reason:
                return audit
            check.result["review"] = audit.result
    check.result.update(d)
    return check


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

    p, b, o, e, f, r = map(get, (PROJECT, BRIEF, ORG, EDIT, FLOOR, REPORT))
    role = state["agent"]
    view = dict(
        revisions={k: n for k, (n, v, s) in data.items()}, stale=[k for k, (_, _, s) in data.items() if s]
    )
    view["completion_check"] = progress(store, state)
    if not p:
        return view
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
        view["review_requested"] = state.get("completion_scope", {}).get("review", False)
    view["basis"] = (
        "Project_work is authoritative. Read only missing details; submit one action at a time, finish promptly after verified publication."
    )
    if role in ("analyst", "topology", "reviewer", "layout"):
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
        if study["sources"].get(ORG) == data[ORG][0]:
            view["trials"] = [(i + 1, t["errors"][:1]) for i, t in enumerate(study["trials"])]
    if o:
        view["reason"] = o["decision"][:350]
        intent = f["intent"] if f else o["intent"]
        view["arrival_group"] = intent["first"]
        if state.get("completion_scope", {}).get("operation") == "edit" and f:
            first = intent["first"]
            view["lock"] = dict(
                replacement=next(g for g in intent["groups"] if g["name"] == first),
                dimensions=next([p["width"], p["height"]] for p in f["plan"]["parts"] if p["group"] == first),
                coordinates={
                    k: r for k, r in f["plan"]["boxes"].items() if f["plan"]["groups"].get(k) == first
                },
                direct=[d for d in intent["direct"] if f["plan"]["groups"].get(d[0]) == first],
            )
        elif role in ("topology", "layout", "reviewer"):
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
    if r:
        view["review"] = dict(
            decision=r["decision"][:310],
            feedback=r["feedback"][:760],
            target=r["target"],
            outcome=r["outcome"],
        )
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
        "Generate, inspect, select, measure. If infeasible return concrete feedback.",
        object_schema(operation={"const": "compose"}, organization_revision=POS),
        lambda c: completion(c, False),
    ),
    "floor_review": CompletionStandard(
        "Independently measure and issue review on the assigned floor.",
        object_schema(floor_revision=POS),
        lambda c: publication(c, "reviewer", REVIEW),
    ),
    "ground_delivery": CompletionStandard(
        "Coordinate programme, organization and measured layout. Review only on explicit request.",
        object_schema(operation={"enum": ["design", "revise"]}, review={"type": "boolean"}),
        lambda c: completion(c, True),
    ),
}


def roles():
    return (
        Agent(
            "lead",
            "Coordinate current versions.",
            "group/lead",
            (MEASURE,),
            ALL,
            delegates=("analyst", "topology", "layout", "reviewer"),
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
        Agent(
            "layout",
            "compose via organization_revision",
            "group/layout",
            (GENERATE.name, INSPECT, SELECT.name, MEASURE),
            ALL,
            delegated_task_type="layout",
        ),
        Agent(
            "reviewer",
            "Audit floor_revision",
            "group/reviewer",
            (MEASURE, REVIEW.name),
            ALL,
            delegated_task_type="floor_review",
        ),
    )


class GroundRuntime(Runtime):
    def completion_scope(self, task_type, scope):
        if task_type == "ground_delivery":
            scope = {"operation": "design", "review": False, **(scope or {})}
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
        if not state["completion_scope"]["review"]:
            from tools.group_design import verified

            _, check = verified(self.store.read, revision)
            return result | dict(
                handoff_details=dict(
                    floor_revision=revision, plan_id=check["plan_id"], review=None, indoor=check["indoor"]
                )
            )
        report = binding["review"]["artifact"]["revision"]
        scene = handoff(self.store, report)
        if scene["floor_revision"] != revision:
            raise ToolError("stale_source", "Recheck the current floor and review before delivery")
        f = scene["floor"]
        check = scene["review"]["check"]
        g = f["intent"]["first"]
        gaps = [
            d["width"]
            for d in f["plan"]["doors"]
            if d["kind"] == "open" and all(f["plan"]["groups"].get(k) == g for k in (d["a"], d["b"]))
        ]
        details = dict(
            floor_revision=revision,
            report_revision=report,
            plan_id=check["plan_id"],
            change=f["change"],
            indoor=check["indoor"],
            issues=check["issues"],
            internal_openings_m=gaps,
            unverified=scene["review"]["unverified"],
            unverified_comment=result["message"],
        )
        counts = {k: len(v) for k, v in check["issues"].items() if v}
        text = (
            f"已复核首层第 {revision} 版，审查报告第 {report} 版。几何标识 {check['plan_id'][:12]}。"
            f"已测 {len(check['routes'])} 条行程，公共及交通面积占比 {check['traffic_ratio']:.2%}。"
            f"入口组团内开口宽度（米）{gaps}。待复核项 {counts}。未作专项合规判定。"
            "设计意见及实测数据分列于交接记录。"
        )
        return result | dict(message=text, handoff_details=details)

    def scoped_tools(self, state, available):
        registered = super().scoped_tools(state, available)
        if state["agent"] == "lead" and not state.get("completion_scope", {}).get("review"):
            subset = delegation_tools(
                [self.agents[n] for n in ("analyst", "topology", "layout")], self.completion_standards
            )
            registered = {k: subset.get(k, v) for k, v in registered.items()}
        if state.get("completion_type") not in STANDARDS:
            return registered
        # Complete role views are regenerated from Store. Keep paged records available for targeted checks.
        own = [r["tool"] for r in state.get("evidence", []) if r["agent"] == state["agent"]]
        omit = {"record_context"}
        if "read_state" not in own or own.count("read_artifact") >= 3:
            omit.add("read_artifact")
        if own.count("read_state") >= 1:
            omit.add("read_state")
        if progress(self.store, state).get("ready") and (
            state["agent"] != "lead" or not state["completion_scope"].get("review")
        ):
            return {"finish": registered["finish"]}
        registered = {k: v for k, v in registered.items() if k not in omit}
        if state["agent"] == "topology":
            op = state["completion_scope"]["operation"]
            omit = ORGANIZE.name if op == "edit" else EDIT_GROUP.name
            return {k: v for k, v in registered.items() if k != omit}
        return registered

    def assignment_scope(self, args, state=None):
        if args["agent"] == "reviewer" and not (state or {}).get("completion_scope", {}).get("review"):
            raise ToolError("permission_denied", "Reviewer requires an explicit audit request")
        scope = super().assignment_scope(args, state)
        if state and state["completion_scope"].get("operation") == "design":
            # Protect a published first design from implicit rework.
            if args["agent"] != "reviewer" and any(
                row["tool"] == SELECT.name and row["receipt"]["ok"] for row in state.get("evidence", [])
            ):
                if not state["completion_scope"].get("review"):
                    raise ToolError(
                        "published",
                        "First plan selected. Measure it and finish with unresolved issues. Any edits require a separate commission.",
                    )
                raise ToolError(
                    "review_due",
                    "Verify the selected floor. Delegate reviewer with only {floor_revision:n}, and measure_floor_layout yourself.",
                )
            if scope.get("operation") == "edit":
                raise ToolError(
                    "separate_revision",
                    "Local redesign is a separate revise commission. Report the current floor and open issues.",
                )
        if state and state["completion_scope"].get("operation") == "revise":
            if args["agent"] == "topology" and state["completion_scope"].get("review"):
                version = self.store.read([FLOOR])[FLOOR][0]
                _, review, stale = self.store.describe([REPORT])[REPORT]
                if not review or stale or review["sources"][FLOOR] != version:
                    raise ToolError(
                        "review_due",
                        f"First delegate reviewer with task_scope={{floor_revision:{version}}} on the already published floor. An old review cannot authorize another edit.",
                    )
            if args["agent"] == "layout" and not any(
                row["tool"] == EDIT_GROUP.name and row["receipt"]["ok"] for row in state.get("evidence", [])
            ):
                raise ToolError(
                    "new_edit_required", "Use a new reviewed Topology edit in this commission before layout."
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
        return scope


def build(model, store, load_prompt, checkpointer, **limits):
    entry = limits.pop("entry", "lead")
    limits.setdefault("history_bytes", 5100)
    return GroundRuntime(
        model,
        store,
        roles(),
        tools(store),
        artifacts=ARTIFACTS,
        load_prompt=load_prompt,
        completion_standards=STANDARDS,
        task_context=partial(status, store),
        **limits,
    ).graph(entry, checkpointer=checkpointer)


def delivery_state(store, state):
    ref = (state.get("completion_result") or {}).get("artifact")
    if not ref or state.get("status") != "completed":
        return dict(current=False)
    try:
        if state.get("completion_type") == "floor_review":
            n = handoff(store, ref["revision"])["floor_revision"]
            return dict(current=ref["key"] == REPORT, revision=n)
        if state.get("completion_scope", {}).get("review") is False:
            from tools.group_design import verified

            n = ref["revision"]
            verified(store.read, n)
        else:
            n = handoff(store)["floor_revision"]
    except ToolError:
        return dict(current=False)
    return dict(current=ref == dict(key=FLOOR, revision=n), revision=n)
