"""Use new metric inputs. Exercise the registered graph without any recorded design output."""

from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from core.store import Store
from mediplan import graph_config
from experiments.archived_app import mediplan
from test_runtime import ScriptedModel, call, finish, reply


def request():
    def box(k):
        return {"polygon": {"exterior": [[k, k], [106-k, k], [106-k, 83-k], [k, 83-k]], "holes": []}}

    return dict(layout_site=dict(boundary=box(0), buildable_areas=[box(5)], units="m", frame="XY east / north",
                                 entrance_anchors=[dict(id="south", point=[47.7, 0], role="patient")]),
                departments={"全科": 5, "眼科": 4}, floors=1, pharmacy=True, lab=True, imaging=False)


def assign(agent, scope):
    return reply(call("delegate", dict(agent=agent, assignment="按实际条件完成委托", task_scope=scope)))


def action(name, **args):
    return reply(call(name, args))


def test_formal_ground_brief_uses_project_counts_and_pending_assumptions(tmp_path):
    db = Store(tmp_path / "ground.sqlite3")
    db.seed({"project": request()})
    scope = dict(operation="draft")
    m = ScriptedModel(assign("analyst", scope),
                      action("program_ground_floor", project_revision=1, expected_revision=0,
                             decision="首层设两科，保留检验及药房。"), finish(), finish())
    state = mediplan(m, db, checkpointer=InMemorySaver()).invoke(
        dict(goal="编制首层任务书", task_type="requirements", task_scope=scope), graph_config(str(uuid4())))
    assert state["status"] == "completed"
    brief = db.read(["design_brief"])["design_brief"][1]
    assert brief["ground_program"]["case"]["departments"] == request()["departments"]
    assert {r["unit_net_m2"]["status"] for r in brief["rooms"]} == {"inferred"}
    assert len({r["unit_net_m2"]["value"] for r in brief["rooms"]}) > 4
    assert brief["open_questions"]
    assert "program_ground_floor" not in m.requests[0][1]


def test_registered_layout18_selection_and_independent_floor_review(tmp_path):
    db = Store(tmp_path / "delivery.sqlite3")
    db.seed({"project": request()})
    m = ScriptedModel(
        assign("analyst", dict(operation="draft")),
        action("program_ground_floor", project_revision=1, expected_revision=0, decision="按两科需求配置"),
        finish(),
        assign("topology", dict(operation="organize", brief_revision=1)),
        action("organize_ground_floor", expected_revision=0, brief_revision=1, decision="按入口分区服务",
               weights={"proximity": 1.2}, mode="reflect"),
        finish(),
        assign("layout", dict(operation="compose", organization_revision=1)),
        action("study_ground_floor", expected_revision=0, organization_revision=1,
               decision="紧凑布置，核对外门", seed=71, count=1),
        action("inspect_ground_study", study_revision=1),
        action("select_ground_floor", study_revision=1, candidate=1, expected_revision=0, decision="采用实测候选"),
        action("measure_floor_layout", revision=1), finish(),
        action("measure_floor_layout", revision=1),
        assign("reviewer", dict(floor_revision=1)),
        action("review_floor_layout", floor_revision=1, expected_revision=0), finish(), finish(),
    )
    g = mediplan(m, db, checkpointer=InMemorySaver())
    state = g.invoke(dict(goal="生成首层并复核", task_type="ground_delivery",
                          task_scope=dict(operation="design", review=True)), graph_config(str(uuid4())))
    assert state["status"] == "completed"
    report = db.read(["floor_review_report"])["floor_review_report"][1]
    floor = db.read(["floor_layout"])["floor_layout"][1]
    assert report["planId"] == floor["delivery"]["geometry_sha256"]
    assert report["indoor"]["patient"]["count"] >= 9
    assert all(r["doorIds"] and r["indoorM"] > 0 for r in report["routes"])
    assert report["sources"]["ground_organization"] == 1
    assert state["completion_result"]["review"]["artifact"]["revision"] == 1
    assert "study_ground_floor" not in m.requests[0][1]
    import pytest
    from tools.ground_handoff import handoff_snapshot
    from tools.reviewer import validate
    from agents.project_context import summary

    snapshot = handoff_snapshot(db)
    assert not snapshot["historical"]
    assert validate(snapshot["scene"])["planId"] == report["planId"]
    assert set(snapshot["analysis"]["journeys"]) == {r["id"] for r in report["routes"]}
    assert snapshot["analysis"]["indoor"] == report["indoor"]
    evidence = summary("floor_review_report", report)
    assert sum(r["count"] for r in evidence["waiting_by_target_first12"]) == report["metrics"]["staff_wait"]
    assert all(r["hall"] and r["target"] for r in evidence["waiting_by_target_first12"])
    total = evidence["coverage"]
    assert total["all_tasks"] == len(report["routes"])
    assert total["excluding_controls"] + report["indoor"]["main_counter"]["count"] == total["all_tasks"]
    contact = evidence["shared_m"][0]
    assert contact["tasks_by_role"] == {k: report["indoor"][k]["count"] for k in ("patient", "staff")}
    assert evidence["shared_m"] == snapshot["analysis"]["shared_m"] == state["completion_result"]["review"]["shared_m"]
    db.commit("edit", key="project", expected_revision=1, value=request() | {"floors": 2})
    assert all(r[2] for r in db.describe(["floor_layout", "floor_review_report", "ground_study"]).values())
    with pytest.raises(ValueError, match="stale"):
        handoff_snapshot(db)
    assert handoff_snapshot(db, 1) == snapshot | {"historical": True}
    with pytest.raises(ValueError, match="Missing"):
        handoff_snapshot(db, 2)


