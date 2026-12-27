"""05 role bindings. Expose only the brief, current design and anonymized local observations."""

from dataclasses import replace
from functools import partial
from urllib.parse import urlsplit
import os

from agents.group_design import GroundRuntime, STANDARDS, publication, completion, progress, roles
from core.completion import CompletionStandard
from core.tools import SHORT_TEXT, ToolError, object_schema
from core.model import ApiyiModel, encode
from layout_engine.site import approach_face, anchors
from layout_engine.validation import fingerprint
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY, ALL, POS, current, ORGANIZE
from tools.group_design import ARTIFACTS, SELECT, artifact
from tools.traffic_sections import PARTS
from tools.traffic_design import context, design_tools, returned_candidates
from tools.traffic_intent import internal_rooms
from tools.clinical import classify
from tools.organization_examples import extract
from tools.concept_design import tools as concept_tools, study
from tools.traffic_claims import commitments

MODE = "scale05"
MODEL = "deepseek-v4.1-flash-1214/bd3"
KEYS = ALL + (PARTS,)


def typology():
    # Compare public networks, not pixels, identifiers, fragments or hospital names.
    descriptions = [
        ("sequence", "入口接连续公共段，各段分别服务不同组团，沿院布置可作为方向参照。"),
        ("branches", "入口分两支，中段联络，支路服务不同专业与候检，核对横向回诊是否有需求。"),
        ("junction", "入口分别联系多段公共空间，部分街段互通，专科与竖向交通分区联系。"),
    ]
    result = {}
    for key, (tag, note) in zip(("02", "06", "09"), descriptions):
        record = extract(key)
        result[tag] = dict(
            observation=note,
            hall_branches=record["branches"],
            cycles=record["cycles"],
            entrance_hops=len(record["nearest_entrance"]) - 1,
            core_hops=len(record["nearest_core"]) - 1,
            scope_counts=[len(v["groups"]) for v in record["parts"].values()],
        )
    return result


def access_basis(a, read, patterns):
    b = current(read, BRIEF, a["brief_revision"])
    from tools.traffic_design import candidates

    pred = b["prediction"]
    from tools.access_policy import require_ready
    require_ready(pred)
    return dict(
        brief_revision=a["brief_revision"],
        model=pred["model"], status=pred["status"],
        input_sha256=pred.get("input_sha256"), checkpoint_sha256=pred.get("checkpoint_sha256"),
        candidates=candidates(b),
        inference_provenance={k:pred[k] for k in ("feature_protocol","package_manifest_sha256","freeze_run_sha256","selection","requested_budget","budget","requested_model","architecture","node_features","pair_features","path_features","candidate_node_coverage","fold","seed") if k in pred},
        typology=patterns,
        meaning="P 为无向直接连通排序。FOY 是入口厅代理，SPINE 是其他公共交通代理。"
        "类型统计仅限所选公共子图。可不借用。两者均不表示通行权、实体门、法规或指定的形体。",
    )


def consult_basis(a,read,patterns):
    """User-facing research consultation pages, distinct from the full internal
    access_basis used to fingerprint an organization. Old models stay unchanged."""
    b=current(read,BRIEF,a['brief_revision']);pred=b['prediction']
    if pred.get('feature_protocol')=='query-path-153-47-12/1':
        from tools.traffic_design import consult
        return consult(a,read=read)|dict(typology=patterns)
    return access_basis(a,read,patterns)

def programme_for(p, base):
    def run(a, read):
        b = base.run(a, read)
        from tools.access_policy import require_ready
        require_ready(b["prediction"])
        # Explicit functional scope of these three commissions, separate from predicted contacts.
        back = {"生化检验", "血液检验", "标本接收", "洗消", "护士站", "医护梯", "污物与污洗专用梯"}
        b["staff_only"] = sorted(k for k, r in p["rooms"].items() if r["name"] in back)
        b["patient_destinations"] = sorted(set(p["rooms"]) - internal_rooms(b))
        return b

    return replace(base, run=run)


