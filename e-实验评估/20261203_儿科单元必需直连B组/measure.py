"""Measure A and B from the saved initial boxes and independent Rhino curve readbacks."""
import argparse
from itertools import combinations, pairwise
from pathlib import Path

from shapely.geometry import LineString, Polygon, box

from baseline import CONTROL, HERE, PAIR, digest, read, save


TOL = 1e-6


def pair_geometry(rooms, door_width):
    left, right = (rooms[rid] for rid in PAIR)
    overlap = left.intersection(right).area
    # Both rooms are rectangles. Compare straight edges so a corner cannot count as usable wall.
    edges = [[LineString([a, b]) for a, b in pairwise(p.simplify(TOL).exterior.coords)] for p in (left, right)]
    wall = max(a.intersection(b).length for a in edges[0] for b in edges[1]) if overlap <= TOL else 0.0
    return dict(edge_gap_m=left.distance(right), overlap_m2=overlap, longest_straight_common_wall_m=wall,
                can_fit_specified_door=wall + TOL >= door_width)


def quality(shapes, boundary):
    return dict(sum_pairwise_overlap_m2=sum(a.intersection(b).area for a, b in combinations(shapes.values(), 2)),
                total_outside_m2=sum(shape.difference(boundary).area for shape in shapes.values()))


def measure(folder, required):
    spec, report, rhino = (read(folder / name) for name in ("input.json", "report.json", "readback.json"))
    brief = spec["program"]
    width = brief["door_width_m"]
    targets = {room["id"]: room["target_net_m2"] for room in brief["rooms"]}
    assert len(targets) == 9 and report["status"] == "completed" and rhino["units"] == "Meters"
    initial = {rid: box(x-w/2, y-h/2, x+w/2, y+h/2)
               for rid, (x, y, w, h) in report["prediction"]["layout_boxes_local_m"].items()}
    shapes = {rid: Polygon(points) for rid, points in rhino["rings"].items()}
    assert set(initial) == set(targets) == set(rhino["room_areas_m2"]) == set(shapes) - {"@corridor"}
    assert all(poly.is_valid and poly.area > 0 for poly in shapes.values())
    final = quality(shapes, Polygon(spec["site"]["boundary"]))
    assert max(final.values()) < TOL
    areas = {rid: dict(brief_m2=area, first_box_m2=initial[rid].area, rhino_m2=rhino["room_areas_m2"][rid])
             for rid, area in targets.items()}
    assert all(abs(r["brief_m2"] - r["rhino_m2"]) <= TOL for r in areas.values())
    assert all(abs(shapes[rid].area - row["rhino_m2"]) <= TOL for rid, row in areas.items())
    # Infer both endpoints from the *same* reloaded door curve without using the report's door labels.
    measured_doors = {}
    for points in rhino["door_curves"]:
        line = LineString(points)
        ends = tuple(sorted(rid for rid, poly in shapes.items() if poly.boundary.buffer(TOL).covers(line)))
        assert len(ends) == 2 and ends not in measured_doors and abs(line.length - width) <= TOL, (ends, points)
        measured_doors[ends] = line
    expected = {tuple(sorted(("@corridor", rid))) for rid in targets}
    if required:
        expected.add(PAIR)
    assert set(measured_doors) == expected
    backend_doors = {tuple(sorted(d["pair"])): LineString(d["line"]) for d in report["layout"]["doors"]}
    assert set(backend_doors) == expected and all(backend_doors[pair].equals(measured_doors[pair]) for pair in expected)
    line = measured_doors.get(PAIR)
    wall = shapes[PAIR[0]].boundary.intersection(shapes[PAIR[1]].boundary)
    direct = None
    if line is not None:
        assert wall.buffer(TOL).covers(line) and shapes["@corridor"].distance(line) > TOL
        direct = dict(pair=PAIR, world_endpoints_m=list(line.coords), width_m=line.length,
                      common_wall_covers_entire_door=True, touches_corridor=False)
    return dict(first_layout=dict(pair=pair_geometry(initial, width),
                                  all_rooms=quality(initial, Polygon(report["boundary"]["local_ring"]))),
                candidate_selection=report["prediction"]["candidate_selection"], attempts=report["attempts"],
                geometric_retries=len(report["attempts"])-1,
                rhino=dict(version=rhino["rhino"], pair=pair_geometry(shapes, width), all_spaces=final,
                           room_count=len(areas), door_count=len(measured_doors), corridor_door_count=len(targets),
                           direct_door=direct, all_room_areas_m2=areas, file_sha256=digest(folder / "儿科单元.3dm")),
                report_sha256=digest(folder / "report.json"), input_sha256=digest(folder / "input.json"),
                readback_sha256=digest(folder / "readback.json"))


def compare(b_dir):
    a_spec, b_spec = (read(folder / "input.json") for folder in (CONTROL, b_dir))
    assert a_spec["site"] == b_spec["site"] and a_spec["selected"] == b_spec["selected"] == "central"
    assert a_spec["program"]["required_connections"] == []
    assert b_spec["program"] == dict(a_spec["program"], required_connections=[list(PAIR)])
    edge = dict(pair=list(PAIR), kind="access", source="任务书", modes=["patient", "staff"], priority="hard")
    assert edge in b_spec["selected_edges"] and [e for e in b_spec["selected_edges"] if e != edge] == a_spec["selected_edges"]
    control, trial = (read(folder / "report.json") for folder in (CONTROL, b_dir))
    a, b = control["prediction"], trial["prediction"]
    assert all(a[k] == b[k] for k in ("layout_boxes_local_m", "models", "candidate_selection", "brief_area_ranges_m2"))
    return dict(room_pair=PAIR, fixed_room_count=9, door_width_m=b_spec["program"]["door_width_m"],
                models=b["models"], fixed_seed=b["candidate_selection"]["seed"], tolerance=TOL,
                identical_first_boxes_and_candidate_scores=True, A=measure(CONTROL, False), B=measure(b_dir, True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("b_dir", type=Path, nargs="?", default=HERE / "B")
    parser.add_argument("--output", type=Path, default=HERE / "直连对照.json")
    args = parser.parse_args()
    result = compare(args.b_dir)
    save(args.output, result)
    for group in ("A", "B"):
        case = result[group]
        print(group, case["first_layout"]["pair"], case["rhino"]["pair"], case["rhino"]["direct_door"])
