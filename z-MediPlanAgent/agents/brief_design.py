"""Only the new task descriptions can enter this experiment. Normal LangGraph roles and tools."""

from dataclasses import replace
from functools import partial
from core.model import ApiyiModel
from core.tools import object_schema, ToolError, SHORT_TEXT, REVISION
from tools.group_brief import (
    PROJECT,
    BRIEF,
    ORG,
    STUDY,
    ALL,
    BASE,
    POS,
    seq,
    current,
    PROGRAM,
    ORGANIZE,
)
from tools.group_design import ARTIFACTS, SELECT, GENERATE
from tools.traffic_design import topology_tools, candidates
from tools.campus_patterns import patterns
from tools.traffic_claims import commitments
from tools.brief09 import facts, program, PROGRAM as FIELDS
from layout_engine.validation import fingerprint
from layout_engine.joint_search import solve
from . import program_revision as revision
from .coop_design import Joint, DESIGN, METHOD, publish
from .group_design import STANDARDS, roles, progress
from .scale_design import RestrictedTransport, access_basis, consult_basis, consulted, usage
from .layer_design import CONCEPT, REVIEW, status as view, study as trial

MODE = "brief09"
RECORD = object_schema(**REVIEW["properties"], a=SHORT_TEXT, b=SHORT_TEXT)


def organize(a, read, *, prior):
    b = current(read, BRIEF, a["brief_revision"])
    pool = candidates(b)
    for item in a["review"]:
        label = item["id"]
        if label not in pool or [item["a"], item["b"]] != pool[label][:2]:
            raise ToolError("endpoints", label + " 必须照录原端点 " + str(pool.get(label, "候选不存在")))
    structured = "structure" in a["concept"]
    if structured:
        from tools.organization11 import authorize
        authorize(a, read)
    elif a["typology_review"]["pattern"] == "court":
        raise ToolError(
            "courtyard",
            "当前只能求解开放前场与分翼，不能将围院或余隙假作已验证庭院。请核实可落实的替代方案。",
        )
    if any(k["id"] in ("SPINE", "FOY") for k in a["concept"]["public"] + a["concept"]["back"]):
        raise ToolError("alias", "FOY、SPINE 是统计代理，请另外命名。")
    if (
        any(t["kind"] == "operation" for t in b["context"]["interfaces"])
        and a["coordination"]["imaging"] != "paired"
    ):
        raise ToolError("control", "模拟任务保留控制操作共墙，请选 paired")
    allowed = set(b["problem"]["services"])
    for left, right in a["concept"]["near"]:
        if left == right or not {left, right} <= allowed:
            raise ToolError("near", f"{left} {right} 请只从 {sorted(allowed)} 选不同组，或取消此倾向")
    leaf = {row["parent"] for row in a["concept"]["public"] + a["concept"]["back"]}
    unused = [row["id"] for row in a["concept"]["public"] if row["id"] not in leaf and not row["services"]]
    if unused:
        raise ToolError("empty", f"{unused} 无承接对象，请核实分工或移除无用末端")
    choice = publish(a, read, prior=prior)
    i = choice["intent"]
    if structured:
        from tools.organization11 import rank, receipt
        i["ranked"] = rank(i, b)
        i["selection"] = receipt(i)
        i["respond_to"] = a["respond_to"]
    names = set(i["assignments"])
    groups = b["problem"]["rooms"]
    for row in i["ranked"]:
        # An unspecified circulation proxy can bind only to a uniquely assigned public distributor.
        for side, other in [("a", "b"), ("b", "a")]:
            target = groups.get(row[other], {}).get("service")
            if row[side] == "SPINE" and target in names:
                row["proxy"] = [side, "SPINE"]
                row[side] = i["assignments"][target]
    i["brief09"] = True
    i["binding"] = fingerprint({k: v for k, v in i.items() if k != "binding"})
    return choice


