import pytest

from core.tools import ToolError
from experiments.campus.run import frozen
from tools.clinical import conditions
from tools.group_brief import BRIEF, PROJECT, make
from tools.traffic_sections import PARTS


@pytest.fixture
def data():
    p = frozen("M")
    brief = make(
        {PROJECT: 1}, problem=p, prediction=dict(candidates=[]),
        clinical=conditions(p, [], "capacity") | dict(requirements=[]),
    )
    return {PROJECT: (1, p), BRIEF: (1, brief), PARTS: (0, None)}


def edit(data, *lines, revision=None):
    from tools.traffic_draft import EDIT

    n, _ = data[PARTS]
    args = dict(brief_revision=1, expected_revision=n if revision is None else revision,
                decision="测试明确的设计意图", lines=list(lines))
    value = EDIT.run(args, lambda keys: {k: data[k] for k in keys})
    data[PARTS] = n + 1, value
    return value


def test_batch_and_atomic_patch(data):
    first = edit(data, "dist B01", "B01 serves B02 B03", "prefer B01 patient B02")
    rows = first["links"]
    assert len(rows) == 3 and rows["R3"]["level"] == "prefer"
    assert rows["R1"]["origin"]["line"] == "B01 serves B02 B03"
    assert rows["R1"]["origin"]["expanded"]
    assert "B02" in first["missing"]
    with pytest.raises(ToolError, match="r1"):
        edit(data, "del R1", revision=0)
    second = edit(data, "set R3 B01 patient B02", "del R2", "hub T public 200 260 6 到达厅",
                  "gate main T", "gate staff T", "T open B01")
    assert second["links"]["R3"]["level"] == "must"
    assert "R2" not in second["links"]
    assert first["links"]["R3"]["level"] == "prefer"
    assert second["uses"] == first["uses"] == {"B01": "dist"}
    assert second["links"]["R1"] == first["links"]["R1"]
    assert "B02" not in second["missing"]
    assert "R5" in edit(data, "B01 patient B03")["links"]


@pytest.mark.parametrize("line,error", [
    ("hub HALL main 210 246 7 公共", "未定义组"),
    ("B01 window G09", "窗口"),
    ("B01 patient J02", "内部"),
    ("B01 work NEW", "未定义"),
    ("B01 serves B02 B02", "重复"),
    ("B01 work B02", "重复"),
])
def test_invalid_batch_never_loses_accepted_uses(data, line, error):
    edit(data, "through B01", "B01 patient B02")
    with pytest.raises(ToolError, match=error):
        edit(data, "room B01", line)
    assert data[PARTS][1]["uses"]["B01"] == "through"


def test_clinical_obligation_cannot_be_downgraded(data):
    from tools.traffic_draft import compile_graph

    b = data[BRIEF][1]
    b["clinical"]["requirements"].append(dict(
        mode="patient", a="B01", b="B02", users=["patient"], level="must",
        source="brief", reason="测试明确直门",
    ))
    d = edit(data, "hub T public 200 270 8 门厅", "gate main T", "prefer B01 patient B02")
    with pytest.raises(ToolError, match="B02"):
        compile_graph(d, b, local=True)


def test_only_declared_links_and_frozen_sizes(data):
    from tools.traffic_draft import compile_graph

    b = data[BRIEF][1]
    d = edit(data, "hub T public 200 270 8 门厅", "gate main T", "B01 serves B02 B03", "prefer B01 work B08")
    graph, sizes = compile_graph(d, b, local=True)
    assert {k: v for k, v in sizes.items() if k != "T"} == b["problem"]["rooms"]
    assert [(x["type"], x["level"]) for x in graph["relations"] if x["type"] != "interface"] == [
        ("serves", "must"), ("serves", "must"), ("door", "prefer"),
    ]


