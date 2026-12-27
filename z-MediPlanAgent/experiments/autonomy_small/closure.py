"""A sizing attestation references published facts. It cannot add requirements."""
import json

SHARING = "沿用原委托，不新增共享或通行授权。"
EXAMPLE_DECISION = json.dumps(dict(project=1, brief=1, basis="规划假设",
                                   capacity=[30, 15, 0.7, 1.8], changes=[], pending=[]),
                              ensure_ascii=False, separators=(",", ":"))
SIZE_GOAL = (
    "根据原始委托编制首层任务书，保留全部需求、来向和行程，明确容量假设。"
    f"program_ground_floor 的 sharing 必须精确填写“{SHARING}”。"
    'decision 只填一个 JSON 字符串，模板为 {"project":P,"brief":N,"basis":"规划假设",'
    '"capacity":[H,D,E,A],"changes":[],"pending":[]}。变量替换为数字。'
    "project 填 project_revision，brief 填 expected_revision 加一。basis 固定为规划假设。"
    "capacity 依次填本次实际 peak_hour、dwell_minutes、escorts、per_person。"
    "changes 依次对应 adjust，每项填 [单元代号,原房名,依据]，依据按实际变化只填"
    "“席位需求”“净面积需求”或“席位与净面积需求”。不改房间数量，不填无变化的调整。"
    "pending 是未决事项数组，只有空数组允许交接。不能添加其他字段或说明。"
    "所有已确认条件均须在原委托或本版正式字段中有据可查。有未决、无法表达或不能核实的业务限制时，"
    "用 finish 的 blocked 或 needs_input 状态并写明原因，不得声明完成。"
    "每次只调用工具，助手正文留空。仅在确认全部条件已记录且没有未决事项后，"
    "调用 finish，status 为 completed，message 只能写 design_brief@N|project@1|all_recorded|pending=0，"
    "将 N 替换为成功发布回执中的任务书版本号，不加其他内容。"
)


def verify_decision(params, raw):
    """Only the existing commission and typed tool parameters can supply conditions."""
    if params["sharing"] != SHARING:
        raise ValueError("size.program.sharing: additional or unclear sharing conditions")
    try:
        decision = json.loads(params["decision"], object_pairs_hook=unique_fields)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("size.program.decision: unverified text or invalid JSON") from exc
    if not isinstance(decision, dict) or decision.get("pending") != []:
        raise ValueError("size.program.decision.pending: unresolved or missing")
    changes = []
    for i, edit in enumerate(params["adjust"]):
        rows = raw["units"][edit["unit"]]["rows"]
        original = next((r for r in rows if r["name"] == edit["name"]), None)
        if not original or original["count"] != edit["count"]:
            raise ValueError(f"size.program.adjust[{i}]: changed commission")
        basis = "与".join(label for field, label in (("places", "席位"), ("area", "净面积"))
                         if original[field] != edit[field])
        if not basis:
            raise ValueError(f"size.program.adjust[{i}]: no change")
        changes.append([edit["unit"], edit["name"], basis + "需求"])
    capacity = [params[k] for k in ("peak_hour", "dwell_minutes", "escorts", "per_person")]
    expected = dict(project=params["project_revision"], brief=params["expected_revision"] + 1,
                    basis="规划假设", capacity=capacity, changes=changes, pending=[])
    if decision.keys() != expected.keys():
        raise ValueError("size.program.decision: missing or extra fields")
    for field, value in expected.items():
        if decision[field] != value or (field in ("project", "brief") and type(decision[field]) is not int):
            raise ValueError(f"size.program.decision.{field}: differs from publication")
    if any(type(n) not in (int, float) for n in decision["capacity"]):
        raise ValueError("size.program.decision.capacity: invalid number")
    return decision


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate fields")
    return dict(pairs)


def verify(state, store):
    """Validate against the active sizing snapshot before unlocking design."""
    from experiments.campus.schedule import request
    from tools.campus import expand
    from tools.group_brief import PROJECT, BRIEF, PROGRAM, current

    if (state.get("agent") != "analyst" or state.get("status") != "completed"
            or state.get("completion_type") != "requirements"
            or state.get("completion_scope") != {"operation": "program"}):
        raise ValueError("size.status: unresolved or incomplete")
    if state.get("working_context") or state.get("handoff_context") or state.get("parent_task_id"):
        raise ValueError("size.working_context: unverified notes")
    rev, _, stale = store.describe([BRIEF])[BRIEF]
    ref = dict(artifact=dict(key=BRIEF, revision=rev), sources={PROJECT: 1})
    if (not rev or stale or state.get("completion_result") != ref
            or current(store.read, BRIEF, rev)["sources"] != ref["sources"]):
        raise ValueError("size.completion_result: stale or mismatched publication")
    raw = request("S")
    if store.read([PROJECT])[PROJECT] != (1, raw):
        raise ValueError("size.project: source differs from S")
    publications = [row for row in state["evidence"] if row.get("artifact") == ref["artifact"]
                    and row["task_id"] == state["task_id"] and row["agent"] == "analyst"
                    and row["tool"] == PROGRAM.name and row["receipt"]["ok"] is True
                    and row["receipt"]["data"] == ref["artifact"]]
    if len(publications) != 1:
        raise ValueError("size.evidence: no unique current-task publication")
    params = publications[0]["arguments"]
    decision = verify_decision(params, raw)
    brief = current(store.read, BRIEF, rev)
    if (params["expected_revision"] != rev - 1 or params["project_revision"] != 1
            or expand(raw, params) != brief["problem"] or params["decision"] != brief["decision"]
            or params["sharing"] != brief["sharing"]):
        raise ValueError("size.evidence: published programme differs from this task")
    messages = state["messages"]
    for index, row in enumerate(messages):
        if row["role"] == "assistant" and row.get("content") not in (None, ""):
            raise ValueError(f"size.messages[{index}].content: unverified text")
    assistant, tool = messages[-2:]
    call, = assistant["tool_calls"]
    args = json.loads(call["function"]["arguments"], object_pairs_hook=unique_fields)
    receipt = json.loads(tool["content"], object_pairs_hook=unique_fields)
    expected = dict(status="completed", message=f"design_brief@{rev}|project@1|all_recorded|pending=0")
    if (assistant["role"] != "assistant" or call["function"]["name"] != "finish"
            or args != expected or state.get("result") != expected["message"]):
        raise ValueError("size.finish.message: missing, wrong revision or additional content")
    if (tool["role"] != "tool" or receipt["tool"] != "finish" or receipt["ok"] is not True
            or not call["id"] == tool["tool_call_id"] == receipt["call_id"]
            or receipt["data"] != expected | {"completion": ref}):
        raise ValueError("size.finish.receipt: inconsistent call or completion")
    return dict(publication=ref, decision=decision, program_call=publications[0]["call_id"],
                finish_call=call["id"], declaration=expected["message"])