def search(p, d, ctl):
    from layout_engine.brief_grid import prepare

    if "form" not in d["concept"]:
        prepare(d)
        return solve(p, d, ctl | dict(brief09=True))
    from layout_engine.handoff11 import diagnose
    policy = "reflow" if d["concept"].get("court") else "project"
    row = solve(p,d,ctl | dict(brief09=True,branch_policy=policy))
    report = row["search"]
    report["feedback"]["structure"] = diagnose(d,report,row["errors"])
    return row


def layout(a, read, *, contacts=None, reserve_search=False):
    solver = search
    if contacts:
        from layout_engine.contacts11b import inputs

        org = current(read, ORG, a["organization_revision"])["intent"]
        if "selection" not in org or (contacts == "rank") != org["building"]["structure"]["scoring"]:
            raise ToolError("binding", "软接面实验需绑定已发布的同版选择与排序")

        def solver(p, d, ctl):
            if d["preference"] != org["ranked"]:
                raise ToolError("binding", "软接面与组织选择不符")
            cfg = inputs(d, org["binding"], contacts)
            if reserve_search:
                ctl = ctl | dict(reserve_search=True)
            row = search(p, d, ctl | dict(contacts=cfg))
            if reserve_search and row["errors"] and "form" in d["concept"]:
                from layout_engine.reservation_proof import annotate

                annotate(d, row["search"], a["organization_revision"], org["binding"])
            return row

    s = trial(a, read, solver=solver)
    s["response"] = [dict(variant=v["variant"], feedback=v["solver"]["feedback"]) for v in s["search"]]
    if not s["response"]:
        s["response"] = [
            dict(variant=u["variant"], feedback=u.get("errors")) for u in s["report"][0]["attempts"]
        ]
    if not s["trials"][0]["errors"]:
        from layout_engine.clinical09 import concerns

        s["clinical_review"] = concerns(current(read, BRIEF)["problem"], s["intent"], s["trials"][0])
        if s["clinical_review"]:
            s["response"].append(
                dict(variant="functional review", feedback=dict(clinical=s["clinical_review"]))
            )
    return s


def choose(a, read):
    s = current(read, STUDY, a["study_revision"])
    org = current(read, ORG, s["sources"][ORG])["intent"]
    if s["intent"].get("proposal"):
        raise ToolError("proposal", "局部拓扑提案需重新交由 Topology 确认")
    if org["binding"] != s["intent"]["binding"]:
        raise ToolError("binding", "组织与试排不同版")
    b = current(read, BRIEF)
    value = SELECT.run(a, read)
    t = s["trials"][a["candidate"] - 1]
    from layout_engine.brief_grid import exterior
    from layout_engine.joint_search import operations

    p = b["problem"]
    if fingerprint(t["check"]) != value["delivery"]["assessment_sha256"]:
        raise ToolError("measurement", "复核记录与当前几何不一致")
    actual = operations(p, value["intent"], value["plan"], t["check"])
    if actual["issues"] or actual["entry"]["review"] or exterior(p, value["plan"], org)["alerts"]:
        raise ToolError("use", "提交前复核未通过，请检查实际来向、共墙、窗口和洁污路线")
    usage(t["check"], p, b)
    commitments(value["intent"], t["check"])
    value["delivery"].update(
        concept_binding=org["binding"],
        prior_receipt=org["prior_receipt"],
        room_register=fingerprint(b["problem"]["rooms"]),
        commission=b["proposed"]["source"],
    )
    return value