def usage(check, p, brief):
    missing = set(brief["patient_destinations"]) - set(check["levels"]["patient@main"])
    if missing:
        raise ToolError("actual_access", "患者无法到达 " + str(sorted(missing)))
    trips = {t["id"]: t["gate"] for t in p["trips"]}
    if set(check["legs"]) != set(trips):
        raise ToolError("itineraries", "行程复核不全")

    def areas(gate):
        return {k for key, legs in check["legs"].items() if trips[key] == gate for leg in legs for k in leg}

    return dict(
        clean_dirty_overlap=sorted(areas("logistics") & areas("waste")),
        staff_patient_overlap=sorted(areas("staff") & areas("main")),
        trips=len(trips),
        verified_destinations=len(brief["patient_destinations"]),
    )


def instruments(p, store):
    patterns = typology()
    analyst = next(t for t in design_tools(p, store) if t.publishes == BRIEF)
    consult, edit, issue, layout = concept_tools(store)
    review = object_schema(
        pattern={"enum": [*patterns, "none"]},
        reason=SHORT_TEXT,
        whole=SHORT_TEXT,
        groups=SHORT_TEXT,
        inside=SHORT_TEXT,
    )
    fields = issue.parameters["properties"] | dict(typology_review=review)

    def change(a, read):
        d = edit.run(a, read)
        for k in d["uses"]:
            if p["rooms"][k]["name"] not in WAITING:
                raise ToolError("use", k + " 非任务内候诊、候检或候梯空间，不能作为中转。")
        return d

    def organize(a, read):
        result = issue.run(a, read)
        record = access_basis(a, read, patterns)
        result["intent"].update(typology_review=a["typology_review"], prior_receipt=fingerprint(record))
        return result

    def solve(a, read):
        result = study(a, read, revision_feedback=True)
        t = result["trials"][0]
        if not t["errors"]:
            t["usage_scope"] = usage(t["check"], p, current(read, BRIEF))
            result["report"][0].update(usage=t["usage_scope"], relaxed=t["check"]["relaxed"][:6])
        return result

    def select(a, read):
        s = current(read, STUDY, a["study_revision"])
        org = current(read, ORG, s["sources"][ORG])
        if org["intent"]["binding"] != s["intent"]["binding"]:
            raise ToolError("binding", "任务、意图和试排必须同版")
        f = SELECT.run(a, read)
        t = s["trials"][a["candidate"] - 1]
        usage(t["check"], p, current(read, BRIEF))
        commitments(f["intent"], t["check"])
        f["delivery"].update(
            concept_binding=org["intent"]["binding"], prior_receipt=org["intent"]["prior_receipt"]
        )
        return f

    return (
        programme_for(p, analyst),
        replace(
            consult,
            run=partial(consult_basis, read=store.read, patterns=patterns),
            description="读取同版已选模型的直连候选或显式关闭回执，以及三种脱敏 Typology 关系。",
        ),
        replace(edit, run=change),
        replace(
            issue,
            parameters=object_schema(**fields),
            run=organize,
            description=issue.description + " typology_review 解释采用或舍弃，以及整楼、组团、科内三层取舍。",
        ),
        replace(
            layout,
            run=solve,
            description="试排当前版整楼概念。局部与整体预算 local/global，轮数 rounds，"
            "粗排离缝 clearance，局部尺度 stretch，种子 seed。同版只试一次，返回实际行程交叉及几何冲突。",
        ),
        replace(SELECT, run=select),
    )


WAITING = {
    "内科候诊",
    "外科候诊",
    "儿科候诊",
    "妇科候诊",
    "影像候诊",
    "采血候诊",
    "取药等候",
    "综合候诊",
    "门诊电梯厅与垂直交通候梯",
}


def task_evidence(state):
    return [x for x in state.get("evidence", ()) if x.get("task_id") == state.get("task_id")]


def consulted(state, n):
    return any(
        x["agent"] == "topology"
        and x["tool"] == "consult_access"
        and x["receipt"]["ok"]
        and x["arguments"]["brief_revision"] == n
        for x in task_evidence(state)
    )


