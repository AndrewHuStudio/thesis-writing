"""Project scale normalization and conservative operation permissions for the coordinator."""

import re

from domain.floor_draft import release_hash
from domain.construction_scale import ordinary_outpatient_request
from domain.quantities import CAPACITY, NUM, number
from domain.project_facts import unapplied
from domain.project_context import measurement_input, topology_summary
from integrations.resources import read_vocabulary
from orchestration.concept_generation import concept_basis, concept_options


FLOOR_REQUIREMENTS_ACTIONS = {"propose_floor", "revise_floor"}
HOSPITAL = re.compile(r"(?:综合性?|专科|儿童|康复|妇幼|中医)?医院|中医院|妇幼保健院|门诊部")
PROFILE_WORDS = re.compile(r"我选择?|选|我想做|项目是|拟建|新建|一所|一家|大约|大概|约|规模|床位数?|日门诊量|面积|设置|[有为是共的\s，,。；;、：:]")
UNIT = re.compile(r"单区|单元|单个诊区|一个诊区|只做.{0,8}(?:科|区)|只(?:布置|设计|试排).{0,8}间")
DRAFT = re.compile(r"拟|编制|编写|起草|整理.{0,6}清单")
QUERY = re.compile(r"(?:只读|仅供讨论)|(?:只|仅)(?:想|要|需|用)?(?:问|了解|咨询|解释|看看|核对|分析|查阅|讨论|回答|查)|(?:先|只)回答")
HOLD = re.compile(r"(?:别|暂缓|暂不|不要|不用|不必|无需|先不|不需要)")
CLAUSES = re.compile(r"[，,。；;！!\n]+")

# These affirmative forms are an execution control. Other wording stays with the
# coordinator and can be resolved through the versioned native confirmation.
ZONE_APPROVAL = re.compile(r"(?:我|现在|请)?(?:已|正式)?(?:确认|批准|同意|采用|选定)"
                           rf"(?:使用)?(?:当前|这张|这个|这版|该版)?(?:第?\s*({NUM})\s*版)?"
                           r"(?:的)?(?:单区)?(?:拓扑|图谱)(?:图|方案)?[，,、\s]*"
                           r"(?:并|并且|请|按它|按这版|据此|直接|开始|按此|按该版本)*"
                           r"(?:生成(?:单区)?(?:平面图?|方案)?|出图)")
FLOOR_APPROVAL = re.compile(r"(?:我|现在|请)?(?:已|正式)?(?:确认|批准|同意)(?:当前|这版|本版)?"
                            r"(?:的)?(?:首层|整层)(?:配置|清单|需求)(?:表|草稿)?[，,、\s]*"
                            r"(?:并|请|可|可以|开始|正式)*(?:交接|移交)(?:给)?(?:空间)?(?:拓扑)?")
DIRECT = re.compile(r"(?:我想|请|帮我|直接|开始|确认|按已确认清单|按这个清单|按当前图谱|按这版)*"
                    r"生成(?:门诊|单区)?(?:平面图?)?")


def profile_answer(state):
    message = (state.get("message") or "").strip()
    return bool(CAPACITY.search(message) and not PROFILE_WORDS.sub("", HOSPITAL.sub("", CAPACITY.sub("", message))))


def prior_goal(state):
    pending = state.get("answered_decision") or {}
    task = state.get("task_state") or {}
    return pending.get("request") or task.get("goal") or next(
        (t["user"] for t in reversed(state.get("history") or []) if t.get("user")), "")


def instructions(text):
    return [clause for clause in CLAUSES.split(text) if clause.strip()]


def affirmative_design(text):
    return any(not (QUERY.search(c) or HOLD.search(c)) and (
        DRAFT.search(c) or re.search(r"(?:请|帮我|先|把|将|只改).{0,20}(?:改|调|增|减|移|删)", c)
        or re.search(r"(?:探索|开始|进入|推演|生成|确认|修改).{0,12}(?:方案|平面|配置|拓扑|关系|图谱|清单)", c))
        for c in instructions(text))


