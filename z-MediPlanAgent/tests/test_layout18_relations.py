"""Layout18 keeps model ranking separate from design authority."""

from copy import deepcopy

import pytest

from experiments.layout17.cases import inputs
from tools.layout17.topology import program
from tools.layout18 import relations


def test_pre_geometry_semantics_map_to_stable_rooms_without_coordinates_or_reference_edges():
    case = program(inputs()["Medium"])
    original = deepcopy(case)
    topology = relations.projection(case)
    nodes = {x["id"]: x["semantics"] for x in topology["instances"]}
    assert set(topology) == {"instances", "taxonomy_version"}
    assert all(set(x) == {"id", "semantics"} for x in topology["instances"])
    assert nodes["lobby"]["type"] == "hall"
    assert nodes["儿科:branch"]["type"] == "corridor"
    rescue = next(r for r in case["schedule"] if r["use"] == "rescue")
    assert nodes[f"brief:{rescue['key']}:1"] == {
        "type": "resuscitation",
        "level": "room",
        "functional_zone": "Z06",
        "known": "confirmed",
        "scope": "emergency",
    }
    assert case == original


def test_advisory_selection_distributes_ties_and_honours_separation_and_counter_only_interfaces():
    c = program(inputs()["Medium"])
    hall = "brief:R001:1"
    c["separate"] = [["lobby", hall]]
    c["project"]["layout_interfaces"] = [{"kind": "service", "from_id": "lobby", "to_id": "pickup"}]
    original = deepcopy(c)
    raw = [
        {"from_id": a, "to_id": b, "relation": "access", "logit": score}
        for a, b, score in [
            (hall, "lobby", 70),
            ("pickup", "lobby", 50),
            ("儿科:rail", "lobby", 40),
            ("lobby", "windlock", 3),
            ("儿科:branch", hall, 3),
            ("lobby", "diagnostic", 3),
            ("lobby", "transfer:door", -2),
        ]
    ]
    accepted, blocked = relations.screen(c, raw, budget=4)
    assert [x["reason"] for x in blocked] == ["separate", "service", "public_back"]
    assert len(accepted) == 3
    assert {x["weight"] for x in accepted} == {1 / 3}
    assert c == original
    with pytest.raises(ValueError, match="duplicate"):
        relations.screen(c, [raw[0], raw[0]], budget=2)
    with pytest.raises(ValueError, match="endpoints"):
        relations.screen(c, [raw[0] | {"from_id": "unknown"}], budget=1)


def test_predict_refuses_unknown_model_and_tampered_cache(tmp_path, monkeypatch):
    c = program(inputs()["Base"])
    monkeypatch.setattr(relations, "CACHE", tmp_path)
    with pytest.raises(ValueError, match="model"):
        relations.predict(c, model="strongest")
    path = relations.cache_path(relations.projection(c), "Frequency")
    path.write_text('{"sha256":"broken","data":{}}', encoding="utf8")
    with pytest.raises(ValueError, match="integrity"):
        relations.predict(c)


def test_fit_is_only_a_proxy_and_realization_counts_passable_openings_but_never_windows():
    r = {
        "pairs": [
            {"a": a, "b": b, "weight": 1.0, "score": 4.0} for a, b in [("A", "B"), ("B", "C"), ("A", "C")]
        ]
    }
    rows = [{"id": k, "box": [x, 0, x + 3, 3]} for k, x in [("A", 0), ("B", 3), ("C", 6)]]
    assert relations.bias(r, rows) == pytest.approx(2 / 3)
    doors = [
        {"spaces": ["A", "B"], "kind": "open", "role": "all", "id": "d1", "clear_width": 2.5},
        {"spaces": ["B", "C"], "kind": "window", "role": "staff", "id": "w1", "clear_width": 0},
    ]
    p = {"rooms": rows, "doors": doors}
    out = relations.assess(r, p)
    assert (out["direct"], out["adjacent_only"], out["remote"], out["total"]) == (1, 1, 1, 3)
    assert out["outcomes"][0]["door_ids"] == ["d1"]
    assert out["outcomes"][1]["door_ids"] == []
    with pytest.raises(ValueError, match="missing"):
        relations.assess(r, p | {"rooms": rows[:-1]})


def test_forces_omit_withheld_edges_and_do_not_link_a_part_to_itself():
    c = program(inputs()["Medium"])
    edges = [
        {"a": "lobby", "b": "windlock", "weight": 1},
        {"a": "lobby", "b": "儿科:branch", "weight": 1},
    ]
    receipt = {
        "pairs": edges,
        "blocked": [{"a": "lobby", "b": "骨科:rail", "weight": 1, "reason": "public_back"}],
    }
    assert relations.forces(receipt, c) == [("entry", "儿科", 1.0)]
    assert not relations.forces({"pairs": []}, c)
    with pytest.raises(ValueError, match="stale"):
        relations.forces(receipt | {"input_sha256": "invalid"}, c)


def test_local_semantics_exclude_other_services_and_clinic_without_eligible_edges_is_neutral():
    c = program(inputs()["Medium"])
    nodes = relations.local_projection(c, "儿科")["instances"]
    assert {r["id"] for r in nodes} == {
        "儿科:side",
        "儿科:branch",
        "儿科:rail",
        *(f"brief:R{i:03}:1" for i in range(1, 19)),
    }
    with pytest.raises(ValueError, match="clinical"):
        relations.predict_local(c, "检验中心")
    assert relations.bias({"pairs": []}, []) == 0
    assert not relations.assess({"pairs": []}, {"rooms": [], "doors": []})["total"]


def test_paired_audit_separates_new_corridor_segment_from_original_and_does_not_double_count():
    from experiments.layout18.predict_compare import outcome

    record = {
        "gates": {
            frozenset(("AA", "p:front")): ["d1"],
            frozenset(("BB", "p:branch")): ["d2"],
            frozenset(("BB", "p:front")): ["d3"],
        },
        "expansions": {"p:branch": "p:front"},
    }
    query = {
        "budget": 1,
        "pairs": [{"a": "AA", "b": "p:branch", "weight": 0.5}, {"a": "p:branch", "b": "BB", "weight": 0.5}],
    }
    review = outcome(record, [query])
    assert review["strict"] == 0.5
    assert review["with_front"] == 1
    assert review["front_only"] == [
        {"candidate": ["AA", "p:branch"], "actual": ["p:front", "AA"], "doors": ["d1"], "weight": 0.5}
    ]
