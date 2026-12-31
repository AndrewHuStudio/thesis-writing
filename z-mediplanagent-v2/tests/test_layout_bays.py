"""A structural axis and an internal partition have different jobs."""

from copy import deepcopy
import unittest

from services.geometry.fabric import fit_regions
from services.geometry.inputs import read
from services.geometry.regions import partition
from services.geometry.verification import inspect
from test_layout_regions import problem_for, rect


def two_bays():
    case = problem_for("", count=4, minimum=8, maximum=120, size=20)
    case["site"]["column_grid"] = dict(max_span=8.1, column_size=0.35)
    case["site"]["entrances"][0]["point"] = [4, 0]
    case["topology"]["links"][-1].update(a="1", b="3")
    g = dict(
        units="m",
        representation="orthogonal",
        outdoor=[],
        rooms=[
            dict(id=str(i), polygon=rect(*b))
            for i, b in enumerate([(2, 2, 5.3, 9), (5.3, 2, 9.4, 9), (9.4, 2, 17.4, 9), (2, 9, 17.4, 16.2)])
        ],
        frame=dict(x=[2, 9.4, 17.4], y=[2, 9, 16.2], open_spaces=[]),
    )
    return read(**case), g


class Frame(unittest.TestCase):
    def test_facade_door_jamb_does_not_graze_a_partition_without_a_pier(self):
        from services.geometry.fabric import outside_door
        from services.geometry.geometry import intersects
        from services.geometry.inputs import point
        from services.geometry.fabric import segment

        wall = (0, 3000, 3000, 9000)
        neighbor = (6000, 1000, 8500, 3000)
        slot = next(
            outside_door(
                (5900, 0),
                [(wall, -1)],
                lambda w, m: [neighbor],
                [],
                ((0, 0), (10000, 0), (10000, 9000), (0, 9000)),
                [(0, 3000, 6000, 8500)],
            )
        )
        a, b = map(point, segment(slot))
        self.assertFalse(intersects(a, b, neighbor))
        slot = next(
            outside_door(
                (5900, 0),
                [((0, 3000, 3000, 6000), -1)],
                lambda w, m: [neighbor],
                [],
                ((0, 0), (10000, 0), (10000, 9000), (0, 9000)),
                [],
            )
        )
        a, b = map(point, segment(slot))
        self.assertFalse(intersects(a, b, neighbor))

    def test_split_across_and_within_the_same_bay_without_a_post_on_every_wall(self):
        problem, g = two_bays()
        rooms, _ = partition(problem, g)
        result, issue = fit_regions(problem, rooms, frame=g["frame"])
        self.assertIsNone(issue)
        g.update(result)
        receipt, m = inspect(problem, g)
        self.assertTrue(all(receipt["checks"].values()))
        self.assertNotIn([5.3, 9], g["column_grid"]["columns"])
        self.assertEqual(len(g["column_grid"]["columns"]), 9)
        self.assertEqual(m["room_areas"]["3"], 110.88)
        self.assertEqual(m["structure"]["max_axis_span"], 8)
        self.assertEqual(m["structure"]["bays_per_room"]["3"], 2)
        self.assertGreaterEqual(m["structure"]["max_rooms_per_bay"], 2)
        bad = deepcopy(g)
        bad["column_grid"]["columns"].pop()
        with self.assertRaisesRegex(ValueError, "column_grid"):
            inspect(problem, bad)

    def test_moving_a_partition_does_not_move_a_frame(self):
        problem, g = two_bays()
        rooms, _ = partition(problem, g)
        first, _ = fit_regions(problem, rooms, frame=g["frame"])
        for row in g["rooms"][:2]:
            for p in row["polygon"]:
                if p[0] == 5.3:
                    p[0] = 5.7
        rooms, _ = partition(problem, g)
        second, _ = fit_regions(problem, rooms, frame=g["frame"])
        self.assertEqual(first["column_grid"], second["column_grid"])
        self.assertNotEqual(first["openings"], second["openings"])
        g.update(second)
        self.assertEqual(inspect(problem, g)[1]["room_areas"]["0"], 25.9)

    def test_profile_moves_the_divider_but_preserves_the_structural_supports(self):
        from agents.layout.layout_engine.dividers import refine
        from services.geometry.frame import frame_posts

        p, g = two_bays()
        rooms, _ = partition(p, g)
        before = frame_posts(p, rooms, g["frame"])
        goals = {"0": (3600, 7000), "1": (3800, 7000), "2": (7000, 8000), "3": (7200, 15400)}
        result, changes = refine(p, rooms, g["frame"], goals)
        self.assertGreater(len(changes), 0)
        self.assertEqual(result["0"].area, 25_200_000)
        self.assertEqual(frame_posts(p, result, g["frame"]), before)
        self.assertEqual(sum(r.area for r in rooms.values()), sum(r.area for r in result.values()))

    def test_same_site_different_function_sizes_change_bay_candidates(self):
        from agents.layout.layout_engine.bay_design import propose_spans

        self.assertNotEqual(propose_spans([(3450, 4300)] * 3), propose_spans([(3950, 4900)] * 3))

    def test_interior_pier_in_a_closed_room_is_rejected_instead_of_removed(self):
        problem, g = two_bays()
        rooms, _ = partition(problem, g)
        g["frame"]["x"] = [2, 8.9, 16.9, 17.4]
        g["frame"]["y"] = [2, 8.5, 16.2]
        result, issue = fit_regions(problem, rooms, frame=g["frame"])
        self.assertEqual((result, issue), (None, "column_in_room"))
        g["frame"]["x"] = [2, 10.2, 17.4]
        with self.assertRaisesRegex(ValueError, "frame.span"):
            fit_regions(problem, rooms, frame=g["frame"])

    def test_outer_grid_moves_to_facade_and_interrupted_axis_gets_a_support(self):
        from agents.layout.layout_engine.bay_design import close_perimeter
        from services.geometry.frame import frame_posts
        from services.geometry.regions import Region

        p, g = two_bays()
        rooms, _ = partition(p, g)
        rooms["3"] = Region.parse([[2, 9], [17.4, 9], [17.4, 16.2], [13, 16.2], [13, 13], [2, 13]])
        frame = dict(g["frame"], x=[0, 9.4, 19], y=[0, 9, 18])
        closed = close_perimeter(frame, rooms)
        self.assertEqual(closed["x"], [2, 9.4, 17.4])
        self.assertEqual(closed["y"], [2, 9, 16.2])
        posts, issue = frame_posts(p, rooms, closed)
        self.assertIsNone(issue)
        self.assertIn((9400, 13000), posts)
        self.assertNotIn((5300, 9000), posts)

    def test_from_an_empty_site_the_service_program_changes_widths_and_area(self):
        from agents.layout.layout_engine.field import allocate
        from agents.topology.contacts import realize

        p = problem_for("", count=10, minimum=5, maximum=52, size=24)
        p["site"]["column_grid"] = dict(max_span=8.4, column_size=0.35)
        p["topology"]["links"] = []
        for r in p["brief"]["rooms"]:
            if r["id"] in ("0", "7"):
                r.update(min_area=20, max_area=220, min_side=1.5)
            else:
                r.update(min_side=1.65)
        options = dict(
            site=p["site"],
            brief=p["brief"],
            organization=p["topology"],
            connectors=["0", "7"],
            target_m2=310,
            pitches=[([7200, 7800], [7800, 7200])],
            propose=realize,
        )
        dims = {str(i): [3500, 4200] for i in range(10)}
        dims["1"] = [1800, 3500]
        first = allocate(**options, dimensions=dims)
        dims["1"] = [5800, 6900]
        second = allocate(**options, dimensions=dims)
        for r in (first, second):
            self.assertEqual(r["status"], "feasible", r["trials"])
            self.assertEqual(len(r["measurements"]["room_areas"]), 10)
            self.assertGreater(r["measurements"]["structure"]["max_rooms_per_bay"], 1)
            self.assertTrue(
                all(k in options["connectors"] for k in r["measurements"]["structure"]["interior_posts"])
            )
        self.assertLess(first["measurements"]["room_areas"]["1"], second["measurements"]["room_areas"]["1"])

    def test_analyst_proposes_by_use_without_modifying_authorized_limits(self):
        from agents.analyst.scale_study import dimension_proposal

        sample = dict(id="a", function="卫生间", min_area=8, max_area=10, min_side=2)
        copy = deepcopy(sample)
        first = dimension_proposal(sample, False)
        second = dimension_proposal(dict(sample, function="磁共振室"), False)
        self.assertEqual(sample, copy)
        self.assertLess(first["goal_mm"][0], second["goal_mm"][0])
        self.assertLess(first["goal_mm"][1], second["goal_mm"][1])
        self.assertNotEqual(first["area_band"], second["area_band"])

    def test_unequal_exterior_cells_follow_area_not_cell_count(self):
        from agents.layout.layout_engine.field_mesh import exterior_patch

        boxes = {(i, 0): (i * 5000, 0, (i + 1) * 5000, 2000) for i in range(4)}
        patch = exterior_patch(boxes, {(0, 0)}, set(boxes) - {(0, 0)}, 19.5, 0)
        self.assertEqual(patch, {(1, 0), (2, 0)})