def test_program_scope_uses_one_linked_publication(tmp_path):
    db = Store(tmp_path / "program.sqlite3")
    db.seed({"project": request()})
    scope = dict(operation="program")
    m = ScriptedModel(assign("analyst", scope),
                      action("program_ground_floor", project_revision=1, expected_revision=0,
                             decision="保留首层需求"), finish(), finish())
    g = mediplan(m, db, checkpointer=InMemorySaver())
    state = g.invoke(dict(goal="分层策划", task_type="requirements", task_scope=scope), graph_config(str(uuid4())))
    assert state["status"] == "completed"
    assert state["completion_result"]["artifact"]["key"] == "design_brief"
    assert db.read(["design_brief_draft"])["design_brief_draft"][0] == 0


def test_program_summary_keeps_geometry_out_of_model_context(tmp_path):
    import json

    db = Store(tmp_path / "summary.sqlite3")
    db.seed({"project": request()})
    scope = dict(operation="program")
    m = ScriptedModel(assign("analyst", scope),
                      action("program_ground_floor", project_revision=1, expected_revision=0,
                             decision="保留首层需求"), finish(), finish())
    g = mediplan(m, db, checkpointer=InMemorySaver())
    g.invoke(dict(goal="分层策划", task_type="requirements", task_scope=scope), graph_config(str(uuid4())))
    message = m.requests[2][0][0]["content"]
    context = json.loads(message.split("Current task completion standard: ")[-1])["project_work"]
    assert context["design_brief"]["revision"] == 1
    assert context["design_brief"]["departments"] == request()["departments"]
    assert "schedule" not in json.dumps(context)
    assert len(json.dumps(context)) < 3000


def test_nonlocal_waste_discharge_does_not_suppress_local_edit():
    from copy import deepcopy
    from tools.layout18.repair import eligible_repairs

    plan = dict(rooms=[
        dict(id="rail", box=[0, 0, 8, 3]),
        dict(id="dirty", via="rail", box=[0, 3, 4, 6], kind="waste_handling", sector="rear"),
        dict(id="clean", via="rail", box=[4, 3, 8, 6], kind="storage", sector="rear"),
        dict(id="remote", via="branch", box=[9, 3, 12, 6], kind="waste_handling", sector="rear"),
    ], doors=[dict(id="out", spaces=["rail", "gate"], segment=[[8, 1], [8, 2]])])
    request = dict(lanes={}, transfers=[dict(target=k, exit="out") for k in ("remote", "dirty")])
    original = deepcopy(plan)
    accepted = eligible_repairs(plan, request)
    assert accepted["transfers"] == [dict(target="dirty", exit="out")]
    assert accepted["deferred"] == ["nonlocal_discharge:remote"]
    assert plan == original


def test_explicit_instance_standard_never_accepts_or_crashes_on_a_ground_floor():
    from agents.layout_completion import LAYOUT_COMPLETION
    from core.completion import CompletionContext

    floor = dict(schema_version=2, delivery=dict(checks=dict(eligible=True)))
    scope = dict(operation="revise", brief_revision=1, project_revision=1, topology_revision=1)

    def read(keys):
        return {k: (2, floor) if k == "floor_layout" else (0, None) for k in keys}

    check = LAYOUT_COMPLETION.check(CompletionContext(scope, (), read))
    assert "compose" in check.reason


def test_archive_reselection_rejects_changed_sources(tmp_path):
    import pytest
    from core.tools import ToolError
    from tools.layout18.formal import ground_tools

    db = Store(tmp_path / "restore.sqlite3")
    db.seed({"project": request(), "floor_layout": {"schema_version": 2, "sources": {"project": 1}}})
    db.commit("change", key="project", expected_revision=1, value=request() | {"floors": 2})
    stage = next(t for t in ground_tools(db) if t.name == "reconsider_ground_floor")
    with pytest.raises(ToolError, match="current project"):
        stage.run(dict(floor_revision=1, expected_revision=0, decision="比较历史备选"), db.read)

def test_study_summary_compares_predicted_pairs_without_repeating_room_pages():
    from agents.project_context import summary
    from tools.layout18.formal import STUDY

    counts = dict(total=9, direct=2, adjacent_only=3, remote=4)
    checks = [{"global": counts | {"outcomes": [{"a": "do not send"}]}}]
    item = dict(sources={"project": 1}, plans=[{"rooms": [{"box": [0, 1, 2, 3]}]}],
                method=dict(seed=7, mode="gcn", prediction={"version": "GCN@test"}, model_checks=checks),
                comparison=[dict(candidate=1, staff_wait=3, clean_pairs=1, outpatient_m=83.1, clinics=7)])
    brief = summary(STUDY, item)
    assert brief["model_version"] == "GCN@test"
    assert brief["alternatives"][0]["predicted_access"] == counts
    assert brief["alternatives"][0]["clinics"] == 7
    assert "outcomes" not in str(brief) and "box" not in str(brief)
    item["method"] = dict(seed=7, mode="reconsider", prediction=None)
    assert summary(STUDY, item)["alternatives"][0]["predicted_access"] is None
