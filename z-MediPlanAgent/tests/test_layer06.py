"""Synthetic contract checks on disposable data. No API or stored task snapshots."""

from copy import deepcopy

import pytest
from agents.layer_design import runtime, MODE
from core.store import Store
from core.tools import ToolError
from experiments.campus.scale_tasks import programme as task
from mediplan import load_prompt, mediplan
from tools.clinical import conditions
from tools.layered_program import programme, expand
from tools.group_brief import PROJECT, BRIEF
from tools.traffic_intent import internal_rooms


def sample():
    p = task("small")
    b = dict(
        problem=p,
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
        prediction=dict(input_sha256="mock", candidates=[dict(from_id="A02", to_id="B01", logit=20.0)]),
    )
    a = dict(
        concept=dict(
            public=[dict(id="front", parent="main", name="待诊", services=["A", "B", "G", "K"], shape="hall")],
            back=[
                dict(id="clean", parent="front", name="工作", gates=["staff", "logistics"]),
                dict(id="dirty", parent="clean", name="收运", gates=["waste"]),
            ],
            waiting="distribute",
            pitch=8,
            outline="axial",
            near=[],
        ),
        typology_review=dict(pattern="none"),
        review=[dict(id="P1", action="prefer", reason="test")],
    )
    return a, b


@pytest.mark.parametrize("empty", [False, True])
def test_paged_review_requires_returned_pair_for_current_assignment(tmp_path, monkeypatch, empty):
    import json
    from tools.group_brief import ORG

    monkeypatch.setattr("core.runtime.get_stream_writer", lambda: lambda event: None)
    args, b = sample()
    b.update(engine="independent", sources={PROJECT: 1}, criteria={})
    pred = b["prediction"]
    pred.update(model="Frequency", status="scored", feature_protocol="query-path-153-47-12/1",
                selection_counts={}, isolated_node_ids=[])
    pred["candidates"].append(dict(from_id="A01", to_id="B01", logit=1.0))
    for rank, row in enumerate(pred["candidates"], 1):
        row.update(candidate_rank=rank, global_score_rank=rank, relation_category="test",
                   selection_reason="test", status="candidate")
    if empty:
        pred["candidates"] = []
    store = Store(tmp_path / "pages.sqlite3")
    store.seed({PROJECT: b["problem"], BRIEF: b})
    r = runtime(None, store, load_prompt)
    tools = r.registry(r.agents["topology"], False)
    state = dict(agent="topology", task_id="now", completion_type="topology", evidence=[],
                 completion_scope=dict(operation="organize", brief_revision=1))

    def scope():
        return r.scoped_tools(state, tools)

    def execute(name, params):
        step = state.get("steps", 0) + 1
        call = dict(id=f"call-{step}", type="function", function=dict(name=name, arguments=json.dumps(params)))
        state.update(steps=step, turn_id="test", messages=[dict(role="assistant", tool_calls=[call])])
        result = r.execute(state, scope())
        state["evidence"] = result["evidence"]
        return json.loads(result["messages"][0]["content"])

    query = dict(brief_revision=1, offset=0, limit=1)
    assert execute("consult_access", query)["ok"]
    first, = state["evidence"]
    state["evidence"] = [first | dict(task_id="other")]
    assert set(scope()) == {"consult_access", "finish"}
    args.update(brief_revision=1, expected_revision=0, decision="test")
    args["typology_review"].update(reason="test", whole="test", groups="test", inside="test")
    stale = deepcopy(first)
    stale["receipt"]["data"]["brief_revision"] = 2
    state["evidence"].append(stale)
    stale_result = execute("organize_ground_floor", args | dict(review=[]))
    assert not stale_result["ok"], stale_result
    assert not r.task_context(state)["consulted"]
    assert "consult_access" in stale_result["error"]["message"]
    assert store.read([ORG])[ORG][0] == 0
    if empty:
        assert execute("consult_access", query)["ok"]
        assert r.task_context(state)["review_ids_only"] == {}
        assert execute("organize_ground_floor", args | dict(review=[]))["ok"]
        assert r.task_context(state)["completion_check"]["ready"]
        return
    wrong = deepcopy(first)
    wrong["receipt"]["data"]["candidates"]["P1"][0] = "A01"
    state["evidence"].append(wrong)
    assert execute("consult_access", query | dict(offset=1))["ok"]
    assert set(r.task_context(state)["review_ids_only"]) == {"P2"}

    error = execute("organize_ground_floor", args)["error"]
    assert error["code"] == "prediction_page" and error["affected_entities"] == ["P1"]
    assert "consult_access" in error["message"] and store.read([ORG])[ORG][0] == 0
    assert execute("consult_access", query)["ok"]
    assert execute("organize_ground_floor", args)["ok"]
    assert r.task_context(state)["completion_check"]["ready"]
    _, result = store.read([ORG])[ORG]
    review, = result["intent"]["review"]
    assert (review["a"], review["b"], review["action"]) == ("A02", "B01", "prefer")