def scope_reviews(scope, state, n, brief):
    if not consulted(state, n):
        return {k: v for k, v in scope.items() if k in {"consult_access", "finish"}}
    visible = returned_candidates(brief, n, task_evidence(state))
    if visible is not None and brief["prediction"].get("feature_protocol") != "query-path-153-47-12/1":
        scope.pop("consult_access", None)
        return scope
    tool = scope.get(ORGANIZE.name)
    if tool:
        def publish(args, read):
            if visible is None:
                raise ToolError("prediction_receipt", f"未核实任务书 r{n} 的候选回执，请重新调用 "
                                f"consult_access，brief_revision={n}，核对模型、输入和分页",
                                affected_entities=(BRIEF,))
            for row in args["review"]:
                key = row["id"]
                if key not in visible:
                    raise ToolError("prediction_page", f"{key} 未在本任务本版回执中核实，"
                                    "用 consult_access 分页核对编号和端点，或撤回该评议",
                                    affected_entities=(key,))
            return tool.run(args, read)

        scope[tool.name] = replace(tool, run=publish)
    return scope


def status(store, state):
    role = state["agent"]
    data = store.describe(KEYS)
    p = data[PROJECT][1]
    brief = p["brief"]
    site = p["layout_site"]
    obs = dict(
        commission=p["commission"],
        demand=p["demand"],
        gross=p["gross"],
        area_min=brief["room_net"],
        lobby=brief["lobby"],
        sharing=brief["sharing"],
        count=len(p["rooms"]),
        revisions={k: v[0] for k, v in data.items()},
        stale=[k for k, v in data.items() if v[2]],
        completion_check=progress(store, state),
        buildable_m=[[round(a, 2), round(b, 2)] for a, b in site["buildable_areas"][0]["polygon"]["exterior"]],
        approaches={k: "WSEN"[approach_face(p, k)] for k in anchors(p)},
        delegation_scope="analyst {operation:program} / topology {operation:organize,brief_revision:n} / layout {operation:compose,organization_revision:n}",
        trips={t["id"]: [t["gate"], " ".join(t["stops"])] for t in p["trips"]},
    )
    if role == "analyst":
        obs["room_types"] = {
            k: [r["name"], r["service"], r["area"], r["places"], classify(r)[0]] for k, r in p["rooms"].items()
        }
        obs["room_fields"] = "名称、服务组、净面积下限、座席/床位/工位或单元、现有分类"
    n, b, stale = data[BRIEF]
    if not b or stale:
        return obs
    obs["basis"] = b["criteria"]
    obs = context(obs, data, role, store, evidence=task_evidence(state))
    if role == "topology":
        obs["waiting_eligible"] = [k for k, r in p["rooms"].items() if r["name"] in WAITING]
        obs["draft"]["missing"] = (
            data[PARTS][1]["missing"] if data[PARTS][1] and not data[PARTS][2] else sorted(p["rooms"])
        )
        if data[PARTS][1] and not data[PARTS][2]:
            from tools.traffic_draft import access_issues

            gaps = access_issues(data[PARTS][1], b)
            if gaps:
                by_reason = {}
                for key, reasons in gaps.items():
                    for reason in reasons:
                        by_reason.setdefault(reason, []).append(key)
                obs["access_feedback"] = by_reason
                obs["edit_note"] = "发布权限已开放。仍需按 access_feedback 修正实际接入，不能把缺口当成缺少授权。"
        if consulted(state, n):
            obs["typology"] = typology()
    _, org, expired = data[ORG]
    if org and not expired:
        i = org["intent"]
        obs["building"] = i["building"]
        obs["reason"] = i["typology_review"]
        obs["decisions"] = i["review"]
        obs["public_contacts"] = [
            [e["a"], e["b"], e["type"]]
            for e in i["graph"]["relations"]
            if i["graph"]["nodes"][e["a"]]["group"] in ("public", "back")
        ]
    m, s, expired = data[STUDY]
    if s and role in ("lead", "layout", "topology"):
        obs["feedback"] = dict(
            study=m,
            obsolete=expired,
            organization=s["sources"][ORG],
            report=s["report"][-1],
            candidate=1 if not s["trials"][0]["errors"] else None,
        )
    return obs


