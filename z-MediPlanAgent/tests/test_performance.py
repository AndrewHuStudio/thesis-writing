"""Validate performance accounting and application-layer optimisations."""

from experiments.performance_metrics import overlap_seconds, actions


def test_parallel_time_and_nested_delegation():
    assert overlap_seconds([(5, 7), (0, 6), (1, 2), (10, 11)]) == 8
    events = [
        dict(kind="model_finished", task_id="a", agent="lead", usage={}),
        dict(kind="model_finished", task_id="b", agent="layout", usage={}),
        dict(kind="tool_result", task_id="b", receipt=dict(tool="read_artifact", ok=True)),
        dict(kind="tool_result", task_id="a", receipt=dict(tool="delegate", ok=True)),
    ]
    rows = actions(events)
    assert [r["tools"] for r in rows] == [["delegate"], ["read_artifact"]]


def test_storage_roundtrip_and_legacy_reads():
    import pytest
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
    from checkpoint_storage import PackedCheckpoints

    original = JsonPlusSerializer()
    codec = PackedCheckpoints(original)
    payload = {"evidence": [{"id": i, "result": "rooms" * 150} for i in range(30)]}
    raw = original.dumps_typed(payload)
    packed = codec.dumps_typed(payload)
    assert len(packed[1]) < len(raw[1]) // 5
    assert codec.loads_typed(raw) == codec.loads_typed(packed) == payload
    assert codec.dumps_typed({"x": 1}) == original.dumps_typed({"x": 1})
    for corrupt in (packed[1][:-4], packed[1]+b"abc", bytes(5)):
        with pytest.raises(ValueError):
            codec.loads_typed((packed[0], corrupt))