def test_hierarchy_publishes_without_opening_table():
    a, b = sample()
    original = deepcopy(b)
    intent = programme(a, b, {})
    assert not set(intent) & {"graph", "links", "boxes", "doors"}
    for variant in (0, 1):
        d = expand(intent, b, variant)
        assert set(d["access"]) == b["problem"]["rooms"].keys()
        edges = d["graph"]["relations"]
        assert any(e["type"] == "window" and e["b"] == "A02" for e in edges)
        assert not any(
            e["type"] == "door" and "patient" in e["roles"] and {e["a"], e["b"]} & internal_rooms(b)
            for e in edges
        )
        assert all(e["level"] == "prefer" for e in edges if e["source"] == "Frequency")
        assert any(e["a"] == "dirty" and "waste" in e["roles"] and e["b"] == "G01" for e in edges)
        assert not any(e["a"] == "clean" and "waste" in e["roles"] for e in edges)
    assert b == original


def test_reject_missing_groups_reused_gates_and_privilege_drift():
    a, b = sample()
    a["concept"]["public"][0]["services"].remove("G")
    with pytest.raises(ToolError, match="尚未分配"):
        programme(a, b, {})
    a, b = sample()
    a["concept"]["back"][1]["gates"].append("staff")
    with pytest.raises(ToolError, match="重复"):
        programme(a, b, {})
    a, b = sample()
    i = programme(a, b, {})
    b["problem"]["rooms"]["A02"]["area"] += 1
    with pytest.raises(ToolError, match="房表"):
        expand(i, b)


def test_registry_is_opt_in_and_no_manual_edge_loop(tmp_path, monkeypatch):
    p = task("small")
    store = Store(tmp_path / "fresh.sqlite3")
    store.seed({PROJECT: p})
    monkeypatch.setenv("MEDIPLAN_BUILDING_EXPERIMENT", MODE)
    assert "specialist_layout" in mediplan(None, store).nodes
    r = runtime(None, store, load_prompt)
    assert set(r.agents) == {"lead", "analyst", "topology", "layout"}
    assert set(r.agents["topology"].tools) == {"consult_access", "organize_ground_floor"}
    assert "sections_revision" not in r.tools["organize_ground_floor"].parameters["properties"]
    assert not store.read([BRIEF])[BRIEF][0]


def test_conflict_repair_keeps_rotation_and_changes_only_the_neighbourhood():
    """The triggering pool contained one layout and eight rotation/reflection choices."""
    from core.workspace import ACCEPTANCE
    import json
    from layout_engine.validation import measure

    f = ACCEPTANCE / "06-1223" / "small"
    if not (f / "audit.json").exists():
        pytest.skip("requires the local 06 acceptance snapshots")
    load = lambda path: json.loads(path.read_bytes())
    r = load(f / "audit.json")
    p = load(f / "input.json")["project"]
    handoff = load(f / "repair/handoff.json")
    i = handoff["floor"]["intent"]
    assert r["accepted"]
    assert not measure(p, i, handoff["floor"]["plan"])["errors"]
    changes = []
    for record in r["search"]:
        base = None
        for e in record["solver"]["events"]:
            q = e["position"]
            if "state" not in q:
                continue
            if "neighbourhood" in e:
                for key in e["neighbourhood"]["fixed"]:
                    assert q["state"][key] == base["state"][key]
                changes.append(e["neighbourhood"]["changed_rooms"])
            elif e["gaps"]:
                base = q
    assert changes and 0 < len(changes[0]) < len(p["rooms"])
    last = r["search"][-1]["solver"]["events"][-1]
    assert last["repair"][0]["accepted"] and last["repair"][0]["scope"] == 0
    q = last["position"]
    changed = {k for k in p["rooms"] if q["boxes"][k] != handoff["floor"]["plan"]["boxes"][k]}
    assert changed == set(last["repair"][0]["changed"]) and len(changed) == 4


