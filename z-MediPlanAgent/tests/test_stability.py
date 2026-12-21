"""Use frozen project inputs and the real graph. Only the model decisions are scripted."""

import json
from uuid import uuid4
from zipfile import ZipFile

from langgraph.checkpoint.memory import InMemorySaver

from core.store import Store
from experiments.performance_run import INPUT
from mediplan import graph_config
from experiments.archived_app import mediplan
from test_ground_design import action, assign
from test_runtime import ScriptedModel, finish


def project(tmp_path, key):
    with ZipFile(INPUT) as z:
        design = json.loads(z.read(key + ".json"))
    db = Store(tmp_path / "isolated.sqlite3")
    db.seed({k: design[k] for k in ("project", "design_brief", "ground_organization", "floor_layout")})
    return db


def run(db, model, task_type="ground_delivery", **scope):
    graph = mediplan(model, db, checkpointer=InMemorySaver())
    return graph.invoke(dict(goal="核实并交付", task_type=task_type, task_scope=scope or
                             dict(operation="design", review=True)), graph_config(str(uuid4())))


def receipts(state):
    return [json.loads(m["content"]) for m in state["messages"] if m["role"] == "tool"]


def test_f_wrong_explore_rejected_before_specialist_or_writes(tmp_path):
    db = project(tmp_path, "F")
    wrong = dict(operation="explore", project_revision=1, brief_revision=1)
    model = ScriptedModel(assign("layout", wrong), finish("blocked"), finish("blocked"))
    state = run(db, model)
    first = receipts(state)[0]
    assert not first["ok"] and "compose" in first["error"]["message"]
    assert "organization_revision" in first["error"]["message"]
    assert not state["continuations"]
    assert db.read(["ground_study"])["ground_study"] == (0, None)


def replay(db, model, **saved):
    """Restore the Lead decision point, using the same record shape as pre-fix checkpoints."""
    graph = mediplan(model, db, checkpointer=InMemorySaver())
    config = graph_config(uuid4().hex)
    graph.invoke(dict(goal="恢复设计", task_type="ground_delivery", task_scope=dict(operation="design", review=True)),
                 config, interrupt_before=["choose"])
    graph.update_state(config, saved, as_node="intake")
    return graph.invoke(None, config)


def test_f_current_publication_does_not_mask_unresolved_layout(tmp_path):
    db = project(tmp_path, "F")
    with ZipFile(INPUT) as z:
        report = json.loads(z.read("F.json"))["review"]
    db.seed({"floor_review_report": report})
    binding = db.read(["floor_layout"])["floor_layout"][1]["delivery"]
    rev = binding["study_revision"]

    def row(role, tool, key=None, data=None, **args):
        ref = {"key": key, "revision": rev if key == "ground_study" else 1}
        return dict(agent=role, tool=tool, arguments=args, task_id=role, call_id=tool,
                    receipt=dict(ok=True, data=data or ref), **({"artifact": ref} if key else {}))

    items = [row("layout", "study_ground_floor", "ground_study"),
             row("layout", "inspect_ground_study", study_revision=rev,
                 data=dict(comparison=[dict(candidate=binding["candidate"])])),
             row("layout", "select_ground_floor", "floor_layout"),
             *(row(role, "measure_floor_layout", revision=1, data={"assessment_sha256": binding["assessment_sha256"]})
               for role in ("layout", "lead")),
             row("reviewer", "review_floor_layout", "floor_review_report")]
    child = dict(agent="layout", status="blocked", scope=dict(operation="explore", project_revision=1,
                 brief_revision=1), read_only=False, resume_from=None, notes={}, references=[], publications=items[0:3:2])
    state = replay(db, ScriptedModel(finish(), finish("blocked")), evidence=items, continuations={"layout": child})
    assert state["status"] == "blocked"
    assert "layout" in receipts(state)[0]["error"]["message"]


def test_joint_explore_retains_advisory_rights_only(tmp_path):
    from experiments.layout07_cases import commission
    case = commission()
    db = Store(tmp_path / "joint.sqlite3")
    db.seed({"project": case["project"], "design_brief": case["brief"]})
    scope = dict(project_revision=1, brief_revision=1)
    model = ScriptedModel(assign("layout", scope | {"operation": "explore"}),
                          action("explore_layout_options", **scope, expected_revision=0, decision="比较方案"),
                          finish(), finish())
    state = mediplan(
        model, db, checkpointer=InMemorySaver()).invoke(dict(goal="联合试排", task_type="conversation"),
                                                       graph_config(uuid4().hex))
    assert receipts(state)[0]["data"]["status"] == "completed"
    assert "study_ground_floor" not in model.requests[1][1]
    assert db.read(["layout_options"])["layout_options"][1]["comparison"]
    assert db.read(["floor_layout"])["floor_layout"] == (0, None)


