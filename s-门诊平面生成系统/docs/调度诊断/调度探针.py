"""离线诊断。返回非零表示至少一个交互预期未满足。所有替身只存在于本进程。"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from orchestration.coordinator import available, coordinate_turn
from orchestration.human_decision import create_decision
from orchestration.mediplan import execute_rhino_coordinate, execute_turn
from tests.test_coordinator import CoordinatorTests
from tests.test_floor_requirements import FloorRequirementsTests


def router(*actions):
    responses = iter(actions)

    def model(config, instructions, data, publish, *, reader):
        return reader(iter([next(responses) + "\n", "测试回复"]), publish)

    return patch("orchestration.coordinator.stream_chat", side_effect=model)


def first_dispatch(goal, message="我选综合医院，约500床", **context):
    # 只记录第一次工具选择。触及专业执行就立即退出，不进行检索。
    class ObservedDispatch(Exception):
        pass

    source = dict(message=message, history=[dict(user=goal, assistant="医院类型和规模？")],
                  client_actions=True, topology_graphs=True, **context)
    def stop(action, *args):
        raise ObservedDispatch(action)

    with router("final"), patch("orchestration.coordinator.invoke_action", side_effect=stop):
        try:
            return execute_rhino_coordinate(source, None, lambda _: None)["action"]
        except ObservedDispatch as outcome:
            return str(outcome)


def local_edit(space_id):
    floor = CoordinatorTests().starting_floor()
    pending = create_decision(dict(question="希望将数量调为多少？", reason="委托人要亲自选数量。",
                                   blocked_action="revise", options=[
                                       dict(label="4 间", effect="按四间核对"),
                                       dict(label="6 间", effect="按六间核对")]),
                              f"只改 {space_id} 的数量，其他空间不变。")
    source = dict(floor=floor, decision_cards=True, pending_decision=pending,
                  decision_answer=dict(id=pending["id"], option_id="1"))
    events = []
    with router("revise", "final"), patch("agents.requirements.actions.ask_json",
                                          return_value={"message": "请指定空间。"}) as specialist:
        reply = execute_rhino_coordinate(source, None, events.append)
    writes = sum(bool((e.get("result") or {}).get("draft")) for e in events)
    return specialist.call_args.args[2], writes, reply.get("decision_acknowledged") == pending["id"]


def reference_receipt():
    floor = CoordinatorTests().starting_floor()
    source = dict(message="查现稿后补核一条规范，仅查阅。", floor=floor)
    clause = dict(id="audit-reference-001", constraint="用于验证回执传递的虚构条目")
    with router("inspect", "retrieve_standards", "final"), patch(
            "agents.requirements.actions.research_scope", return_value=({}, [])), patch(
            "agents.requirements.actions.retrieve_standards", return_value=dict(clauses=[clause])):
        events = []
        _, project = coordinate_turn(None, source, events.append)
    observed = next(e["result"]["standards"] for e in events if e.get("action") == "retrieve_standards"
                    and e.get("event") == "returned")
    return observed["clauses"] == [clause], clause["id"] in json.dumps(project), floor == project["floor"]


def release_by_text():
    fixture = FloorRequirementsTests()
    fixture.setUpClass()
    fixture.setUp()
    fixture.approved_fixture()  # 已核对场地和规范，尚未确认最终配置。
    before = deepcopy(fixture.draft)
    reply = execute_turn(dict(message="开始平面拓扑", floor=fixture.draft), False, lambda _: None)
    return (before["blockers"], reply["coordination"]["action"],
            bool(reply["artifacts"]["floor"]["approvals"].get("release")), before == fixture.draft)


def duplicate_upload():
    fixture = FloorRequirementsTests()
    fixture.setUpClass()
    fixture.setUp()
    base = fixture.draft
    edited = deepcopy(base)
    edited["design_notes"].append(dict(text="保留本轮之前的补充意见", source="建筑师"))
    source = dict(message="沿用草稿，只改一个房间的面积，其他修改保留。", floor=edited,
                  upload=dict(path=base["source"]["name"]))
    events = []
    with router("extract", "final"), patch("agents.requirements.actions.extract_upload",
                                          return_value=dict(status="floor_draft", draft=deepcopy(base))):
        _, state = coordinate_turn(None, source, events.append)
    # 单独读取首轮的可用动作，区分强制提取与模型碰巧选择提取。
    return sorted(available(source, set())), edited["design_notes"][-1] in state["floor"]["design_notes"]


def main():
    outcomes = []

    def check(name, passed, **observed):
        outcomes.append(passed)
        print(json.dumps(dict(check=name, passed=passed, observed=observed), ensure_ascii=False))

    restricted = first_dispatch("先只咨询医院布局，不用拟稿。")
    paraphrase = first_dispatch("医院平面布局先回答问题，别改清单，也别做任何方案。")
    check("同义咨询保留只读意图", restricted == paraphrase == "final", control=restricted, paraphrase=paraphrase)

    research = dict(project=dict(hospital_type="综合医院", scale="约500床"),
                    cases=dict(options=[dict(id="case-1")]), standards=dict(clauses=[dict(id="ref-1")]))
    goal = "按已经调研的医院类型和规模拟首层布局。"
    numeric = first_dispatch(goal, "我选综合医院，约500床", research=research)
    spelled = first_dispatch(goal, "我选综合医院，约五百床", research=research)
    check("同规模的不同写法沿用调研", numeric == spelled == "propose_floor",
          numeric=numeric, spelled=spelled)

    first, writes, ack = local_edit("M01")
    second, _, _ = local_edit("M02")
    check("单项修改的目标传到专业层", first != second, equal_inputs=first == second, keys=sorted(first))
    check("未落实的修改保留待决任务", writes > 0 or not ack, writes=writes, acknowledged=ack)

    got, kept, unchanged = reference_receipt()
    check("只读查规范后留存可供下轮使用的证据", got and kept and unchanged,
          returned=got, in_project=kept, unchanged_floor=unchanged)

    blockers, action, released, unchanged = release_by_text()
    check("仅开始拓扑不会代签配置确认", not released, prior_blockers=blockers,
          action=action, released_in_result=released, source_unchanged=unchanged)

    allowed, kept = duplicate_upload()
    check("附回同一任务书作参考时保留草稿增量", kept, actions=allowed, kept_prior_edit=kept)
    return 0 if all(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