def test_room_target_can_move_and_safety_settings_remain_binding():
    from layout_engine.programme_area import policy, effective

    a, b = sample()
    p = b["problem"]
    rec = policy(p)
    q = effective(p, rec)
    assert q["rooms"]["B01"]["places"] == p["rooms"]["B01"]["places"]
    assert q["rooms"]["B01"]["area"] < p["rooms"]["B01"]["area"]
    assert q["rooms"]["A04"]["area"] == p["rooms"]["A04"]["area"]
    assert q["layout_site"] == p["layout_site"] and q["trips"] == p["trips"]
    large = task("large")
    goal = policy(large)
    assert goal["lobby"]["minimum"] <= 140 < goal["lobby"]["target"] == 200
    goal["rooms"]["G02"]["minimum"] = 1
    with pytest.raises(ValueError):
        effective(large, goal)


def test_main_can_also_be_an_explicit_hall_identifier():
    a, b = sample()
    a["concept"]["public"][0]["id"] = "main"
    a["concept"]["public"].append(
        dict(id="distribution", parent="main", services=[], name="接入段", shape="gallery")
    )
    a["concept"]["back"][0]["parent"] = "main"
    design = programme(a, b, {})
    assert design["parents"]["distribution"] == "main"
    assert design["gates"]["main"] == "main"
    a["review"][0]["id"] = "PRIOR-A"
    with pytest.raises(ToolError, match="PRIOR-A"):
        programme(a, b, {})


def test_partition_freezes_disjoint_rooms_and_retiles_an_unserved_gap():
    from layout_engine.layer_patch import retile

    boxes = {"a": [0, 0, 3, 4], "b": [4, 0, 7, 4], "fixed": [0, 4, 7, 7]}
    row = dict(
        plan=dict(boxes=boxes, doors=[]),
        gaps=[dict(spaces=["a", "b"], outline=[[3, 0], [4, 0], [4, 4], [3, 4], [3, 0]], holes=[])],
    )
    sizes = {k: dict(area=7, short=2, cap=30) for k in boxes}
    g = dict(relations=[dict(type="door", level="must", id="access", a="a", b="fixed")])
    result = retile(g, sizes, row, 7.8, 123, 0.3)
    assert result["status"] in {"FEASIBLE", "OPTIMAL"}
    after = result["position"]["boxes"]
    assert after["fixed"] == boxes["fixed"]
    assert after["a"][2] == after["b"][0] and len(result["changed"]) == 1
    assert boxes["a"][2] == 3 and boxes["b"][0] == 4
    for k in ("a", "b"):
        sizes[k]["cap"] = 11
    assert retile(g, sizes, row, 7.8, 123, 0.3)["status"] == "INFEASIBLE"


@pytest.mark.parametrize("label", ["medium", "large"])
def test_replayed_tool_does_not_approve_real_project(label):
    from core.workspace import ACCEPTANCE
    from layout_engine.validation import measure
    from layout_engine.programme_area import policy
    import json

    f = ACCEPTANCE / "06-1223" / label
    rec = f / "layout-replay.json"
    if not rec.exists():
        pytest.skip("requires the local 06 replay")
    load = lambda path: json.loads(path.read_bytes())
    run = load(rec)
    project = load(f / "input.json")["project"]
    real = load(f / ("cold-failure.json" if label == "large" else "repair-failure.json"))
    end = load(f / ("cold/end.json" if label == "large" else "repair/end.json"))
    assert end["versions"]["floor_layout"] == 0 and not real["accepted"]
    assert run["same"] is True and real["intent"]["binding"] == run["source_binding"]
    data = run["study"]
    assert data["intent"]["area_policy"] == policy(project)
    candidate = data["trials"][0]
    actual = measure(project, data["intent"], candidate["plan"])
    assert not actual["errors"] and actual["plan_id"] == run["geometry"]
    assert set(actual["legs"]) == {q["id"] for q in project["trips"]}
    assert all(d["id"] in actual["verified"] for d in candidate["plan"]["doors"])
    if label == "large":
        actions = data["search"][-1]["solver"]["events"][-1]["repair"]
        assert [e["scope"] for e in actions[-2:]] == ["partition", "span"]
        assert all(e["accepted"] for e in actions[-2:])
        assert actual["posts"]["max_bay"] <= 8.6 + 1e-6
    corrupt = deepcopy(candidate["plan"])
    corrupt["doors"] = [d for d in corrupt["doors"] if d["kind"] != "window"]
    assert measure(project, data["intent"], corrupt)["errors"]
