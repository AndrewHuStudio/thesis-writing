"""08 role views. Anthologized training evidence only, no prior design or project history."""

from dataclasses import replace
from functools import partial

from core.model import ApiyiModel
from core.tools import object_schema, ToolError, SHORT_TEXT, REVISION
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, ALL, BASE, POS, seq, current
from tools.group_design import ARTIFACTS
from tools.campus_patterns import TYPES, patterns, preferences, site_brief
from layout_engine.validation import fingerprint
from layout_engine.joint_search import solve
from .group_design import STANDARDS, roles
from .scale_design import instruments, RestrictedTransport, access_basis, consult_basis, consulted
from .layer_design import Runtime, CONCEPT, REVIEW, status as view, organize as create, study as trial, variants

MODE = "joint08"
ANALYSIS = object_schema(boundary=SHORT_TEXT, arrival=SHORT_TEXT, workflows=SHORT_TEXT, assumptions=SHORT_TEXT)
DESIGN = object_schema(
    imaging={"enum": ["paired", "local"]},
    observe={"enum": ["输液", "观察", "就近"]},
    pharmacy={"enum": ["handover", "local"]},
    work={"enum": ["local", "rear"]},
    entrance={"enum": ["face", "forecourt"]},
    reason=SHORT_TEXT,
)
METHOD = object_schema(
    pattern={"enum": [*TYPES, "none"]},
    alternative=SHORT_TEXT,
    reason=SHORT_TEXT,
    whole=SHORT_TEXT,
    groups=SHORT_TEXT,
    inside=SHORT_TEXT,
)


def analyze(a, read, *, base):
    b = base.run({k: v for k, v in a.items() if k != "analysis"}, read)
    return b | dict(analysis=a["analysis"], context=site_brief(b["problem"]))


def publish(a, read, *, prior):
    b = current(read, BRIEF, a["brief_revision"])
    n, last = read([STUDY])[STUDY]
    flagged = n and "commission09" in b["problem"] and last.get("clinical_review")
    if n and (n >= 2 or (not last["trials"][0]["errors"] and not flagged)):
        raise ToolError("budget", "只允许首轮冲突后修改一次")
    result = create(a, read, prior)
    i = result["intent"]
    if "area_policy" not in i:
        raise ToolError("profile", "缺策划目标口径")
    if i["gates"]["waste"] in (i["gates"]["staff"], i["gates"]["logistics"]):
        raise ToolError("flow", "污物接入段须独立，不能与清洁补给或日常医护合并")
    if any(i["parents"][i["gates"][k]] == i["gates"]["waste"] for k in ("staff", "logistics")):
        raise ToolError("flow", "补给、医护不能借污物通道")
    if n:
        old = last["intent"]
        if all(
            (
                old["building"] == i["building"],
                old["coordination"] == a["coordination"],
                old.get("clinical_routes", []) == i.get("clinical_routes", []),
                old["review"] == i["review"],
                last["sources"][BRIEF] == a["brief_revision"],
            )
        ):
            raise ToolError("no_change", "不得重复同版试排，请结合反馈改组团或公共结构")
    i.pop("binding")
    i.update(
        coordination=a["coordination"],
        analysis_id=fingerprint(b["analysis"]),
        response_to=n,
        ranked=preferences(i, b),
        pattern=a["typology_review"]["pattern"],
    )
    i["binding"] = fingerprint(i)
    # Authorize a new hierarchy only when it can be expanded without changing permissions.
    errors = []
    for data, report in variants(i, b):
        if data:
            result["graph_preview"] = dict(variant=data["variant"], graph=data["graph"], pods=data["pods"])
            return result
        errors.extend(report["errors"])
    raise ToolError("graph", str(errors[:2])[:650])


def layout(a, read):
    s = trial(a, read, solver=solve)
    details = []
    for rec in s["search"]:
        solver = rec["solver"]
        details.append(dict(variant=rec["variant"], feedback=solver["feedback"]))
    s["response"] = details
    return s


def status(store, state):
    obs = view(store, state)
    data = store.describe(ALL)
    p = data[PROJECT][1]
    role = state["agent"]
    if role in ("analyst", "topology", "layout"):
        obs["site"] = site_brief(p)
        obs["programme"] = p["brief"]["sharing"]
    n, b, expired = data[BRIEF]
    if n and not expired:
        obs["analysis"] = b["analysis"]
        if role == "topology" and consulted(state, n):
            obs["organization_options"] = patterns()
    m, o, stale = data[ORG]
    if m and not stale:
        obs["interfaces"] = o["intent"]["coordination"]
        if role == "layout":
            obs["allocation"] = [r["rooms"] for r in o["graph_preview"]["pods"]]
            obs["prior_choices"] = o["intent"]["ranked"]
    t, s, expired = data[STUDY]
    if t:
        obs["layout_response"] = dict(
            study=t, organization=s["sources"][ORG], obsolete=expired, attempts=s["response"]
        )
    return obs


class Joint(Runtime):
    def scoped_tools(self, state, available):
        scope = super().scoped_tools(state, available)
        if state["agent"] == "lead" and self.store.read([STUDY])[STUDY][0] >= 2:
            scope.pop("delegate", None)
        return scope


def runtime(model, store, load_prompt, **limits):
    p = store.read([PROJECT])[PROJECT][1]
    if not all(p.get(k) for k in ("campus", "whole_design", "brief", "spatial")):
        raise ToolError("input", "仅受理匿名门诊委托")
    if isinstance(model, ApiyiModel):
        model = RestrictedTransport(model)
    base, consult, _, issue, plan, select = instruments(p, store)
    prior = patterns()
    analyst = replace(
        base,
        run=partial(analyze, base=base),
        parameters=object_schema(**base.parameters["properties"], analysis=ANALYSIS),
    )
    consult = replace(
        consult,
        run=partial(consult_basis, read=store.read, patterns=prior),
        description="本版已选模型候选或显式关闭回执，与训练标注六类组织特征。数量允许重叠，非分类真值。",
    )
    issue = replace(
        issue,
        run=partial(publish, prior=prior),
        parameters=object_schema(
            **BASE,
            brief_revision=POS,
            concept=CONCEPT,
            review=seq(REVIEW, 0, 10),
            typology_review=METHOD,
            coordination=DESIGN,
        ),
        description="发布整楼概念、分组与功能界面。只交组团策略，按 P 编号说明先验取舍。",
    )
    plan = replace(
        plan,
        run=layout,
        parameters=object_schema(**BASE, organization_revision=POS, seed=REVISION),
        description="求解同版全部房间，检查入口、功能操作、门与流线，发布候选或定位冲突。",
    )
    grants = dict(lead=[select], topology=[consult, issue], layout=[plan], analyst=[analyst])
    active = [
        replace(a, tools=tuple(t.name for t in grants[a.name]), read_keys=ALL, prompt="group/coop_" + a.name)
        for a in roles()
    ]
    limits.setdefault("history_bytes", 32000)
    return Joint(
        model,
        store,
        active,
        (analyst, consult, issue, plan, select),
        artifacts=ARTIFACTS,
        load_prompt=load_prompt,
        completion_standards=STANDARDS,
        task_context=partial(status, store),
        **limits,
    )