def status(store, state):
    data = store.describe(ALL)
    p = data[PROJECT][1]
    who = state["agent"]
    n, b, expired = data[BRIEF]
    if not n or expired:
        obs = dict(
            commission=p["commission09"],
            revisions={k: v[0] for k, v in data.items()},
            completion_check=progress(store, state),
            delegation_scope="analyst {operation:program} / topology {operation:organize,brief_revision:n} / layout {operation:compose,organization_revision:n}",
        )
    else:
        obs = view(store, state)
        obs.update(analysis=b["analysis"], site=b["context"], programme=b["sharing"])
        obs["capacity"] = b["problem"]["brief"]
        if who == "analyst":
            obs["proposal"] = b["proposed"]
        if who == "topology" and consulted(state, n):
            obs["organization_options"] = patterns()
    if who == "analyst":
        obs["planning"] = facts(p)
        attempts = [e["arguments"].get("peak_hour") for e in state.get("evidence", ())
                    if e.get("tool") == PROGRAM.name and isinstance(e.get("arguments"), dict)]
        if attempts:
            obs["planning"]["prior_peak_assumptions"] = attempts[-3:]
            obs["planning"]["revision_note"] = (
                "这是草案假设。若改客流请交代原假设为何不适用。优先按接触次数、占室分钟及利用率推导房数。"
            )
    m, o, stale = data[ORG]
    if m and not stale:
        obs["interfaces"] = o["intent"]["coordination"]
        if "selection" in o["intent"]:
            obs["selection"] = o["intent"]["selection"]
        if who == "layout":
            obs["allocation"] = [r["rooms"] for r in o["graph_preview"]["pods"]]
            obs["prior_choices"] = o["intent"]["ranked"]
    t, s, expired = data[STUDY]
    if t:
        obs["layout_response"] = dict(
            study=t, organization=s["sources"][ORG], obsolete=expired, attempts=s["response"]
        )
        if not expired and "selection" in s["intent"]:
            obs["layout_response"]["receipt"] = fingerprint(s["response"])
    if revision.grant(state):
        obs["completion_check"] = progress(store, revision.for_completion(state))
    return obs


class Night(Joint):
    def registry(self, agent, allow_delegation, *, read_only=False):
        tools = super().registry(agent, allow_delegation, read_only=read_only)
        if agent.name == "lead" and "delegate" in tools:
            tools["delegate"] = revision.delegate(tools["delegate"])
        return tools

    def handoff(self, tool, subgraph):
        # Core routes single delegate calls using the registry. Recheck the
        # dynamic role scope before creating a child, including on resumption.
        invoke = super().handoff(tool, subgraph)

        def checked(state):
            registered = self.registry(self.agents[state["agent"]], True)
            visible = self.scoped_tools(state, registered)
            if tool.name not in visible:
                return self.execute(state, visible)
            return invoke(state)

        return checked

    def validate_completion(self, state):
        return super().validate_completion(revision.for_completion(state))

    def scoped_tools(self, state, available):
        tools = super().scoped_tools(revision.for_completion(state), available)
        revision.constrain(self.store, state, tools)
        # Child failures remain evidence for Lead, not Lead's own retry streak.
        receipts = [
            e["receipt"] for e in state.get("evidence", ())
            if e["tool"] != "finish" and e.get("agent") == state["agent"]
            and e.get("task_id") == state.get("task_id")
        ]
        if len(receipts) >= 3 and all(not x["ok"] for x in receipts[-3:]):
            return {"finish": tools["finish"]}
        return tools


def checked_capacity(run, a, read):
    from tools.demand13 import verified

    verified(current(read, BRIEF))
    return run(a, read)


def design_decisions(run, a, read):
    from tools.decisions13 import proposal

    return run(proposal(a, read), read)


def checked_consult(run, read, a):
    from tools.demand13 import verified

    verified(current(read, BRIEF, a["brief_revision"]))
    return run(a)


def decision_tools(analyst, consult, issue, plan, select, read):
    from tools.decisions13 import fields
    from tools.demand13 import CAPACITY

    analyst = replace(analyst, run=partial(program, capacity=True),
                      parameters=object_schema(**FIELDS["properties"], capacity=CAPACITY),
                      description=analyst.description + " capacity 按本层高峰同一小时逐问诊用途核对供需，"
                      "首接人数加仅检查等人数须等于 peak_hour，未通过请修正草稿重交。")
    issue = replace(issue, run=partial(design_decisions, issue.run),
                    parameters=fields(issue.parameters, CONCEPT, REVIEW),
                    description="公共归属和通行分别决策。parent_links 明确授权公共父子接通，explicit 仅用 links。"
                    "回科段 loops 直接给 between 两端，后台只用 back。初版不填 feedback。"
                    "评议按当前候选 ID 回查端点。可选 geometry 保留轴线、庭院、进深等控制。")

    def guard(tool):
        return replace(tool, run=partial(checked_capacity, tool.run))

    consult = replace(consult, run=partial(checked_consult, consult.run, read))
    return analyst, consult, issue, guard(plan), guard(select)