def test_reopen_pause_and_resume_after_compression(tmp_path):
    from uuid import uuid4
    from langgraph.checkpoint.sqlite import SqliteSaver
    from core.store import Store
    from mediplan import continue_graph, graph_config, mediplan
    from checkpoint_storage import PackedCheckpoints
    from test_runtime import ScriptedModel, call, finish, reply
    path = tmp_path / "checkpoint.sqlite3"
    store = Store(path)
    store.seed({"project": {"letter": "约束" * 1000}})
    model = ScriptedModel(reply(call("read_state", {"keys": ["project"]})), finish())
    cfg = graph_config(str(uuid4()))
    with SqliteSaver.from_conn_string(str(path)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(model, store, checkpointer=saver)
        graph.invoke(dict(goal="只读项目，保留以下条件。" + "保留诊室及药房。" * 160, task_type="read_state", task_scope={"keys": ["project"]},
                          task_budget=1), cfg)
        state = graph.get_state(cfg)
        assert state.values["stop_reason"] == "task_budget"
        assert saver.conn.execute("select count(*) from checkpoints where type != 'msgpack'").fetchone()[0]
    with SqliteSaver.from_conn_string(str(path)) as saver:
        saver.serde = PackedCheckpoints(saver.serde)
        graph = mediplan(model, store, checkpointer=saver)
        _, command = continue_graph(graph.get_state(cfg), None, additional_steps=1)
        result = graph.invoke(command, cfg)
        assert result["status"] == "completed"
        assert result["evidence"][0]["receipt"]["data"]["project"]["revision"] == 1
        assert len(list(graph.get_state_history(cfg))) > 3


def test_path_reuse_excludes_changed_obstacles_and_endpoints():
    from shapely import box
    from tools.layout_geometry.routes import visible_path, _visible_path

    _visible_path.cache_clear()
    surface = box(0, 0, 9, 9)
    a, b = (1, 4), (8, 4)
    path = visible_path(surface, a, b)
    path.clear()
    assert visible_path(box(0, 0, 9, 9), a, b) == [a, b]
    assert _visible_path.cache_info().hits == 1
    assert visible_path(surface-box(4, 0, 5, 9), a, b) is None
    assert len(visible_path(surface-box(4, 1, 5, 7), a, b)) == 4
    assert visible_path(surface, a, (12, 4)) is None
    assert _visible_path.cache_info().misses == 4


def test_reassessment_revalidates_dependencies_and_protects_results(monkeypatch):
    from tools.layout17 import agents
    from tools.layout18.formal import assess
    from core.tools import ToolError
    import pytest

    calls = []

    def measure(brief, case, floor, org):
        calls.append((brief, case, floor, org))
        return [], {"hospital": {"ok": bool(floor["doors"])}}, []

    monkeypatch.setattr(agents, "reassess", measure)
    floor = dict(case={"x": 1}, plan=dict(doors=[1]), organization={}, sources={"design_brief": 7})
    result = assess({}, floor)
    result["hospital"]["ok"] = False
    assert assess({}, floor)["hospital"]["ok"] and len(calls) == 1
    assess({}, floor, phase=("review", 1))
    assess({}, floor, phase=("review", 2))
    assess({"area": 4}, floor)
    assess({}, floor | {"sources": {"design_brief": 8}})
    assess({}, floor | {"organization": {"entrance": 2}})
    assert len(calls) == 6
    for _ in range(2):
        with pytest.raises(ToolError):
            assess({}, floor | {"plan": {"doors": []}})
    assert len(calls) == 8


def test_current_scope_summaries_and_filtered_findings():
    from zipfile import ZipFile
    import json
    from types import SimpleNamespace
    import pytest
    from experiments.performance_run import INPUT
    from agents.project_context import project_context
    from agents.analyst import ANALYST
    from agents.lead import LEAD
    from agents.topology import TOPOLOGY
    from tools.reviewer.publication import find_issues, REPORT_KEY
    from core.tools import ToolError

    with ZipFile(INPUT) as z:
        case = json.loads(z.read("F.json"))
    report = case["review"]
    values = {k: case[k] for k in ("project", "design_brief", "ground_organization", "floor_layout")}
    values[REPORT_KEY] = report
    roles = {r.name: r for r in (LEAD, ANALYST, TOPOLOGY)}
    stale = set()
    store = SimpleNamespace(describe=lambda keys: {k: (int(k in values), values.get(k), k in stale) for k in keys})
    def context(role, scope):
        return project_context(store, roles, dict(agent=role, completion_scope=scope))
    a = context("analyst", {"operation": "program"})
    assert REPORT_KEY not in a
    assert a["project"]["site"]["exclusions"] == 1
    assert a["design_brief"]["vertical"]["1"] == case["design_brief"]["ground_program"]["case"]["departments"]
    t = context("topology", {"operation": "organize"})
    assert t["design_brief"]["required"] == [["调剂药房", "取药窗口"]]
    assert "links" in t["ground_organization"]
    assert "floor_layout" not in t
    l = context("lead", {"keys": [REPORT_KEY]})
    assert l[REPORT_KEY]["metrics"]["staff_wait"] == report["metrics"]["staff_wait"]
    assert set(l) == {REPORT_KEY}
    rows = find_issues(store, dict(revision=1, code="staff_wait"))
    assert rows["count"] == sum(i["code"] == "staff_wait" for i in report["issues"])
    for r in rows["items"]:
        original = report["issues"][r["index"]]
        assert original["owner"] == r["owner"] and original["bounds"] == r["bounds"]
        assert original["routeIds"] == r["routeIds"]
    stale.add(REPORT_KEY)
    assert context("lead", {"keys": [REPORT_KEY]})[REPORT_KEY] == dict(revision=1, stale=True)
    with pytest.raises(ToolError):
        find_issues(store, dict(revision=1))


def test_specialist_projection_retains_current_query_and_user_memory():
    from agents.decision_context import project_request
    from core.model import encode
    from mediplan import load_prompt

    context = {"task_type": "layout", "scope": {"operation": "compose", "organization_revision": 2},
               "project_work": {"floor_layout": {"revision": 3, "stale": False}}}
    def system():
        return dict(role="system", content=load_prompt("layout")+"\n\nCurrent task completion standard: "+encode(context))
    data = dict(artifact={"key": "floor_layout", "revision": 2}, path=["plan", "rooms"], offset=0,
                items=["old_coordinates"]*200)
    item = dict(role="tool", tool_call_id="x", content=encode(dict(tool="read_artifact", data=data, ok=True)))
    history = [system(), {"role": "user", "content": "完整保留眼科"}, {"role": "assistant", "content": "旧版记录"},
               item, {"role": "assistant", "content": "保留旧版，参考原始数据"}, item | {"tool_call_id": "y"}]
    definitions = [dict(function=dict(name=k)) for k in ("finish", "read_artifact", "generate_layout",
                                                          "study_ground_floor", "inspect_ground_study")]
    messages, tools = project_request(history, definitions)
    assert messages[1:3] == history[1:3] and messages[-2:] == history[-2:]
    assert "old_coordinates" not in messages[3]["content"] and "historical" in messages[3]["content"]
    assert "old_coordinates" in history[3]["content"] and messages[3]["tool_call_id"] == "x"
    assert [d["function"]["name"] for d in tools] == ["finish", "read_artifact", "study_ground_floor",
                                                       "inspect_ground_study"]
    context["scope"]["operation"] = "revise"
    history[0] = system()
    assert project_request(history, definitions) == (history, definitions)


def test_knowledge_search_projection_preserves_page_lookup_and_read_evidence():
    from agents.decision_context import previous_read
    from core.model import encode, decode
    hit = dict(record_id="authoritative", title="候诊", kind="rule", pages=[5], content="条款" * 800,
               reliability={"status": "待核实"})
    payload = dict(index_generation="v1", results=[hit], warnings=["需要核实"])
    msg = dict(role="tool", content=encode(dict(ok=True, tool="search_professional_knowledge", data=payload)))
    ref = decode(previous_read(msg, {})["content"])["data"]
    assert len(encode(ref)) < len(msg["content"]) / 2
    assert ref["results"][0]["pages"] == [5] and ref["results"][0]["record_id"] == "authoritative"
    assert ref["warnings"] == payload["warnings"] and ref["index_generation"] == "v1"
    evidence = msg | {"content": encode(dict(ok=True, tool="read_knowledge_evidence", data=payload))}
    assert previous_read(evidence, {}) == evidence


def test_batched_predictions_split_cache_hits_and_validate_each_input(monkeypatch, tmp_path):
    from tools.layout18 import relations
    import json
    from experiments.performance_run import INPUT
    from zipfile import ZipFile
    import pytest

    with ZipFile(INPUT) as archive:
        case = json.loads(archive.read("F.json"))["design_brief"]["ground_program"]["case"]
    monkeypatch.setattr(relations, "CACHE", tmp_path)
    seen = []

    def score(inputs, **kwargs):
        seen.extend(inputs)
        return [{"topology": top} for top, limit in inputs]

    monkeypatch.setattr(relations, "score_batch", score)
    monkeypatch.setattr(relations, "_checked_prediction",
                        lambda c, model, top, raw: {"same": top == raw["topology"]})
    global_input = relations.projection(case)
    data = {"topology": global_input, "result": {"topology": global_input}}
    path = relations.cache_path(global_input, "Frequency")
    path.write_text(json.dumps({"data": data, "sha256": relations.digest(data)}))
    main, local = relations.predict_groups(case, "Frequency")
    assert main["same"] and list(local) == list(case["departments"])
    assert all(v["same"] and k == v["clinic"] for k, v in local.items())
    assert len(seen) == len(local) and all(n > 0 and top != global_input for top, n in seen)
    path.write_text(json.dumps({"data": data, "sha256": "invalid"}))
    with pytest.raises(ValueError, match="integrity"):
        relations.predict_groups(case, "Frequency")


def test_measured_summary_separates_openings_and_envelope():
    from agents.project_context import summary
    from experiments.performance_run import INPUT
    import json
    from zipfile import ZipFile
    with ZipFile(INPUT) as archive:
        floor = json.loads(archive.read("B.json"))["floor_layout"]
    row = summary("floor_layout", floor, "layout")
    assert row["opening_kinds"]["window"] == 7
    assert row["door_count"] == 88
    assert row["plan_metrics"]["outside_m2"] == row["plan_metrics"]["collisions"] == 0
    assert row["plan_metrics"]["reachable"] == row["rooms"]
    assert row["clinic_count"] == {"全科": 5, "眼科": 4}
    assert "segment" not in row and "points" not in row


def test_raw_access_is_available_on_demand_without_losing_paging():
    from agents.decision_context import CONTRACT, project_request
    from core.model import encode, decode
    ctx = dict(task_type="ground_delivery", scope={"operation": "design"},
               project_work={"floor_layout": {"revision": 2, "stale": False}})
    system = dict(role="system", content="role"+CONTRACT+encode(ctx))
    user = {"role": "user", "content": "按原始证据回答"}
    tools = [dict(function=dict(name=name)) for name in ("read_state", "read_artifact", "finish")]
    def projected(tool, data):
        return project_request([system, user, dict(role="tool", tool_call_id="1",
                                content=encode(dict(ok=True, tool=tool, data=data)))], tools)
    def names(definitions):
        return [t["function"]["name"] for t in definitions]
    reply, definitions = projected("measure_floor_layout", {"revision": 2})
    assert names(definitions) == ["read_state", "finish"]
    assert decode(reply[-1]["content"])["project_work"] == ctx["project_work"]
    assert decode(reply[-1]["content"])["data"] == {"revision": 2}
    assert "read_artifact" in names(projected("read_state", {"floor_layout": {"revision": 2}})[1])
    assert "read_artifact" in names(projected("read_artifact", {"next_offset": 20})[1])
    ctx["task_type"] = "conversation"
    system["content"] = "role"+CONTRACT+encode(ctx)
    assert projected("read_state", {})[1] == tools


def test_readiness_only_after_scoped_receipt_and_current_version(tmp_path):
    from agents.project_context import readiness
    from core.store import Store
    from core.completion import READ_STATE
    store = Store(tmp_path/"current.sqlite3")
    store.seed({"project": {"floors": 1}})
    scope = {"keys": ["project"]}
    state = dict(completion_scope=scope, evidence=[])
    assert not readiness(store, READ_STATE, state)["ready"]
    state["evidence"] = [dict(tool="read_state", receipt={"ok": True, "data": {"project": {"revision": 1}}})]
    assert readiness(store, READ_STATE, state)["ready"]
    store.commit("update-project", key="project", expected_revision=1, value={"floors": 2})
    assert not readiness(store, READ_STATE, state)["ready"]


def test_open_site_offers_existing_clinical_vocabulary_without_making_choices():
    from agents.project_context import project_summary
    from tools.layout16.analyst import CANDIDATES
    from experiments.performance_run import fixture
    open_site = project_summary(fixture("E")[1]["project"])
    assert open_site["department_vocabulary"] == CANDIDATES
    assert "departments" not in open_site["project_inputs"]
    assert round(open_site["site"]["buildable_m2"]) == 9912
    locked = project_summary(fixture("F")[1]["project"])
    assert "department_vocabulary" not in locked
    assert round(locked["site"]["buildable_m2"]) == 28791
    assert project_summary({"layout_site": {"boundary": None}})["site"] == "unverified"


def test_present_circulation_counts_as_journeys_and_exclude_prior_worksheet():
    from agents.project_context import summary
    from experiments.performance_run import INPUT
    from zipfile import ZipFile
    import json
    with ZipFile(INPUT) as archive:
        case = json.loads(archive.read("B.json"))
    report = summary("floor_review_report", case["review"])
    floor = summary("floor_layout", case["floor_layout"])
    assert "staff_wait" not in floor["plan_metrics"]
    assert "waste_public" not in floor["plan_metrics"]
    assert report["unit"]["staff_wait"] == "staff_routes_crossing_waiting"
    assert report["unit"]["clean_pairs"] == "waste_routes_contacting_logistics"
    assert report["metrics"]["clean_pairs"] == report["findings"]["clean_soiled_contact"]


def test_last_three_distinct_current_pages_stay_visible_for_candidate_comparison():
    from agents.decision_context import CONTRACT, project_request
    from core.model import encode, decode
    contract = dict(task_type="layout", scope=dict(operation="compose"),
                    project_work={"ground_study": dict(revision=3, stale=False)})
    messages = [dict(role="system", content="role"+CONTRACT+encode(contract)),
                dict(role="user", content="比较实测候选")]
    for i, plan in enumerate([0, 1, 0, 2]):
        messages.append(dict(role="assistant", content="", tool_calls=[{"id": str(i)}]))
        data = dict(artifact=dict(key="ground_study", revision=3), path=["plans", plan],
                    offset=18, items=[{"key": "metrics", "value": str(plan)*2300}])
        messages.append(dict(role="tool", tool_call_id=str(i),
                             content=encode(dict(ok=True, tool="read_artifact", data=data))))
    model, _ = project_request(messages, [])
    pages = [decode(row["content"])["data"] for row in model if row["role"] == "tool"]
    assert pages[0]["reference_only"]
    assert [p["path"][-1] for p in pages if "items" in p] == [1, 0, 2]


def test_candidate_tradeoffs_do_not_imply_a_single_winner():
    from agents.project_context import study_summary
    study = dict(method={"seed": 1}, sources={"ground_organization": 1},
                 comparison=[dict(candidate=1, staff_wait=7, outpatient_m=101.92),
                             dict(candidate=2, staff_wait=12, outpatient_m=87.68)])
    rows = study_summary(study)["alternatives"]
    assert rows[0]["above_minimum"] == {"outpatient_m": 14.24, "staff_wait": 0}
    assert rows[1]["above_minimum"] == {"outpatient_m": 0, "staff_wait": 5}
    assert "chosen" not in study and "above_minimum" not in study["comparison"][0]


def test_repeat_report_query_requires_this_turns_current_read_before_showing_metrics():
    from types import SimpleNamespace
    from zipfile import ZipFile
    import json
    from agents.lead import LEAD
    from agents.project_context import project_context
    from experiments.performance_run import INPUT
    from mediplan import COMPLETION_STANDARDS

    with ZipFile(INPUT) as z:
        report = json.loads(z.read("B.json"))["review"]
    key = "floor_review_report"
    store = SimpleNamespace(describe=lambda keys: {key: (1, report, False)},
                            read=lambda keys: {key: (1, report)}, published_history=lambda *args: [])
    state = dict(agent="lead", completion_type="read_state", completion_scope={"keys": [key]}, evidence=[])
    def context():
        return project_context(store, {"lead": LEAD}, state, standards=COMPLETION_STANDARDS)
    assert "metrics" not in context()[key]
    assert not context()["completion_check"]["ready"]
    state["evidence"].append(dict(agent="lead", tool="finish", receipt=dict(ok=False)))
    assert "metrics" not in context()[key]
    state["evidence"].append(dict(agent="lead", tool="read_state",
                                  receipt=dict(ok=True, data={key: dict(revision=1, stale=False)})))
    snapshot = context()
    assert snapshot["completion_check"]["ready"]
    assert snapshot[key]["metrics"]["staff_wait"] == report["metrics"]["staff_wait"]
    assert snapshot[key]["coverage"]["all_tasks"] == len(report["routes"])
    assert snapshot[key]["coverage"]["all_tasks"] > snapshot[key]["indoor"]["patient"]["count"]
    assert "路径总数" in snapshot["reading"] and "患者路径" in snapshot["reading"]
    state["evidence"].clear()
    assert "metrics" not in context()[key]


def test_lead_sees_only_active_scopes_with_permissions_for_current_review():
    from agents.project_context import continuation_summary
    from agents.lead import LEAD

    def assignment(revision, readonly, previous=None):
        return dict(agent="reviewer", status="blocked", read_only=readonly, resume_from=previous,
                    scope={"floor_revision": revision}, notes={"private": "omit"})
    state = {"continuations": {"base": assignment(1, True), "parallel": assignment(1, True, "base"),
                               "current": assignment(2, False), "superseded": assignment(1, False),
                               "other": assignment(2, False) | {"agent": "unrelated"}}}
    info = continuation_summary(state, LEAD, {"floor_layout": {"revision": 2, "stale": False}})
    rows = {r["task_id"]: r for r in info}
    assert set(rows) == {"parallel", "current", "superseded"}
    assert rows["parallel"]["read_only"] and not rows["parallel"]["matches_current_floor"]
    assert not rows["superseded"]["matches_current_floor"]
    assert not rows["current"]["read_only"] and rows["current"]["matches_current_floor"]
    assert rows["current"]["scope"] == {"floor_revision": 2}
    assert all("notes" not in r for r in info)
    stale = continuation_summary(state, LEAD, {"floor_layout": {"revision": 2, "stale": True}})
    assert not any(r["matches_current_floor"] for r in stale)
    assert continuation_summary({}, LEAD, {}) == []


def test_grouped_patient_journeys_use_only_patient_targets_and_retain_route_evidence():
    import json
    from zipfile import ZipFile
    from agents.project_context import summary
    from experiments.performance_run import INPUT
    from tools.reviewer.publication import REPORT_KEY

    with ZipFile(INPUT) as archive:
        report = json.loads(archive.read("C.json"))["review"]
    for role in ("lead", "reviewer"):
        info = summary(REPORT_KEY, report, role)["patient_by_group"]
        assert set(info) == {"外科", "内科", "儿科"}
        assert sum(g["count"] for g in info.values()) == report["indoor"]["patient"]["count"] == 12
        for group, stats in info.items():
            targets = {r["id"] for r in report["rooms"] if r["group"] == group}
            paths = [r for r in report["routes"] if r["role"] == "patient" and r["target"] in targets]
            assert stats["mean_indoor_m"] == round(sum(r["indoorM"] for r in paths)/len(paths), 3)
            longest = max(paths, key=lambda r: r["indoorM"])
            assert stats["longest"] == {k: longest[k] for k in ("id", "target", "indoorM", "entryIds")}
            assert stats["count"] == len(paths)
    assert "patient_by_group" not in summary(REPORT_KEY, report, "layout")
