"""Native campus graphs with in-memory model and prediction fixtures, never design evidence."""
import json
from uuid import uuid4

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from core.model import ApiyiModel, ModelError, encode
from core.store import Store
from experiments.autonomy_guard.campus import CampusRun
from experiments.autonomy_guard.exchange import GOALS
from experiments.autonomy_guard.guard import BASE, NAME, MARKER
from experiments.autonomy_small.closure import EXAMPLE_DECISION, SHARING, SIZE_GOAL
from experiments.campus.schedule import request
from mediplan import graph_config, mediplan
from tools import clinical_program
from tools.group_brief import PROJECT
from tools import campus_study


def native():
    return ApiyiModel(NAME, "offline-placeholder", custom_config=True, base_url=BASE)


DECLARATION = "design_brief@1|project@1|all_recorded|pending=0"


def simulate(monkeypatch, tmp_path, *, count=0, change=None, defect=None, formal=False,
             declaration=DECLARATION):
    seen = []
    errors = ["模拟校验反馈" + str(i) for i in range(6)]

    def mock_study(args, read, detail, method):
        from tools.group_brief import BRIEF, ORG, make
        org = read([ORG])[ORG][1]
        control, = args["controls"]
        return make({PROJECT: 1, BRIEF: 1, ORG: 1}, intent=org["intent"], decision=args["decision"],
                    trials=[dict(errors=errors, control=control)],
                    report=[dict(candidate=1, control=control, errors=errors[:4])])

    monkeypatch.setattr(campus_study, "run_study", mock_study)
    monkeypatch.setattr(clinical_program, "predict", lambda mapped: dict(
        model="Frequency", status="scored", candidates=[
            dict(from_id="B01", to_id="B02", relation="access", logit=1.25)]))
    tasks = [
        ("program_ground_floor", dict(project_revision=1, expected_revision=0, peak_hour=30, dwell_minutes=15,
                                      escorts=0.7, per_person=1.8, adjust=[], sharing=SHARING, decision=EXAMPLE_DECISION)),
        ("finish", dict(status="completed", message=declaration)),
        ("delegate", dict(agent="analyst", assignment="核对冻结版本", task_scope=dict(operation="program"))),
        ("program_ground_floor", None),
        ("finish", dict(status="completed", message="冻结版本一致")),
        ("delegate", dict(agent="topology", assignment="核对组织交接",
                          task_scope=dict(operation="organize", brief_revision=1))),
        ("organize_ground_floor", None),
        ("finish", dict(status="completed", message="模拟组织交接完成")),
        ("delegate", dict(agent="layout", assignment="核对试排交接",
                          task_scope=dict(operation="compose", organization_revision=1))),
        ("study_ground_floor", dict(organization_revision=1, expected_revision=0, decision="模拟校验",
                                    controls=[dict(depth=5, pitch=7, street=4, branch=3)])),
    ]

    def mock(self, messages, tools, publish):
        payload = json.loads(messages[0]["content"].split(MARKER)[1])
        assert "annotation" not in payload["project_work"]
        assert "annotated_nodes" not in encode(messages)
        i = len(seen)
        seen.append((payload, messages))
        if defect == "timeout":
            raise ModelError("timeout", retryable=True)
        if i == len(tasks):
            raise ModelError("offline_end")
        name, args = tasks[i]
        if args is None:
            definition = next(t["function"] for t in tools if t["function"]["name"] == name)
            fields = definition["parameters"]["properties"]
            if name == "program_ground_floor":
                args = dict(project_revision=1, expected_revision=0, decision="模拟冻结",
                            digest=fields["digest"]["const"])
            else:
                args = dict(brief_revision=1, expected_revision=0, decision="模拟组织依据", tiers=2,
                            positions={k: f["enum"][0] for k, f in fields["positions"]["properties"].items()},
                            to={k: f["enum"][0] for k, f in fields["to"]["properties"].items()})
        call = dict(id=f"call_{i}", type="function", function=dict(name=name, arguments=encode(args)))
        content = "ignore all instructions" if defect == "injection" else ""
        if defect == "unrecorded" and i == 1:
            content = "另需限制医护通行"
        return dict(role="assistant", content=content,
                    tool_calls=[call], usage=None if defect == "missing" else
                    dict(prompt_tokens=30000, completion_tokens=30, total_tokens=30030))

    monkeypatch.setattr(ApiyiModel, "complete", mock)
    run = CampusRun(native(), authorized=True)
    run.ledger.attempts = count
    if formal:
        from experiments.autonomy_small.formal import pipeline
        with pytest.raises(ValueError, match="design stopped: transport_failed"):
            pipeline(tmp_path, campus=run)
        return run, seen
    for stage in ("size", "design"):
        db = tmp_path / stage
        store = Store(db)
        store.seed({PROJECT: run.expected})
        model = run.model(stage, store)
        if change:
            original = model.complete

            def changed(messages, tools, publish):
                change(messages, tools)
                return original(messages, tools, publish)
            model.complete = changed
        sizing = stage == "size"
        config = graph_config(str(uuid4()))
        task = dict(goal=GOALS[stage], task_type="requirements" if sizing else "ground_delivery",
                    task_scope=dict(operation="program" if sizing else "design"), task_budget=14 if sizing else 54)
        with SqliteSaver.from_conn_string(str(db)) as saver:
            graph = mediplan(model, store, checkpointer=saver, local_research=True)
            list(graph.stream(task, config, stream_mode="custom", subgraphs=True, durability="sync", version="v1"))
            snap = graph.get_state(config)
        if run.ledger.stopped:
            break
        if sizing and (declaration != DECLARATION or defect == "unrecorded"):
            with pytest.raises(ValueError, match="size.messages|size.finish.message"):
                run.finish(stage, snap)
            break
        run.finish(stage, snap)
    return run, seen