def runtime(model, store, load_prompt, *, structure11=False, contacts11b=None,
            decisions13=False, **limits):
    p = store.read([PROJECT])[PROJECT][1]
    if not p.get("commission09") or p.get("rooms"):
        raise ToolError("scope", "仅接受无房表的模拟委托")
    if isinstance(model, ApiyiModel):
        model = RestrictedTransport(model)
    prior = patterns()
    analyst = replace(
        PROGRAM,
        run=program,
        parameters=FIELDS,
        description="每间诊室（含慢病随访）只计同时问诊1人，最后一项必须填1。门厅只计入lobby，不写入房表或行程。发布自拟空间策划。rows 每项为 名称 间数 策划下限 策划上限 每间席位；journeys 为患者使用过程。模拟采用，数量和区间可由 Analyst 修订。",
    )
    consult = replace(
        topology_tools(store)[0],
        run=partial(consult_basis, read=store.read, patterns=prior),
        description="读取本版房表已选模型的候选或显式关闭回执，与训练标注六类组织特征。",
    )
    issue = replace(
        ORGANIZE,
        run=partial(organize, prior=prior),
        parameters=object_schema(
            **BASE,
            brief_revision=POS,
            concept=CONCEPT,
            review=seq(RECORD, 0, 8),
            typology_review=METHOD,
            coordination=DESIGN,
        ),
        description="提交公共骨架、角色分配、操作关系与备选比较。review 取 0 至 8 条。关闭预测或没有可用候选时必须为空；有候选时选有意义的少数，每项含 id,a,b,action,reason。",
    )
    if structure11:
        from tools.organization11 import STRUCTURE
        fields = issue.parameters["properties"] | dict(
            concept=object_schema(**CONCEPT["properties"],structure=STRUCTURE),
            respond_to=object_schema(study=REVISION,organization=REVISION,receipt=SHORT_TEXT),
        )
        issue = replace(issue,parameters=object_schema(**fields),
            description="发布分层构思。parent 表示归属，routes 明确公共通行边，returns 是环路补充段。方位轴 0 东西 1 南北，正向东或北，bays 为柱跨数，batch 为分组容量。记录室外用途，limit 控制选入的软接面数。respond_to 初版为 0,0,none，修订须回填当前反馈版本和摘要。")
    plan = replace(
        GENERATE,
        run=partial(layout, contacts=contacts11b, reserve_search=decisions13) if contacts11b else layout,
        parameters=object_schema(**BASE, organization_revision=POS, seed=REVISION),
        description="同版整楼预留、组团并行试排、真实入口与行程核验，给出实体级诊断。",
    )
    select = replace(SELECT, run=choose)
    if decisions13:
        if not structure11 or contacts11b != "rank":
            raise ValueError("decisions13 requires structured contact ranking")
        analyst, consult, issue, plan, select = decision_tools(analyst, consult, issue, plan, select, store.read)
    from tools.clinical_routes import with_routes

    issue = with_routes(issue)
    grants = dict(lead=[select], analyst=[analyst], topology=[consult, issue], layout=[plan])
    active = [
        replace(a, tools=tuple(t.name for t in grants[a.name]), read_keys=ALL, prompt="group/brief_" + a.name)
        for a in roles()
    ]
    if decisions13:
        active = [replace(a, prompt="group/decisions13_topology") if a.name == "topology" else a
                  for a in active]
    limits.setdefault("history_bytes", 26000)
    return Night(
        model,
        store,
        active,
        (analyst, consult, issue, plan, select),
        artifacts=ARTIFACTS,
        load_prompt=load_prompt,
        completion_standards=STANDARDS,
        task_context=partial(status, store),
        assignment_context=partial(revision.assignment, store),
        **limits,
    )
