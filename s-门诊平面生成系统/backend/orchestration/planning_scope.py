"""Project scale normalization and conservative operation permissions for the coordinator."""

import re
from domain.quantities import CAPACITY, NUM, capacity, number

from domain.floor_draft import release_hash


HOSPITAL = re.compile(r"(?:综合性?|专科|儿童|康复|妇幼|中医)?医院|中医院|妇幼保健院|门诊部")
PROFILE_WORDS = re.compile(r"我选择?|选|我想做|项目是|拟建|新建|一所|一家|大约|大概|约|规模|床位数?|日门诊量|面积|设置|[有为是共的\s，,。；;、：:]")
UNIT = re.compile(r"单区|单元|单个诊区|一个诊区|只做.{0,8}(?:科|区)|只(?:布置|设计|试排).{0,8}间")
DRAFT = re.compile(r"拟|编制|编写|起草|整理.{0,6}清单")
QUERY = re.compile(r"[?？]|(?:吗|么|可否|是否|能否|能不能|可不可以)|(?:只|仅)(?:想|要|需|用)?(?:问|了解|咨询|解释|看看|核对|分析|查阅|讨论|回答|查)|(?:先|只)回答")
HOLD = re.compile(r"(?:别|暂缓|暂不|不要|不用|不必|无需|先不|不需要)")
CLAUSES = re.compile(r"[，,。；;！!\n]+")
GEN = re.compile(r"生成|出图|绘制")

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


def read_only(text):
    if affirmative_design(text):
        return False
    return bool(QUERY.search(text) or HOLD.search(text) or re.search(r"(?:解释|查看|看看|如何|怎么|给.{0,3}思路)", text))


def advice_only_reply(state):
    message = state.get("message") or ""
    previous = state.get("task_state") or {}
    if profile_answer(state):
        goal = prior_goal(state)
        return read_only(goal) or not (affirmative_design(goal) or
                                       previous.get("scope") in {"design", "explore"} and previous.get("remaining"))
    return read_only(message) or previous.get("scope") == "consult" and not affirmative_design(message)


def project_brief_reply(state):
    if not profile_answer(state) or advice_only_reply(state):
        return False
    goal = prior_goal(state)
    return bool(DRAFT.search(goal) and not UNIT.search(goal))


def hospital_scope(state):
    message = state.get("message") or ""
    return not UNIT.search(message) and (profile_answer(state) or bool(re.search(r"医院|首层|整层|门诊一层", message)))


def reuse_for_draft(state):
    """An explicit draft request may resume directly when the supplied project profile matches."""
    prior = state.get("research") or {}
    project = prior.get("project") or {}
    return (project_brief_reply(state) and prior.get("cases") and prior.get("standards")
            and not prior.get("partial") and capacity(project.get("scale")) == capacity(state["message"])
            and project.get("hospital_type") in {m[0] for m in HOSPITAL.finditer(state["message"])})


def direct_start(message):
    return bool(DIRECT.fullmatch((message or "").strip().rstrip("。！!.")))


def authorization(state, action):
    text = (state.get("message") or "").strip().rstrip("。！!.")
    if action == "confirm_topology" and state.get("floor") and FLOOR_APPROVAL.fullmatch(text):
        return dict(action=action, version=state.get("floor_version") or release_hash(state["floor"]))
    if action == "generate_plan":
        graph = state.get("topology") or {}
        match = ZONE_APPROVAL.fullmatch(text)
        if graph.get("scope") == "zone" and graph.get("checksum") and (match and (not match[1] or number(match[1]) == graph.get("revision"))
                or direct_start(text) and graph["checksum"] == state.get("confirmed_topology")):
            return dict(action=action, version=graph["checksum"])
    return None