class ScaleRuntime(GroundRuntime):
    def scoped_tools(self, state, available):
        scope = super().scoped_tools(state, available)
        # No raw artefact paging. All necessary inputs come from the transaction-scoped view.
        scope = {k: t for k, t in scope.items() if k not in {"read_artifact", "read_state", "record_context"}}
        if state["agent"] == "topology":
            n, brief = self.store.read([BRIEF])[BRIEF]
            scope = scope_reviews(scope, state, n, brief)
            r, d, stale = self.store.describe([PARTS])[PARTS]
            # Keep the formal access validator reachable even on an incomplete draft.
            # Removing the action here caused a misleading permission_denied instead of design feedback.
            if not r or stale:
                scope.pop(ORGANIZE.name, None)
            elif ORGANIZE.name in scope:
                t = scope[ORGANIZE.name]
                props = t.parameters["properties"] | {"sections_revision": {"const": r}}
                scope[t.name] = replace(t, parameters=object_schema(**props))
        if state["agent"] == "layout" and any(
            e["tool"] == "study_ground_floor" and e["receipt"]["ok"] for e in state.get("evidence", ())
        ):
            return {"finish": scope["finish"]}
        return scope


def safe_payload(messages, tools):
    import re

    content = encode([messages, tools])
    blocked = (
        "polygon_px",
        "annotation.json",
        "train_annotation",
        "chapter_3_2",
        "标注试样",
        "嘉兴市第一",
        "鹿邑县",
        "深圳大学学府",
        "API_KEY",
        "Bearer ",
        ".sqlite3",
        "thesis-writing",
        "C:\\Users",
        "基线乙",
        "def build(",
        "group/intent_",
    )
    if any(x in content for x in blocked) or re.search(r"(?i)[a-z]:\\\\|https?://", content):
        raise ValueError("05 payload outside permitted scope")


def target(model):
    url = urlsplit(model.base_url)
    if (
        url.hostname != "tokease.cn"
        or url.scheme != "https"
        or url.port not in (443, None)
        or url.username
        or url.password
        or url.query
        or url.fragment
        or model.name != MODEL
    ):
        raise ValueError("05 provider / model differs from approved scope")
    return url.hostname


class RestrictedTransport:
    """Forward only the selected provider's requests. No tracing or fallback service."""

    def __init__(self, model):
        target(model)
        self.model = model

    def __getattr__(self, name):
        return getattr(self.model, name)

    def complete(self, messages, tools, publish):
        from core.model import ModelError

        try:
            safe_payload(messages, tools)
            target(self.model)
        except ValueError as e:
            raise ModelError(str(e)) from e
        if os.getenv("MEDIPLAN_SCALE_RUN") != "authorized" or os.getenv("LANGSMITH_TRACING") != "false":
            raise ModelError("05 external authorization or local-only logs missing")
        return self.model.complete(messages, tools, publish)


def runtime(model, store, load_prompt, **limits):
    p = store.read([PROJECT])[PROJECT][1]
    if not all(p.get(k) for k in ("campus", "whole_design", "brief", "spatial")):
        raise ToolError("input", "05 仅适用于冻结门诊项目")
    if isinstance(model, ApiyiModel):
        model = RestrictedTransport(model)
    tools = instruments(p, store)
    grants = dict(
        lead=(SELECT.name,),
        analyst=(tools[0].name,),
        topology=tuple(t.name for t in tools[1:4]),
        layout=(tools[4].name,),
    )
    active = tuple(
        replace(
            a,
            tools=grants[a.name],
            read_keys=KEYS,
            prompt="group/" + ("intent_analyst" if a.name == "analyst" else "scale_" + a.name),
        )
        for a in roles()
    )
    standards = STANDARDS | dict(
        topology=CompletionStandard(
            "发布本版整楼构思并说明两类先验取舍。",
            object_schema(operation={"const": "organize"}, brief_revision=POS),
            lambda c: publication(c, "topology", ORGANIZE),
        ),
        layout=CompletionStandard(
            "根据同版概念发布可复核试排或返回具体冲突。",
            object_schema(operation={"const": "compose"}, organization_revision=POS),
            lambda c: completion(c, False),
        ),
    )
    limits.setdefault("history_bytes", 32000)
    return ScaleRuntime(
        model,
        store,
        active,
        tools,
        artifacts=ARTIFACTS | {PARTS: artifact(["groups", "links", "missing"])},
        load_prompt=load_prompt,
        completion_standards=standards,
        task_context=partial(status, store),
        **limits,
    )