def test_repeated_target_from_previous_batch_preserves_id_and_origin(data):
    first = edit(data, "B01 patient B02")
    next_batch = edit(data, "patient B01 B02 B03")
    assert next_batch["links"]["R1"] == first["links"]["R1"]
    assert next_batch["links"]["R2"]["b"] == "B03"
    assert next_batch["repeated"] == ["R1"]
    assert len(next_batch["links"]) == 2


def test_registered_cold_start_and_revision_binding(data, tmp_path, monkeypatch):
    from core.store import Store
    from mediplan import mediplan
    from tools.group_brief import ORG, current
    from tools.traffic_design import design_tools
    from experiments.campus.whole_intent import commission
    from experiments.campus.staff_revision import revise
    from test_traffic_publication import sections

    monkeypatch.setenv("MEDIPLAN_BUILDING_EXPERIMENT", "cluster")
    p = data[PROJECT][1]
    store = Store(tmp_path / "assembly.sqlite3")
    store.seed({PROJECT: p})
    graph = mediplan(None, store)
    assert "specialist_topology" in graph.nodes and "specialist_reviewer" in graph.nodes
    tools = {t.name: t for t in design_tools(p, store)}
    assert {"consult_access", "edit_traffic", "organize_ground_floor", "study_ground_floor"} <= tools.keys()
    assert "save_traffic_section" not in tools

    # Re-encode an existing offline test fixture, never used in a model commission.
    g, s = revise(*commission(p, True))
    lines = []
    links = []
    for segment in sections(g, s).values():
        lines.extend("group " + row for row in segment["groups"])
        lines.extend("hub {id} {group} {minimum} {maximum} {short} {name}".format(**h) for h in segment["hubs"])
        lines.extend("gate {gate} {node}".format(**r) for r in segment["entrances"])
        for key, cmd in [("waiting", "wait"), ("through", "through"), ("distribution", "dist")]:
            if segment[key].strip():
                lines.append(cmd + " " + segment[key])
        links.extend(segment["links"])
    edits = lines + links + ["prefer B02 near B03"]
    for i in range(0, len(edits), 32):
        edit(data, *edits[i:i + 32])

    def read(keys):
        return {k: data[k] for k in keys}

    a = dict(brief_revision=1, sections_revision=data[PARTS][0], decision="离线验证", review=[])
    org = tools["organize_ground_floor"].run(a, read)
    bound = org["intent"]["graph"]
    assert sum(e["level"] == "must" for e in bound["relations"]) == 160
    assert [(e["a"], e["b"]) for e in bound["relations"] if e["level"] == "prefer"] == [("B02", "B03")]
    data[ORG] = 1, org
    from tools.group_brief import STUDY, FLOOR

    data[STUDY] = data[FLOOR] = (0, None)
    with pytest.raises(ToolError, match="可选择"):
        tools["study_ground_floor"].run(dict(organization_revision=1, pursue=[bound["relations"][-1]["id"]]), read)

    # Inspect only the solver boundary. This test double never produces a plan.
    edit(data, "prefer B02 work B04")
    next_args = a | dict(sections_revision=data[PARTS][0])
    updated = tools["organize_ground_floor"].run(next_args, read)
    data[ORG] = 2, updated
    original = updated["intent"]["graph"]
    optional = next(e for e in original["relations"] if e["type"] == "door" and e["level"] == "prefer")
    captured = []

    def unavailable(problem, search, sizes, control):
        captured.append(next(e["level"] for e in search["relations"] if e["id"] == optional["id"]))
        return dict(seconds=0, errors=["test only"], offers={}, events=[], control=control)

    monkeypatch.setattr("layout_engine.cold_floor.solve", unavailable)
    control = dict(organization_revision=2, controls=[{}], decision="验证试排条件不改变原图")
    trial = tools["study_ground_floor"].run(control | dict(pursue=[optional["id"]]), read)
    data[STUDY] = 1, trial
    second = tools["study_ground_floor"].run(control | dict(pursue=[]), read)
    assert captured == ["must", "prefer"]
    assert [x["layout_choice"]["pursue"] for x in second["report"]] == [[optional["id"]], []]
    assert optional["level"] == "prefer" and second["intent"]["graph"] == original
    edit(data, "prefer B02 near B04")
    with pytest.raises(ToolError, match="Outdated"):
        current(read, ORG)
    with pytest.raises(ToolError, match="traffic_sections"):
        tools["organize_ground_floor"].run(a, read)


