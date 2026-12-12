"""Validate the experimental planar embedding against actual Layout contracts."""

import pytest

pytest.importorskip("ortools")
nx = pytest.importorskip("networkx")

from shapely import Polygon
from ortools.sat.python import cp_model

from test_layout_contract import project, request_data
from tools.layout_embedding import Search, create_room, entry_apron, mask_cells, nonplanar_witness, solve_embedding
from tools.layout_geometry import audit_layout


def test_k33_obstruction_contains_the_nine_original_edges():
    graph = nx.complete_bipartite_graph(3, 3)
    graph.add_edges_from(((0, 6), (6, 7)))
    witness = nonplanar_witness(graph)
    assert witness["type"] == "K3,3"
    assert witness["instance_ids"] == list(range(6))
    assert {frozenset(edge) for edge in witness["edges"]} == {
        frozenset((i, j)) for i in range(3) for j in range(3, 6)
    }
    assert nonplanar_witness(nx.cycle_graph(5)) is None


def test_site_mask_excludes_hole_and_notch():
    row = {"exterior": [[0, 0], [10, 0], [10, 6], [8, 6], [8, 8], [0, 8]],
           "holes": [[[2, 2], [4, 2], [4, 4], [2, 4]]]}
    _, width, height, obstacles, usable = mask_cells({"buildable_areas": [{"polygon": row}]}, 1000)
    assert (width, height, usable) == (10, 8, 72)
    assert sum((c - a) * (d - b) for a, b, c, d in obstacles) == 8


def test_two_geometries_preserve_ready_access_and_differ_in_contact_axis(project, request_data):
    case = request_data
    config = Search("compact", 5, workers=1, first=True)
    layout, receipt = solve_embedding(project, case, config)
    assert layout is not None and audit_layout(project, layout)["status"] == "passed"
    other, solution = solve_embedding(project, case, Search("frontage", 5, workers=1, first=True),
                                      distinct_from=receipt["contact_sides"])
    assert other is not None and audit_layout(project, other)["status"] == "passed"
    axis = receipt["contact_sides"]
    assert sum(solution["contact_sides"][pair] // 2 != side // 2 for pair, side in axis.items()) == 1
    assert all(Polygon(row["polygon"]["exterior"]).is_valid for row in other["spaces"])


def test_recessed_entrance_keeps_its_exterior_approach_unoccupied():
    model = cp_model.CpModel()
    entry = create_room(model, "entry", [(4, 4, 0)], 20, 20)
    model.add(entry.x == 4)
    model.add(entry.y == 5)
    model.add(entry.right == 8)
    model.add(entry.top == 9)
    apron_x, apron_y = entry_apron(model, entry, 0, entry.x, 500, 20, 20, "test")
    blocking_x = model.new_fixed_size_interval_var(0, 3, "blocking_x")
    blocking_y = model.new_fixed_size_interval_var(5, 4, "blocking_y")
    model.add_no_overlap_2d([apron_x, blocking_x], [apron_y, blocking_y])
    assert cp_model.CpSolver().solve(model) == cp_model.INFEASIBLE