def test_b_reject_stale_review_at_dispatch(tmp_path):
    db = project(tmp_path, "B")
    db.commit("revision", key="floor_layout", expected_revision=1, value=db.read(["floor_layout"])["floor_layout"][1])
    model = ScriptedModel(assign("reviewer", dict(floor_revision=1)), finish("blocked"), finish("blocked"))
    state = run(db, model)
    first = receipts(state)[0]
    assert not first["ok"] and "floor_revision=2" in first["error"]["message"]
    assert not state["continuations"]


def test_crash_b_old_parallel_scope_cannot_be_reused_or_promoted(tmp_path):
    db = project(tmp_path, "B")
    db.commit("r2", key="floor_layout", expected_revision=1, value=db.read(["floor_layout"])["floor_layout"][1])
    previous = dict(agent="reviewer", scope={"floor_revision": 1}, status="blocked", read_only=True,
                    notes={}, publications=[], references=[], resume_from=None)
    model = ScriptedModel(action("delegate", agent="reviewer", assignment="请发布报告", resume_from="old"),
                          finish("blocked"), finish("blocked"))
    state = replay(db, model, continuations={"old": previous})
    first = receipts(state)[0]
    assert not first["ok"] and "floor_revision=2" in first["error"]["message"]
    assert "resume_from" in first["error"]["message"]
    assert state["continuations"] == {"old": previous}
    assert db.read(["floor_review_report"])["floor_review_report"] == (0, None)




def test_current_readonly_worker_must_be_replaced_not_resumed(tmp_path):
    db = project(tmp_path, "B")
    previous = dict(agent="reviewer", scope={"floor_revision": 1}, status="blocked", read_only=True,
                    notes={}, publications=[], references=[], resume_from=None)
    model = ScriptedModel(action("delegate", agent="reviewer", assignment="继续审查", resume_from="old"),
                          assign("reviewer", dict(floor_revision=1)),
                          action("review_floor_layout", expected_revision=0, floor_revision=1), finish(),
                          finish("blocked"))
    state = replay(db, model, continuations={"old": previous})
    assert receipts(state)[0]["error"]["code"] == "readonly_continuation"
    assert state["continuations"]["old"] == previous
    new = receipts(state)[1]["data"]
    assert new["status"] == "completed" and not state["continuations"][new["task_id"]]["read_only"]
    assert new["artifacts"] == [dict(key="floor_review_report", revision=1)]


def test_parallel_scope_rejects_floor_before_launch(tmp_path):
    db = project(tmp_path, "B")
    jobs = [dict(agent="reviewer", task_scope=scope, assignment="核对")
            for scope in ({"floor_revision": 1}, {"schedules": ["area_schedule"]})]
    state = run(db, ScriptedModel(action("delegate_parallel", assignments=jobs), finish("blocked")))
    assert not state["continuations"] and not receipts(state)[0]["ok"]


def test_b_query_delivers_versioned_denominators_and_separate_area_scopes(tmp_path):
    db = project(tmp_path, "B")
    with ZipFile(INPUT) as z:
        data = json.loads(z.read("B.json"))
    db.seed({"floor_review_report": data["review"]})
    keys = ["design_brief", "floor_layout", "floor_review_report"]
    model = ScriptedModel(action("read_state", keys=keys), finish())
    state = run(db, model, "read_state", keys=keys)
    assert state["status"] == "completed"
    values = state["completion_result"]["indicators"]
    brief = values["design_brief"]
    assert brief["net_m2"] == 1039.007 and brief["target_gross_m2"] == 1706.03
    assert brief["room_count"] == 53 and brief["room_types"] == 55 and brief["department_count"] == 2
    floor = values["floor_layout"]
    assert floor["space_count"] == 73 and floor["consultations"] == {"眼科": 4, "全科": 5}
    assert floor["footprint_m2"] == 2233.5424
    report = values["floor_review_report"]
    assert report["revision"] == report["sources"]["floor_layout"] == 1
    assert report["coverage"] == dict(all_tasks=76, excluding_controls=67, main_counter_controls=9, skipped=0)
    assert report["indoor"]["patient"] == {"count": 9, "meanM": 96.676, "maxM": 107.973}
    assert report["longest_patient"]["indoorM"] == 107.973
    assert report["staff_wait"]["count"] == 5 and report["staff_wait"]["sample"] == 43
    assert report["clean_pairs"]["count"] == report["clean_pairs"]["sample"] == 2
    assert len(report["clean_pairs"]["routes"]) == 2 and "emergency" in report["not_evaluated"]
    assert "m²" not in report["unit"]
    assert all(db.describe(keys)[key][0] == 1 for key in keys)


