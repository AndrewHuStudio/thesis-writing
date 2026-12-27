"""Synthetic replies for local handoff tests only. No organization or floor is authored."""
from copy import deepcopy
from functools import partial
import json

import pytest

from core.model import ApiyiModel, ModelError
from core.artifacts import validate_value
from core.store import Store
from experiments.autonomy_small.formal import check_copy, pipeline
from experiments.autonomy_small.closure import EXAMPLE_DECISION, SHARING
from experiments.campus.schedule import request
from layout_engine.validation import fingerprint
from tools.campus import expand, publish, view
from tools.group_brief import ALL, PROJECT, BRIEF, ORG
from tools.group_design import ARTIFACTS


def capacity():
    return dict(project_revision=1, expected_revision=0, peak_hour=32, dwell_minutes=14,
                escorts=0.6, per_person=1.9, sharing=SHARING,
                adjust=[dict(unit="B", name="综合候诊", area=34, count=1, places=16)],
                decision=json.dumps(dict(project=1, brief=1, basis="规划假设", capacity=[32, 14, 0.6, 1.9],
                                         changes=[["B", "综合候诊", "席位需求"]], pending=[]), ensure_ascii=False))


def test_same_totals_different_route(tmp_path):
    p = expand(request("S"), capacity())
    changed = deepcopy(p)
    assert changed["trips"][0]["stops"][4] == "B02"
    changed["trips"][0]["stops"][4] = "B03"
    original = Store(tmp_path / "original.db")
    altered = Store(tmp_path / "altered.db")
    original.seed({PROJECT: p})
    altered.seed({PROJECT: changed})
    for role in ("lead", "topology", "layout"):
        assert view(original.describe(ALL), role) == view(altered.describe(ALL), role)
    with pytest.raises(ValueError, match=r"project.trips\[0\].stops\[4\]"):
        check_copy(p, altered.read([PROJECT])[PROJECT][1])
    args = dict(project_revision=1, digest=fingerprint(p), decision="离线核验")
    assert publish(args, original.read, inference=False)["problem"] == p
    with pytest.raises(ValueError, match="Frozen schedule changed"):
        altered.publish("wrong-route", key=BRIEF, expected_revision=0, request=args,
                        produce=partial(publish, args, inference=False),
                        validate=partial(validate_value, BRIEF, ARTIFACTS[BRIEF]))
    assert altered.read([BRIEF, ORG]) == {BRIEF: (0, None), ORG: (0, None)}


CONFIRMED = "design_brief@1|project@1|all_recorded|pending=0"