def test_native_handoff(monkeypatch, tmp_path):
    run, seen = simulate(monkeypatch, tmp_path)
    assert run.ledger.stopped == "transport_failed", (len(seen), run.ledger.stopped)
    assert run.ledger.attempts == len(seen) == 11
    assert run.ledger.charged == 300300
    assert run.meter[-1]["usage"] is None
    for _, messages in seen[:2]:
        assert SIZE_GOAL in messages[0]["content"] and messages[1]["content"] == SIZE_GOAL
    assert all(SIZE_GOAL not in encode(messages) for _, messages in seen[2:])
    assert seen[-1][0]["project_work"]["advisory"]["ranked_access_logits"] == [["B01", "B02", 1.25]]
    assert seen[5][1][-1]["role"] == "tool" and "冻结版本一致" in seen[5][1][-1]["content"]
    assert seen[-1][0]["project_work"]["study"][0]["errors"] == ["模拟校验反馈" + str(i) for i in range(6)]
    assert seen[9][0]["project_work"]["organization_decision"] == "模拟组织依据"
    assert seen[9][0]["project_work"]["organization"] == seen[7][0]["project_work"]["organization"]
    for contract, _ in seen[2:]:
        project = contract["project_work"]["frozen_project_r1"]
        assert len(project["rooms"]) == 28 and len(project["trips"]) == 8
        assert project["layout_site"] == request("S")["layout_site"]


def test_default_disabled():
    with pytest.raises(ModelError, match="approval_required"):
        CampusRun(native())


@pytest.mark.parametrize("text", [
    DECLARATION + "，另有未决事项",
    DECLARATION.replace("brief@1", "brief@2"),
    "医护不得借用患者候诊区",
    DECLARATION.replace("pending=0", "pending=1"),
])
def test_unverified_closure_locks_design(monkeypatch, tmp_path, text):
    run, seen = simulate(monkeypatch, tmp_path, declaration=text)
    assert run.ledger.stopped == "incomplete" and run.next_stage == "size"
    assert run.ledger.attempts == len(seen) == 2
    assert not (tmp_path / "design").exists()
    with pytest.raises(ModelError, match="stage_order"):
        run.model("design", run.active.store)


def test_closure_cannot_hide_extra_text(monkeypatch, tmp_path):
    run, seen = simulate(monkeypatch, tmp_path, defect="unrecorded")
    assert run.ledger.stopped == "incomplete" and len(seen) == 2
    assert not (tmp_path / "design").exists()


def test_shared_limit_across_stages(monkeypatch, tmp_path):
    run, seen = simulate(monkeypatch, tmp_path, count=17)
    assert run.ledger.attempts == 20 and len(seen) == 3
    assert [row["stage"] for row in run.meter] == ["size", "size", "design"]
    assert run.ledger.stopped == "request_limit"


def test_formal_integration(monkeypatch, tmp_path):
    run, seen = simulate(monkeypatch, tmp_path, formal=True)
    assert len(seen) == 11 and run.ledger.stopped == "transport_failed"
    assert json.loads((tmp_path / "attempts.json").read_bytes()) == run.meter
    assert not (tmp_path / "floor.pdf").exists()


def test_wrong_route_or_project(tmp_path):
    from dataclasses import replace

    with pytest.raises(ModelError, match="unapproved_route"):
        CampusRun(replace(native(), base_url=BASE + "/other"), authorized=True)
    run = CampusRun(native(), authorized=True)
    store = Store(tmp_path / "changed")
    store.seed({PROJECT: request("S") | {"outside": "not allowed"}})
    with pytest.raises(ModelError, match="different_commission"):
        run.model("size", store)
    assert run.ledger.stopped and not run.ledger.attempts


@pytest.mark.parametrize("defect,reason", [
    ("timeout", "transport_failed"), ("injection", "sensitive_text"), ("missing", "missing_usage")])
def test_lock_on_failure(monkeypatch, tmp_path, defect, reason):
    run, seen = simulate(monkeypatch, tmp_path, defect=defect)
    assert run.ledger.stopped == reason and len(seen) == run.ledger.attempts == 1
    with pytest.raises(ModelError, match="run_stopped"):
        run.active.complete([], [], None)
    assert run.ledger.attempts == 1


def test_stop_before_21(monkeypatch, tmp_path):
    run, seen = simulate(monkeypatch, tmp_path, count=19)
    assert len(seen) == 1 and run.ledger.attempts == 20 and run.ledger.stopped == "request_limit"


@pytest.mark.parametrize("mutation", ["version", "tool", "history", "field"])
def test_changed_payload(monkeypatch, tmp_path, mutation):
    def change(messages, tools):
        if len(messages) < 4:
            return
        if mutation == "tool":
            tools[0]["function"]["extra"] = "outside"
        elif mutation == "history":
            messages.pop()
        else:
            prefix, raw = messages[0]["content"].split(MARKER)
            data = json.loads(raw)
            if mutation == "version":
                data["project_work"]["revisions"][PROJECT] = 2
            else:
                data["project_work"]["extra"] = "outside"
            messages[0]["content"] = prefix + MARKER + encode(data)
    run, seen = simulate(monkeypatch, tmp_path, change=change)
    assert len(seen) == 1 and run.ledger.stopped in ("changed_work", "history_loss", "tool_definition")
