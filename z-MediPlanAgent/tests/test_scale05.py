"""Protocol checks only. No use of a live database, hosted model or designer fixture."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agents.scale_design import (
    MODEL,
    MODE,
    KEYS,
    safe_payload,
    target,
    runtime,
    typology,
    usage,
    RestrictedTransport,
)
from core.model import ModelError
from core.store import Store
from core.tools import ToolError
from experiments.campus.run import frozen
from experiments.campus.scale_tasks import programme, validate_task
from mediplan import mediplan, load_prompt
from tools.group_brief import PROJECT, BRIEF, ORG, STUDY
from tools.concept_design import study
from tools.traffic_draft import needs
from tools.traffic_intent import internal_rooms


@pytest.mark.parametrize(
    "label,source,rooms,trips", [("small", "S", 18, 7), ("medium", "M", 46, 11), ("large", "M", 88, 15)]
)
def test_blank_inputs_and_registry(tmp_path, monkeypatch, label, source, rooms, trips):
    monkeypatch.setenv("MEDIPLAN_BUILDING_EXPERIMENT", MODE)
    p = programme(label)
    validate_task(label, p)
    assert len(p["rooms"]) == rooms and len(p["trips"]) == trips
    assert p["layout_site"] == frozen(source)["layout_site"]
    assert (label == "large") == (p == frozen("M"))
    store = Store(tmp_path / (label + ".sqlite3"))
    store.seed({PROJECT: p})
    graph = mediplan(None, store)
    assert "specialist_reviewer" not in graph.nodes
    r = runtime(None, store, load_prompt)
    assert set(r.agents) == {"lead", "analyst", "topology", "layout"}
    assert r.tools["select_ground_floor"].publishes == "floor_layout"
    assert "typology_review" in r.tools["organize_ground_floor"].parameters["required"]
    assert "concept" in r.tools["organize_ground_floor"].parameters["required"]
    assert "pursue" not in r.tools["study_ground_floor"].parameters["properties"]
    assert all(n == int(key == PROJECT) for key, (n, v) in store.read(KEYS).items())
    a = r.agents["analyst"]
    state = dict(
        agent=a.name, completion_type="requirements", completion_scope=dict(operation="program"), evidence=[]
    )
    assert set(r.scoped_tools(state, r.registry(a, False))) == {"program_ground_floor", "finish"}
    safe_payload([load_prompt(a.prompt), r.task_context(state)], [t.definition() for t in r.tools.values()])


def test_no_cross_case_data_or_source_in_prior():
    values = typology()
    assert [v["hall_branches"] for v in values.values()] == [1, 2, 3]
    assert [v["cycles"] for v in values.values()] == [0, 1, 1]
    safe_payload([values], [])
    for x in (
        "polygon_px",
        "annotation.json",
        "train_annotation",
        "C:\\Users\\private",
        "https://private.invalid",
    ):
        with pytest.raises(ValueError):
            safe_payload([x], [])


def test_transport_never_sends_unapproved_data(monkeypatch):
    fake = SimpleNamespace(name=MODEL, base_url="https://tokease.cn/v1", complete=Mock())
    monkeypatch.delenv("MEDIPLAN_SCALE_RUN", raising=False)
    transport = RestrictedTransport(fake)
    with pytest.raises(ModelError):
        transport.complete([], [], None)
    with pytest.raises(ModelError):
        transport.complete(["annotation.json"], [], None)
    fake.complete.assert_not_called()
    fake.base_url = "https://other.invalid/v1"
    with pytest.raises(ValueError):
        target(fake)


def test_access_does_not_infer_patient_entry_to_work_rooms():
    p = programme("large")
    b = dict(
        problem=p,
        clinical=dict(rooms={}, requirements=[]),
        patient_destinations=["B05"],
        staff_only=["H04", "Z05", "Z07"],
    )
    assert "patient" in needs(b)["B05"]
    assert "patient" not in needs(b)["H04"]
    assert internal_rooms(b) == set(b["staff_only"])
    with pytest.raises(ToolError, match="B05"):
        usage(dict(levels={"patient@main": {}}), p, b)


def test_unmodified_or_exhausted_studies_cannot_be_repeated():
    last = dict(trials=[dict(errors=["enclosure"])], sources={ORG: 1}, intent=dict(binding="a"))
    org = dict(engine="independent", sources={}, intent=dict(binding="a"))
    rows = {STUDY: (1, last), ORG: (2, org)}
    read = lambda keys: {k: rows[k] for k in keys}
    with pytest.raises(ToolError, match="确有变化"):
        study(dict(organization_revision=2), read, revision_feedback=True)
    rows[STUDY] = (2, last)
    org["intent"]["binding"] = "b"
    with pytest.raises(ToolError, match="确有变化"):
        study(dict(organization_revision=2), read, revision_feedback=True)


def test_incomplete_draft_produces_access_feedback_not_permission_denied(tmp_path, monkeypatch):
    from tools.traffic_sections import PARTS
    from tools.traffic_draft import blank
    from tools.clinical import conditions

    p = programme("small")
    b = dict(
        problem=p,
        engine="independent",
        sources={PROJECT: 1},
        criteria={},
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
        prediction=dict(model="none", status="disabled", budget=0, candidates=[]),
    )
    d = blank(b, 1)
    store = Store(tmp_path / "fresh.sqlite3")
    store.seed({PROJECT: p, BRIEF: b, PARTS: d})
    r = runtime(None, store, load_prompt)
    tools = r.registry(r.agents["topology"], False)
    state = dict(
        agent="topology",
        completion_type="topology",
        completion_scope=dict(operation="organize", brief_revision=1),
        evidence=[],
    )
    assert set(r.scoped_tools(state, tools)) == {"consult_access", "finish"}
    query = dict(brief_revision=1)
    data = tools["consult_access"].run(query)
    state["evidence"] = [
        dict(agent="topology", tool="consult_access", arguments=query, receipt=dict(ok=True, data=data))
    ]
    after = r.scoped_tools(state, tools)
    assert "organize_ground_floor" in after
    assert "access_feedback" in r.task_context(state)
    with pytest.raises(ToolError) as err:
        after["organize_ground_floor"].run(dict(brief_revision=1, sections_revision=1), store.read)
    assert err.value.code == "access"
    assert not store.read([ORG])[ORG][0]