@pytest.mark.parametrize("message,body,change", [
    (CONFIRMED, "", {}),
    ("尚未解决：污物转运不得经过综合候诊。", "", {}),
    (CONFIRMED.replace("brief@1", "brief@2"), "", {}),
    (CONFIRMED.replace("pending=0", "pending=1"), "", {}),
    (CONFIRMED + "，另有一项需要确认", "", {}),
    (CONFIRMED, "另需核对转运通道", {}),
    ("已完成", "", {}),
    (CONFIRMED, "", {"decision": "污物转运不得穿越综合候诊，尚未解决"}),
    (CONFIRMED, "", {"sharing": "须另行商定"}),
    (CONFIRMED, "", {"pending": ["转运限制"]}),
    (CONFIRMED, "", {"note": "隐含要求"}),
    (CONFIRMED, "", {"capacity": [30, 15, 0.7, 1.8]}),
    (CONFIRMED, "", {"brief": 2}),
    (CONFIRMED, "", {"changes": []}),
])
def test_decision_input(monkeypatch, tmp_path, message, body, change):
    from experiments.autonomy_guard.campus import CampusRun
    from experiments.autonomy_guard.guard import NAME, BASE, MARKER
    from tools import clinical_program

    invalid = bool(change or body or message != CONFIRMED)
    params = capacity()
    if "decision" in change or "sharing" in change:
        params.update(change)
    elif change:
        params["decision"] = json.dumps(json.loads(params["decision"]) | change, ensure_ascii=False)
    if invalid:
        monkeypatch.setattr(clinical_program, "predict", lambda mapped: dict(
            model="Frequency", status="scored", candidates=[]))

    requests = []
    frozen = expand(request("S"), capacity())
    turns = [
        ("program_ground_floor", params),
        ("finish", dict(status="completed", message=message)),
        ("delegate", dict(agent="analyst", assignment="核对冻结任务书",
                          task_scope=dict(operation="program"))),
        ("program_ground_floor", dict(project_revision=1, expected_revision=0,
                                      digest=fingerprint(frozen), decision="完整沿用本轮任务书。")),
        ("finish", dict(status="completed", message="任务书核对测试")),
        ("delegate", dict(agent="topology", assignment="核对完整业务行程及空间需求",
                          task_scope=dict(operation="organize", brief_revision=1))),
    ]

    def fake(self, messages, tools, publish_text):
        i = len(requests)
        requests.append(deepcopy(messages))
        if i >= len(turns):
            raise ModelError("offline_test_stop", retryable=True)
        name, args = turns[i]
        assert name in {tool["function"]["name"] for tool in tools}
        call = dict(id=f"test_{i}", type="function", function=dict(name=name, arguments=json.dumps(args)))
        return dict(role="assistant", content=body if i == 1 else "", tool_calls=[call],
                    usage=dict(prompt_tokens=20000, completion_tokens=50, total_tokens=20050))

    monkeypatch.setattr(ApiyiModel, "complete", fake)
    model = ApiyiModel(NAME, "offline-placeholder", base_url=BASE, custom_config=True)
    campus = CampusRun(model, authorized=True)
    with pytest.raises(ValueError, match="Conflicting budget mode"):
        pipeline(tmp_path, 60000, 60000, campus=campus)
    assert not requests
    if invalid:
        with pytest.raises(ValueError, match="Review size.sqlite3"):
            pipeline(tmp_path, campus=campus)
        assert len(requests) == campus.ledger.attempts == 2
        assert campus.ledger.stopped == "sizing_review"
        assert campus.next_stage == "size"
        result = json.loads((tmp_path / "size.json").read_bytes())
        assert result["status"] == "completed"
        assert Store(tmp_path / "size.sqlite3").read([BRIEF])[BRIEF][1]["decision"] == params["decision"]
        assert result["review"]["task_id"] == result["task_id"]
        assert not list(tmp_path.glob("design*")) and not (tmp_path / "transfer.json").exists()
        return
    with pytest.raises((ValueError, ModelError)):
        pipeline(tmp_path, campus=campus)
    assert [r["role"] for r in campus.meter] == [
        "analyst", "analyst", "lead", "analyst", "analyst", "lead", "topology"]
    assert campus.ledger.attempts == len(requests) == 7
    assert campus.ledger.charged == 120300 and campus.ledger.stopped
    assert campus.meter[-1]["usage"] is None
    design = Store(tmp_path / "design.sqlite3")
    sizing = Store(tmp_path / "size.sqlite3")
    source = sizing.read([BRIEF])[BRIEF][1]["problem"]
    transfer = json.loads((tmp_path / "transfer.json").read_bytes())
    assert transfer["source"]["artifact"] == {"key": BRIEF, "revision": 1}
    assert transfer["closure"]["publication"] == transfer["source"]
    assert transfer["closure"]["declaration"] == CONFIRMED
    from checkpoint_storage import PackedCheckpoints
    from experiments.autonomy_small.closure import verify
    from langgraph.checkpoint.sqlite import SqliteSaver
    from mediplan import graph_config

    with SqliteSaver.from_conn_string(str(tmp_path / "size.sqlite3")) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        state = saver.get(graph_config(transfer["source_task"]))["channel_values"]
    assert verify(state, sizing) == transfer["closure"]
    with pytest.raises(ValueError, match="size.evidence"):
        verify(state | {"task_id": "different-task"}, sizing)
    with pytest.raises(ValueError, match="working_context"):
        verify(state | {"working_context": {"pending": ["转运条件待核"]}}, sizing)
    foreign = deepcopy(state)
    foreign["evidence"][0]["arguments"]["peak_hour"] += 1
    with pytest.raises(ValueError, match="decision.capacity"):
        verify(foreign, sizing)
    assert transfer["project_sha256"] == fingerprint(source)
    check_copy(source, frozen)
    check_copy(frozen, design.read([PROJECT])[PROJECT][1])
    brief = design.read([BRIEF])[BRIEF][1]
    check_copy(frozen, brief["problem"])
    contract = json.loads(requests[-1][0]["content"].partition(MARKER)[2])
    assert contract["scope"] == {"operation": "organize", "brief_revision": 1}
    assert {"key": BRIEF, "revision": 1} in contract["handoff"]["artifacts"]
    work = contract["project_work"]
    assert "annotation" not in work and work["revisions"][PROJECT] == 1
    actual = work["frozen_project_r1"]
    assert EXAMPLE_DECISION not in requests[0][0]["content"]
    assert actual["rooms"]["B01"]["places"] == 16
    assert transfer["closure"]["decision"] == json.loads(actual["brief"]["decision"])
    check_copy({k: v for k, v in source.items() if k not in ("campus", "whole_design", "spatial")},
               actual, "topology.project")
    assert work["advisory"]["ranked_access_logits"] == [
        [r["from_id"], r["to_id"], r["logit"]] for r in brief["prediction"]["candidates"]]
    altered = deepcopy(actual)
    altered["trips"][0]["stops"][4] = "B03"
    with pytest.raises(ValueError, match=r"topology.project.trips\[0\].stops\[4\]"):
        check_copy(actual, altered, "topology.project")
    assert design.read([ORG])[ORG] == (0, None)
    assert not (tmp_path / "floor.pdf").exists()


def test_layout_receives_same_programme(monkeypatch, tmp_path):
    """Use the guard team's isolated synthetic tool run, never its data as a design."""
    from experiments.autonomy_guard.test_campus import simulate

    campus, seen = simulate(monkeypatch, tmp_path)
    source = Store(tmp_path / "size").read([BRIEF])[BRIEF][1]["problem"]
    expected = {k: v for k, v in source.items() if k not in ("campus", "whole_design", "spatial")}
    checked = set()
    for row, (contract, _) in zip(campus.meter, seen, strict=True):
        if row["role"] not in ("topology", "layout"):
            continue
        work = contract["project_work"]
        check_copy(expected, work["frozen_project_r1"], row["role"])
        assert work["revisions"][PROJECT] == work["revisions"][BRIEF] == 1
        if row["role"] == "layout":
            assert work["revisions"][ORG] == contract["scope"]["organization_revision"] == 1
            assert {"key": ORG, "revision": 1} in contract["handoff"]["artifacts"]
        checked.add(row["role"])
    assert checked == {"topology", "layout"}
