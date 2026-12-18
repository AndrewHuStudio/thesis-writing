"""Read the drawn page and geometry back, independent of the PDF page builder."""

from copy import deepcopy

import pymupdf as pdf
import pytest

from experiments.layout12.cad import export
from experiments.layout12.draw import render, render_pdf
from experiments.layout12.draw_symbols import portals, zone
from experiments.layout12.plate_flow import checked_path
from experiments.layout12.plate_views import aligned_views


def room_plan():
    doors = [
        {"id": "main_" + key, "spaces": ["H", key], "segment": [[x - 0.65, 0], [x + 0.65, 0]],
             "role": "patient", "wall_id": "south", "kind": "open", "frame": [], "leaves": [], "sliders": []}
        for key, x in (("A", 2), ("B", 8))
    ]
    wall = [[0, 0], [0, 10], [10, 10], [10, 0], [8.65, 0], [8.65, 0.2],
            [9.8, 0.2], [9.8, 9.8], [0.2, 9.8], [0.2, 0.2], [1.35, 0.2], [1.35, 0], [0, 0]]
    sill = [[2.65, 0], [2.65, 0.2], [7.35, 0.2], [7.35, 0], [2.65, 0]]
    return {
        "doors": doors, "walls": [{"id": "south", "normal": [0, 1], "kind": "exterior", "axis": [[0, 0], [10, 0]]}],
        "rooms": [{"id": "H", "box": [0, 0, 10, 10], "clear": [0.2, 0.2, 9.8, 9.8],
                    "kind": "lobby", "name": "门诊大厅", "group": "公共", "target": 92, "net": 92.16}],
        "solid": {"type": "MultiPolygon", "coordinates": [[wall], [sill]]}, "furniture": [],
    }


def test_lobby_and_backstage_have_independent_keys():
    assert len({zone({"kind": k}) for k in ["lobby", "hall", "corridor", "service"]}) == 4
    assert zone({"kind": "corridor", "zone": "back"}) != zone({"kind": "corridor"})


def test_two_entrances_for_one_role_survive_reordering_and_vector_export(tmp_path):
    plan = room_plan()
    plan["doors"].reverse()
    original = deepcopy(plan)
    assert [a.key for a in portals(plan)] == ["A", "B"]
    render_pdf(plan, tmp_path / "proof.pdf")
    with pdf.open(tmp_path / "proof.pdf") as doc:
        assert len(doc) == 1
        text = doc[0].get_text()
        assert "门诊大厅" in text
        assert "患者" in text and "01" in text and "02" in text
        assert doc[0].get_drawings() and not doc[0].get_images()
    render(plan, tmp_path / "proof.png", width=1080)
    assert pdf.Pixmap(str(tmp_path / "proof.png")).width == pytest.approx(1080, abs=1)
    assert plan == original


def test_same_sheet_scale_preserves_differences_in_two_plan_extents():
    small, wide = room_plan(), room_plan()
    for coords in wide["solid"]["coordinates"]:
        for point in coords[0]:
            point[0] *= 2
    a, b = aligned_views([small, wide], [(0, 0, 880, 800), (900, 0, 1780, 800)])
    assert a.s == b.s
    assert a((10, 0))[0] - a((0, 0))[0] == pytest.approx(.5 * (b((20, 0))[0] - b((0, 0))[0]))
    assert b((20, 0))[0] <= 1780 - 38


def test_journey_uses_recorded_return_leg_and_rejects_inconsistent_label():
    row = {"points": [[0, 0], [3, 4], [0, 0]], "length_m": 10}
    assert checked_path(row) == row["points"]
    with pytest.raises(ValueError, match="measurement"):
        checked_path(row | {"length_m": 5})


def test_two_exterior_doors_same_role_round_trip_through_cad(tmp_path):
    project = {"layout_site": {
        "boundary": {"polygon": {"exterior": [[-2, -2], [12, -2], [12, 12], [-2, 12]], "holes": []}},
        "buildable_areas": [],
        "entrance_anchors": [{"id": "A", "point": [2, -2]}, {"id": "B", "point": [8, -2]}],
    }}
    record = export(room_plan(), tmp_path / "pair.dxf", project=project)
    assert record["anchors"] == ["A", "B"]
    assert record["wall_rings"] == 2
    assert record["metres"] and not record["audit_errors"] and not record["audit_fixes"]
