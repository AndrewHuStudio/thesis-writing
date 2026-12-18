"""Small geometry witnesses for the actual dimension text and DXF measurements."""

import itertools
from copy import deepcopy

import pymupdf as pdf
import pytest
from shapely.geometry import box, mapping

from experiments.layout10.cad import library
from experiments.layout14.cad import export
from experiments.layout14.draw import render, render_pdf
from experiments.layout14.draw_dims import label_lanes, measurements, spread, tag
from experiments.layout14.plate_routes import detour
from experiments.layout14.plate_views import paired_views


def plan_data():
    # X axes are deliberately unordered. The second bay has a different pitch.
    x, y = [16.5, 0, 8.1], [0, 7.8]
    boundary = {"exterior": [[-5, -5], [28, -5], [28, 24], [-5, 24]], "holes": []}
    clear = [0.08, 0.08, 16.42, 7.72]
    wall = box(-0.16, -0.16, 16.66, 7.96) - box(*clear)
    return {
        "solid": mapping(wall),
        "furniture": [],
        "doors": [],
        "walls": [],
        "rooms": [
            {
                "id": "R",
                "name": "门诊大厅",
                "group": "公共",
                "kind": "lobby",
                "box": [0, 0, 16.5, 7.8],
                "clear": clear,
                "net": 16.34 * 7.64,
                "target": 16.34 * 7.64,
            }
        ],
        "grid": {
            "x": x,
            "y": y,
            "mode": "joint",
            "columns": [{"id": "C1", "box": [7.94, -0.16, 8.26, 0.16]}],
        },
        "project": {
            "layout_site": {
                "boundary": {"polygon": boundary},
                "buildable_areas": [],
                "entrance_anchors": [],
            }
        },
    }


def test_dimensions_from_real_faces_and_bays():
    p = plan_data()
    before = deepcopy(p)
    rec = measurements(p)
    assert rec["outside_mm"] == ["16820", "8120"]
    assert rec["room_mm"]["R"] == ["16340", "7640"]
    assert rec["bays_mm"] == {"x": ["8100", "8400"], "y": ["7800"]}
    assert rec["axes_m"]["x"]["2"] == 8.1
    assert rec["room_usable_m2"]["R"] == pytest.approx(16.34 * 7.64 - 0.32 * 0.08)
    assert [tag("y", i) for i in (7, 8, 13, 23)] == ["H", "J", "P", "AA"]
    assert p == before


def test_vector_views_share_total_dimensions_and_keep_axes_separate(tmp_path):
    p = plan_data()
    for overlay in (False, True):
        path = render_pdf(p, tmp_path / f"proof-{overlay}.pdf", grid=overlay)
        with pdf.open(path) as doc:
            page = doc[0]
            text = "".join(page.get_text().split())
            assert "16820" in text and "8120" in text and "门诊大厅" in text
            assert ("16340×7640" in text) != overlay
            assert ("8400" in text and "8100" in text and "7800" in text) == overlay
            assert page.get_cdrawings() and not page.get_images()
    render(p, tmp_path / "quick.png", width=1300)
    assert pdf.Pixmap(tmp_path / "quick.png").width == 1300


def test_native_dimensions_and_real_column_count_survive_dxf(tmp_path):
    p = plan_data()
    path = tmp_path / "proof.dxf"
    report = export(p, path)
    assert report["metres"] and report["axes"] == 5 and report["columns"] == 1
    assert report["dimension_entities"] == 7 and report["room_dimensions"] == 2
    doc = library().readfile(path)
    assert doc.layers.get("A-DIM-ROOM").is_off()
    bays = doc.modelspace().query('DIMENSION[layer=="A-DIM-BAY"]')
    assert [e.get_measurement() for e in bays] == pytest.approx([8.1, 8.4, 7.8])


def test_free_has_no_imaginary_supports_or_grid_axes():
    p = plan_data()
    p.pop("grid")
    rec = measurements(p)
    assert (
        rec["mode"] == "free"
        and not rec["columns_m"]
        and not any(rec["axes_m"].values())
    )
    assert rec["room_usable_m2"]["R"] == pytest.approx(16.34 * 7.64)


def test_reject_misleading_markers():
    p = plan_data()
    p["grid"]["mode"] = "free"
    with pytest.raises(ValueError, match="Free case"):
        measurements(p)
    p["grid"].update(mode="joint", x=[0, 8.1, 8.1])
    with pytest.raises(ValueError, match="axis"):
        measurements(p)


def test_dense_bubbles_remain_legible_without_changing_witnesses():
    positions = [11.0, 12.0, 17.0, 66.0, 127.0]
    fitted = spread(positions, 33)
    assert all(b - a >= 33 for a, b in itertools.pairwise(fitted))
    assert sum(fitted) == pytest.approx(sum(positions))
    spans = [
        ((p, p / 10, "A"), (q, q / 10, "B")) for p, q in itertools.pairwise(positions)
    ]
    lanes = list(label_lanes(spans))
    assert lanes[0] != lanes[1]
    assert positions == [11.0, 12.0, 17.0, 66.0, 127.0]


def test_comparison_keeps_true_world_orientation_and_scale():
    small, tall = plan_data(), plan_data()
    tall["solid"] = mapping(box(-30, -60, 40, 80))
    a, b = paired_views([small, tall], [(0, 0, 900, 700), (980, 0, 1880, 700)])
    assert a.s == b.s and not a.turn and not b.turn
    assert a((0, 0))[1] - a((0, 3))[1] == pytest.approx(b((0, 0))[1] - b((0, 3))[1])


def test_narrow_cad_bubbles_do_not_cover_the_neighbouring_axis(tmp_path):
    p = plan_data()
    p["grid"]["y"] = [0, 0.75, 7.8]
    path = tmp_path / "twin.dxf"
    receipt = export(p, path)
    assert receipt["axes"] == 6
    model = library().readfile(path).modelspace()
    rings = model.query('CIRCLE[layer=="S-AXIS-ID"]')
    assert len(rings) == 6 and max(obj.dxf.radius * 2 for obj in rings) < 0.75


def test_staff_comparison_rejects_a_changed_endpoint_and_truncated_replacements():
    p = plan_data()
    p["rooms"][0]["kind"] = "hall"
    original = {
        "target": "clinic",
        "rooms": ["R", "clinic"],
        "stops": ["entry", "clinic"],
        "points": [[0, 0], [1, 0]],
        "length_m": 1.0,
    }
    report = {"routes": {"staff": [original]}}
    extra = {"staff": {"routes": [], "limit_m": 12}}
    options = {"code": "Test", "title": "Test", "note": "Test", "focus": "clinic"}
    with pytest.raises(ValueError, match="Not all affected"):
        detour(None, p, report, extra, **options)
    changed = dict(original, points=[[0, 0], [0, 1]], rooms=["clinic"])
    extra["staff"]["routes"].append(changed)
    with pytest.raises(ValueError, match="endpoints"):
        detour(None, p, report, extra, **options)