def site_draft_request(text):
    return any(affirmative_design(clause) and re.search(r"(?:拟|编|起草|整理|代写).{0,12}(?:任务书|需求|清单)", clause)
               for clause in instructions(text))


def read_only(text):
    if re.search(r"只读|仅供讨论|只想知道|能否介绍|如何|怎么(?:样)?(?:才能|生成|设计|绘制)|(?:只|仅)(?:需|要|想)?(?:解释|讨论|咨询|查阅|回答)", text):
        return True
    if affirmative_design(text):
        return False
    return bool(QUERY.search(text) or HOLD.search(text) or re.search(r"不(?:出图|生成|修改)|(?:解释|查看|看看|如何|怎么|给.{0,3}思路)", text))


def advice_only_reply(state):
    message = state.get("message") or ""
    previous = state.get("task_state") or {}
    if profile_answer(state):
        goal = prior_goal(state)
        return read_only(goal) or not (affirmative_design(goal) or
                                       previous.get("scope") in {"design", "explore"} and previous.get("remaining"))
    return read_only(message)


def held_actions(state):
    """A mixed request can authorize one design operation while expressly holding another."""
    text = prior_goal(state) if profile_answer(state) else state.get("message") or ""
    held = set()
    for clause in instructions(text):
        if not HOLD.search(clause):
            continue
        if re.search(r"拟稿|清单|草稿|需求表", clause):
            held.update({"revise", "revise_floor", "propose", "propose_floor"})
        if re.search(r"拓扑|关系|图谱", clause):
            held.update({"start_topology", "revise_topology", "confirm_topology"})
        if re.search(r"生成|出图", clause):
            held.update({"generate_plan", "generate_concept"})
    return held


def project_brief_reply(state):
    if not profile_answer(state) or advice_only_reply(state):
        return False
    goal = prior_goal(state)
    return bool(DRAFT.search(goal) and not UNIT.search(goal))


def hospital_scope(state):
    message = state.get("message") or ""
    return not UNIT.search(message) and (profile_answer(state) or bool(re.search(r"医院|首层|整层|门诊一层", message)))


def direct_start(message):
    return bool(DIRECT.fullmatch((message or "").strip().rstrip("。！!.")))


def geometry_options(state):
    if not state.get("floor") or not state.get("topology"):
        return []
    rows = concept_options(state["floor"], state["topology"], read_vocabulary())
    intent = state.get("message") or ""
    if re.search(r"(?:必须|务必|要求|坚持|保留).{0,8}(?:分流|分设走廊)|(?:禁止|不接受|不允许).{0,8}(?:共享|共用)走廊", intent):
        return [dict(row, supported=False, reason="委托要求保留独立流线，现有几何工具仅支持共用走廊。") for row in rows]
    return rows


def authorization(state, action, assignment=None):
    text = (state.get("message") or "").strip().rstrip("。！!.")
    if action == "confirm_topology" and state.get("floor") and FLOOR_APPROVAL.fullmatch(text):
        return dict(action=action, version=state.get("floor_version") or release_hash(state["floor"]))
    if action == "generate_concept":
        graph = state.get("topology") or {}
        choice = (assignment or {}).get("candidate_id") or graph.get("selected")
        if any(row["candidate_id"] == choice and row["supported"] for row in geometry_options(state)):
            return concept_basis(state["floor"], graph, choice)
        return None
    if action == "generate_plan":
        graph = state.get("topology") or {}
        match = ZONE_APPROVAL.fullmatch(text)
        if not state.get("floor") and graph.get("scope") != "floor" and graph.get("checksum") and (match and (not match[1] or number(match[1]) == graph.get("revision"))
                or direct_start(text) and graph["checksum"] == state.get("confirmed_topology")):
            return dict(action=action, version=graph["checksum"])
    return None


def can_handoff(floor):
    if not floor:
        return False
    blockers = floor.get("blockers")
    return isinstance(blockers, list) and (not blockers or blockers == ["请建筑师核对首层配置表并确认交接。"])