def test_pair_of_rectangles_cannot_have_three_common_door_neighbors(data):
    from tools.traffic_draft import compile_graph

    b = data[BRIEF][1]
    d = edit(data, "hub N public 200 260 7 交通", "gate main N",
             "N open B01", "N patient B02 B03 B04", "B01 patient B02 B03 B04")
    with pytest.raises(ToolError, match="B01"):
        compile_graph(d, b, local=True)
    relaxed = edit(data, "set R7 prefer B01 patient B04")
    g, _ = compile_graph(relaxed, b, local=True)
    assert g["relations"][-1]["level"] == "prefer"


def test_frozen_counter_cannot_be_retyped_as_general_service(data, tmp_path):
    from tools.traffic_design import design_tools
    from layout_engine.validation import fingerprint

    p = data[PROJECT][1]
    from core.store import Store

    store = Store(tmp_path / "brief.sqlite3")
    store.seed({PROJECT: p})
    tool = next(t for t in design_tools(p, store) if t.publishes == BRIEF)
    args = dict(project_revision=1, expected_revision=0, digest=fingerprint(p),
                decision="测试", criteria={}, priority="capacity", requirements=[])
    args["corrections"] = [dict(rooms=["A03"], kind="service", reason="错误抹去窗口")]
    with pytest.raises(ToolError, match="A03"):
        tool.run(args, store.read)


def test_partial_batch_reports_only_its_contact_conflict(data):
    d = edit(data, "hub T public 200 280 7 公共", "hub V back 18 60 3 工作",
             "T work V", "T patient B02 B03 B04", "V work B02 B03 B04")
    assert any("共墙" in issue for issue in d["pending"]["T"])
    assert "C01" not in d["pending"]


def test_window_stop_needs_a_transitable_public_side(data):
    # Reaching the waiting room is not enough to reach the window beyond it.
    d = edit(data, "hub T public 200 280 7 公共", "gate main T", "gate staff T",
             "T patient J01", "T work J02", "J01 window J02", "J01 serves J02")
    assert any("J01" in message and "穿行" in message for message in d["pending"]["J02"])
    assert d["uses"] == {}
    fixed = edit(data, "through J01")
    assert "J02" not in fixed["missing"]
    assert d["links"] == fixed["links"]


def test_real_embedding_reports_relaxed_preferences_by_stable_id(data):
    from layout_engine.orthogonal import embed
    from tools.traffic_draft import compile_graph
    from tools.traffic_intent import bind_brief

    b = data[BRIEF][1]
    p = b["problem"]
    p["rooms"] = {k: p["rooms"][k] for k in ("B02", "B03")}
    p["trips"] = []
    clinical = b["clinical"]
    clinical["rooms"] = {k: clinical["rooms"][k] for k in p["rooms"]}
    d = edit(data, "B02 patient B03", "prefer B02 different_group B03", "prefer B02 near B03")
    g, sizes = compile_graph(d, b, local=True)
    bind_brief(g, b)
    row = embed(g, sizes, dict(size=[14, 14], envelope=True, workers=1, first=True),
                budget=0.5, seed=0, attempts=2)
    assert row["status"] == "verified"
    assert {"R1", "R3"} <= set(row["check"]["verified"])
    assert [r["id"] for r in row["check"]["relaxed"]] == ["R2"]
    assert [e["level"] for e in g["relations"]] == ["must", "prefer", "prefer"]
