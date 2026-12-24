from copy import deepcopy
from experiments.campus.traffic_cases import graph, node, STAFF, PUBLIC
from layout_engine.orthogonal import embed
from layout_engine.traffic_review import review


def test_window_is_a_terminal_and_not_a_patient_edge():
    g = graph(
        "rx",
        {"hall": node("厅", "a", "traffic"), "counter": node("窗", "b")},
        [
            ("window", "hall", "counter", ["patient"]),
            ("serves", "hall", "counter", ["patient"]),
            ("interface", "hall", "@gate", PUBLIC),
            ("interface", "counter", "@rear", STAFF),
        ],
        "research",
        "terminal",
    )
    s = dict(size=[12, 9])
    r = {k: dict(area=14, cap=25, short=3) for k in g["nodes"]}
    row = embed(g, r, s, budget=0.1)
    assert row["status"] == "verified"
    assert ["counter", "hall"] not in row["check"]["access"]["patient"]
    d = next(d for d in row["plan"]["doors"] if d["kind"] == "window")
    d["kind"] = "door"
    errors = review(g, r, s, row["plan"])["errors"]
    assert any("rx-01" in msg for msg in errors)
    assert any("rx-02" in msg for msg in errors)


def test_two_physical_segments_are_one_space_and_must_stay_joined():
    g = graph(
        "branch",
        {"pass": node("交通", "x", "traffic")},
        [("interface", "pass", "@entry", PUBLIC)],
        "research",
        "continuity",
    )
    r = {"pass": dict(area=34, cap=54, short=2.4, parts=2)}
    s = dict(size=[16, 15])
    row = embed(g, r, s, budget=0.1)
    assert row["status"] == "verified"
    p = deepcopy(row["plan"])
    assert len(p["boxes"]) == 2 and len(row["check"]["areas"]) == 1
    p["boxes"]["pass#1"] = [12, 11, 16, 15]
    assert "disconnected pass" in review(g, r, s, p)["errors"]


def test_error_classes_and_conflicting_relations():
    g = graph(
        "bad",
        {"a": node("a", "x"), "b": node("b", "y")},
        [("door", "a", "b", STAFF)],
        "research",
        "conflict",
    )
    g["relations"].append(g["relations"][0] | dict(id="bad-02", type="no_door", roles=[]))
    r = {k: dict(area=16, cap=25, short=3) for k in g["nodes"]}
    s = dict(size=[14, 15])
    result = embed(g, r, s)
    assert result["status"] == "input_conflict" and "bad-02" in str(result["related"])
    g["relations"].pop()
    assert embed(g, r, dict(size=[5, 4]))["area_deficit"] == 12
    assert embed(g, r, dict(size=[2, 30]))["status"] == "model_infeasible"
    assert embed(g, r, s, budget=0)["status"] == "unknown"


def test_distribution_needs_two_service_branches_not_an_entry_and_one_exit():
    from layout_engine.traffic_review import distribution_branches, distances
    import networkx as nx

    net = nx.Graph(
        [
            ("@main", "hall"),
            ("hall", "w"),
            ("w", "inner"),
            ("inner", "a"),
            ("inner", "b"),
            ("b", "work"),
        ]
    )
    through = {"hall", "w", "inner"}
    assert "work" not in distances(net, "@main", through)
    assert not distribution_branches(net, "w", through, ["a", "b"])
    net.add_edge("w", "a")
    assert distribution_branches(net, "w", through, ["a", "b"])
    assert not distribution_branches(net, "w", through, ["a", "a"])