def delivered_floor(state):
    floor = state.get("floor") or {}
    release = (floor.get("approvals") or {}).get("release")
    packet = (state.get("topology") or {}).get("floor_packet") or {}
    return bool(release and packet.get("revision") == release and release == release_hash(floor))


def research_tools(state):
    """Grant research tools from the current request, independently of design progress."""
    clauses = [c for c in instructions(state.get("message") or "")
               if not (HOLD.search(c) or re.search(r"不(?:查|搜|找|做调研)", c))]
    lookup = r"查|搜|找|调研|推荐|补充|重试|看看|给我"
    cases = any(re.search(r"案例|先例|参考项目", c) and re.search(lookup, c)
                and (research_refresh(c) or not re.search(r"沿用|只用|已查|之前查|已找到|现有案例", c)) for c in clauses)
    standards = any(re.search(r"规范|条文", c) and re.search(lookup, c) for c in clauses)
    if cases and standards:
        return {"design_research"}
    if cases:
        return {"recommend_cases"}
    return {"retrieve_standards"} if standards else set()


def research_refresh(message):
    return bool(re.search(r"(?:重新|再次|再)(?:查|找|搜|检索|推荐|调研)|重试|补搜|更多案例|新的案例|其他案例", message or ""))


def available(state, used):
    options = {"final", "ask"}
    if any(state.get(key) for key in ("program", "floor", "analysis", "topology", "report", "research", "case_report")):
        options.add("inspect")
    if state.get("selection_only"):
        return options - used
    if measurement_input(state):
        options.add("measure")
    if state.get("upload") and "extract" not in used:
        relation = state.get("attachment_relation")
        if relation is None:
            from agents.requirements.brief_intake import upload_relation
            relation = upload_relation(state)
        if (relation == "first" and state.get("upload_mode") not in {"reference", "skip"}) or state.get("upload_mode") in {"import", "replace", "reanalyze"}:
            return {"extract"}
        if state.get("upload_mode") != "skip":
            options.add("extract")
    if not used & {"recommend_cases", "retrieve_standards", "design_research"}:
        requested = research_tools(state)
        options.update(requested)
        text = state.get("message") or ""
        if not requested and not advice_only_reply(state) and not re.search(
                r"(?:不|无需|别|暂缓|不要|不用|暂不).{0,8}(?:查|搜|调研|检索)", text):
            options.add("design_research")
    if advice_only_reply(state):
        return options - used
    if state.get("client_actions"):
        options.update({"pick_boundary", "pick_site_redline", "pick_setback", "attach_brief"})
        if can_handoff(state.get("floor")) and authorization(state, "confirm_topology") and not delivered_floor(state):
            options.add("confirm_topology")
        ready = (topology_summary(state)["can_generate"] if state.get("topology") else direct_start(state.get("message")))
        limits = state.get("boundary") or state.get("building_setback") or state.get("site_redline")
        if (state.get("program_confirmed") is True and limits and state.get("program")
                and not state.get("floor") and ready and (not state.get("topology") or
                    authorization(state, "generate_plan") or direct_start(state.get("message")))):
            # A bare generation request for an unconfirmed graph can only open its confirmation step.
            options.add("generate_plan")
        from orchestration.task_delivery import artifact_ready
        if any(row["supported"] for row in geometry_options(state)) and not artifact_ready("plan", state):
            options.add("generate_concept")
        if state.get("topology_graphs") is True:
            if not (state.get("has_topology") or state.get("topology")) and (not state.get("floor") or state["floor"].get("spaces")):
                options.add("start_topology")
            if state.get("has_topology") or state.get("topology"):
                options.add("revise_topology")
    if state.get("floor"):
        options.add("revise_floor")
    else:
        options.add("propose_floor")
        if not hospital_scope(state) or ordinary_outpatient_request(state):
            options.add("propose")
    if state.get("program") or state.get("floor"):
        options.add("revise")
    drafting = {"propose", "revise"} | FLOOR_REQUIREMENTS_ACTIONS
    if used & drafting:
        options -= drafting
    if unapplied(state):
        options -= {"start_topology", "revise_topology", "confirm_topology", "generate_concept", "generate_plan"}
    return options - used - held_actions(state)
