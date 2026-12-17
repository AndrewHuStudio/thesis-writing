import pytest
from shapely import box, union_all
from core.tools import ToolError
from experiments.layout07_cases import commission
from tools.layout07 import explore, programme
from tools.layout07.proposal import expand_faces
from tools.layout_use import clinical


def test_corner_interface_uses_depth_not_longest_wall():
    shapes = {"room": box(0, 0, 5, 3.6), "turn": union_all([box(0, 3.6, 6.5, 6), box(5, 0, 6.5, 3.6)])}
    door = dict(id="opening", from_id="room", to_id="turn", segment=[[1.9, 3.6], [3.1, 3.6]])
    assert clinical(shapes["room"], [door], "consultation", False) is None
    result = expand_faces({"openings": [door]}, shapes, {"room": "consultation", "turn": "corridor"})
    assert result == ["opening"]
    assert clinical(shapes["room"], [door], "consultation", False)
    assert {v[0] for v in door["segment"]} == {5}
    assert expand_faces({"openings": [door]}, shapes, {"room": "consultation", "turn": "corridor"}) == []


def test_no_guessing_unresolved_business_rules():
    p = commission()
    with pytest.raises(ToolError):
        programme(p["project"], p["brief"] | {"requirements": [{"id": "unresolved"}]})
    with pytest.raises(ToolError):
        programme(p["project"] | {"joint_program": {}}, p["brief"])
    p["project"]["waiting_units"][0]["serves"].pop()
    with pytest.raises(ToolError):
        programme(p["project"], p["brief"])


def test_mandatory_hall_is_actually_unavoidable():
    case = commission()
    p = case["project"]
    p["joint_program"]["mandatory_halls"] = [r["hall"] for r in p["waiting_units"]]
    data = {"design_brief": (1, case["brief"]), "project": (1, p)}
    result = explore(
        dict(project_revision=1, brief_revision=1, decision="厅为必经点"),
        lambda keys: {k: data[k] for k in keys},
    )
    assert result["comparison"]
    assert all(m["through"] == m["clinics"] == 19 for m in result["comparison"])
    assert all("bypass" not in m["mode"].values() for m in result["comparison"])