def test_model_can_only_offer_eligible_continuation_ids():
    from agents.decision_context import project_request, CONTRACT

    contract = dict(task_type="ground_delivery", scope=dict(operation="design", review=True),
                    project_work={"continuations": [dict(task_id="old", can_resume_report=False)]},
                    resumable_assignments=[dict(task_id="old"), dict(task_id="writable")])
    delegate = dict(function=dict(name="delegate", parameters={"properties": {"resume_from": {"type": "string"}}}))

    def projected():
        msg = dict(role="system", content="Lead" + CONTRACT + json.dumps(contract))
        return project_request([msg, dict(role="user", content="审查")], [delegate])[1][0]["function"]

    assert projected()["parameters"]["properties"]["resume_from"] == {"enum": ["writable"]}
    contract["resumable_assignments"].pop()
    assert "resume_from" not in projected()["parameters"]["properties"]
    assert "resume_from" in delegate["function"]["parameters"]["properties"]


def test_inspect_does_not_conflate_current_report_with_delivered_task(tmp_path):
    from agents.commission import delivery_state
    db = project(tmp_path, "B")
    with ZipFile(INPUT) as z:
        db.seed({"floor_review_report": json.loads(z.read("B.json"))["review"]})
    old = dict(agent="lead", status="completed", completion_type="ground_delivery",
               completion_scope=dict(operation="design", review=True), work_id="original",
               completion_result=dict(artifact=dict(key="floor_layout", revision=1),
                                      review=dict(artifact=dict(key="floor_review_report", revision=1))))
    before = delivery_state(db, old)
    assert before["report_current"] and before["delivery_current"]
    assert before["findings"] > 0
    assert not delivery_state(db, old | {"status": "blocked"})["delivery_current"]
    db.commit("external edit", key="floor_layout", expected_revision=1, value=db.read(["floor_layout"])["floor_layout"][1])
    updated = delivery_state(db, old)
    assert not updated["report_current"] and not updated["delivery_current"]
    assert updated["findings"] is None and updated["versions"]["floor_layout"]["revision"] == 2


def test_readback_for_c_distinguishes_room_rows_spaces_and_waste_routes(tmp_path):
    from tools.ground_metrics import measurement_summary

    db = project(tmp_path, "C")
    with ZipFile(INPUT) as z:
        db.seed({"floor_review_report": json.loads(z.read("C.json"))["review"]})
    keys = ["design_brief", "floor_layout", "floor_review_report"]
    model = ScriptedModel(action("read_state", keys=keys), finish())
    state = run(db, model, "read_state", keys=keys)
    actual = state["completion_result"]
    text = actual["measurement_summary"]
    assert "首层任务书 r1" in text and "清单 70 行" in text and "房间 67 间" in text
    assert "诊室" in text and "内科 5 间" in text
    assert "空间对象 " + str(len(db.read(["floor_layout"])["floor_layout"][1]["plan"]["rooms"])) + " 个" in text
    assert "报告 r1 对应平面 r1" in text
    assert "接触净物的污物任务" in text and "共线" in text and "主服务台对照" in text
    seen = [messages[0]["content"] for messages, _ in model.requests]
    assert "清单 70 行" not in seen[0] and "清单 70 行" in seen[-1]
    assert measurement_summary({}) == ""
    assert "报告" not in measurement_summary({"design_brief": actual["indicators"]["design_brief"]})
    report = actual["indicators"]["floor_review_report"]
    absent = dict(report, indoor={}, clean_pairs=dict(sample=0, count=None), staff_wait=dict(sample=0, count=None),
                  shared_m=[], longest_patient=None)
    unavailable = measurement_summary({"floor_review_report": absent})
    assert "接触净物的污物任务未评估" in unavailable and "None" not in unavailable
    assert "患者室内完整任务未评估" in unavailable
