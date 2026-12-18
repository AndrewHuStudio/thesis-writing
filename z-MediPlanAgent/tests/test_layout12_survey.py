"""Check the statistical contract without treating missing annotations as negatives."""

import json
from copy import deepcopy

import networkx as nx
import pytest
import shapely as sh

from experiments.layout12.survey_fit import by_kind, links, training
from experiments.layout12.survey_measure import arrival_role, edge_flags, through_public
from tools.layout12 import priors


def test_source_leakage_is_rejected_and_no_holdout_enters_fit():
    cases = [{"id": "a", "split": "train"}, {"id": "b", "split": "test"}]
    assert training(cases, {"1": ["a"], "2": ["b"]}) == [cases[0]]
    with pytest.raises(ValueError, match="source"):
        training(cases, {"mixed": ["a", "b"]})
    with pytest.raises(ValueError, match="duplicate"):
        training(cases + cases[:1], {"1": ["a"], "2": ["b"]})


def test_local_gate_and_unknown_roles_are_not_patient_portals():
    assert arrival_role("unit_interface", "门诊主入口") == "unit"
    assert arrival_role("level_boundary", "Level") == "level"
    assert arrival_role("egress", "门诊入口") == "exit"
    assert arrival_role("public", "门诊主入口") == "patient"
    assert arrival_role("public", "用途不明") == "public"
    assert arrival_role("logistics", "污物通道入口") == "waste"
    assert arrival_role("new", "未指明") == "unknown"


def test_hops_do_not_pass_through_exams_or_service_windows():
    graph = nx.Graph([("a", "b"), ("b", "x"), ("x", "y")])
    assert through_public(graph, {"a", "b"}, ["a"]) == {"a": 0, "b": 1, "x": 2}
    assert through_public(graph, {"a", "b"}, []) == {}
    assert through_public(graph, {"a", "b"}, ["x"]) == {"x": 0}


def test_perimeter_is_unknown_if_fragmented_and_does_not_include_internal_holes():
    boxes = {"out": sh.box(0, 0, 3, 1), "side": sh.box(0, 1, 1, 3), "far": sh.box(9, 9, 10, 10)}
    assert all(flag is None for flag in edge_flags(boxes, 1).values())
    boxes = {f"{x},{y}": sh.box(x, y, x + 1, y + 1) for x in range(5) for y in range(5) if x != 2 or y != 2}
    flags = edge_flags(boxes, 1)
    assert flags["0,0"] == 1 and flags["2,1"] == 0


def test_each_plan_has_one_vote_missing_frontage_stays_unknown():
    item = {"kind": "office", "tags": ["office"], "eligible": True, "area": 1}
    first = {"id": "x", "objects": [item] * 10}
    second = {"id": "y", "objects": [item | {"area": 3}, item | {"area": 100, "eligible": False}]}
    estimate = by_kind([first, second])["office"]
    assert estimate["plans"] == 2 and estimate["n"] == 11
    assert estimate["area"] == 2 and estimate["front"] is None


def test_link_support_is_conditional_and_never_counts_service_as_access():
    row = {"kinds": ["hall", "office"], "pairs": {"access": [], "service": [["hall", "office"]]}}
    connected = deepcopy(row)
    connected["pairs"]["access"] = [["hall", "office"]]
    other = {"kinds": ["office"], "pairs": {"access": [], "service": []}}
    result, n = links([row, connected, other], "access")
    assert n["hall"]["office"] == 2
    assert result["office"]["hall"] == 0.5
    assert links([row, connected, other], "service")[0]["office"]["hall"] == 1


def test_deployed_priors_exclude_holdouts_and_detect_silent_value_changes(monkeypatch, tmp_path):
    ref = priors.load()
    assert len(ref["ids"]) == 88
    assert "01" not in ref["ids"] and "04" not in ref["ids"] and "16" in ref["ids"]
    assert ref["rooms"]["imaging"]["area"] > ref["rooms"]["consultation"]["area"]
    assert ref["rooms"]["waiting"]["area"] < ref["rooms"]["lobby"]["area"]
    assert ref["rooms"]["lobby"]["front"] is None
    assert ref["rooms"]["lobby"]["support"]["front"] == [0, 0]
    ref["rooms"]["consultation"]["area"] *= 2
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(ref, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf8")
    monkeypatch.setattr(priors, "FILE", path)
    with pytest.raises(ValueError, match="digest"):
        priors.load()
