"""Indoor comparisons from the building door, without a redline approach or a room centroid."""
import unittest

from services.geometry.door_spans import measure
from services.geometry.fabric import build
from services.geometry.inputs import read
from services.geometry.verification import inspect


def example():
    site = dict(units="m", redline=[[0, 0], [14, 0], [14, 11], [0, 11]],
                buildable=[[0.5, 0.5], [13, 0.5], [13, 10], [0.5, 10]],
                entrances=[dict(id="west", point=[0, 2], role="patient")])
    rooms = [dict(id=k, name=k, function=k, department="门诊", min_area=12, max_area=20,
                  access=["patient", "staff"]) for k in ("lobby", "hall", "clinic")]
    brief = dict(rooms=rooms, journeys=[dict(id="visit", actor="patient", stops=["hall", "clinic"])])
    topology = dict(links=[dict(a=a, b=b, actors=["patient"], kind="door", reason="就诊")
                           for a, b in (("lobby", "hall"), ("clinic", "hall"))],
                    entrances=[dict(id="west", room="lobby", actors=["patient", "staff"])],
                    journey_routes=[dict(journey="visit", entrance="west")])
    return site, brief, topology


def verified(site, brief, topology, boxes=None):
    problem = read(site, brief, topology)
    if boxes is None:
        boxes = dict(lobby=(1000, 1000, 5000, 5000), hall=(5000, 1000, 9000, 5000),
                     clinic=(5000, 5000, 9000, 9000))
    geometry, error = build(problem, boxes)
    if error:
        raise AssertionError(error)
    _, measured = inspect(problem, geometry)
    return problem, geometry, measured["journey_paths"]


class DoorSpans(unittest.TestCase):
    def test_sum_both_segments_before_rounding(self):
        source = verified(*example())
        # Centres in metres (1,2) -> (5,3) -> (7,5). sqrt(17) + sqrt(8) = 6.95153...
        self.assertEqual(measure(*source), [dict(doors=2, status="measured", span_mm=6952)])

    def test_actor_specific_controlled_door_and_original_order(self):
        site, brief, org = example()
        brief["journeys"].append(dict(id="work", actor="staff", stops=["lobby", "hall"]))
        org["journey_routes"].append(dict(journey="work", entrance="west"))
        org["links"].append(dict(a="hall", b="lobby", kind="controlled_door", actors=["staff"], reason="医护"))
        p, geometry, paths = verified(site, brief, org)
        # The controlled opening's centre is 175 mm off the entrance axis.
        self.assertEqual(measure(p, geometry, dict(reversed(paths.items()))), [
            dict(doors=2, status="measured", span_mm=6952),
            dict(doors=1, status="measured", span_mm=4004)])

    def test_unassigned_entrance_does_not_assume_a_start(self):
        site, brief, org = example()
        del org["journey_routes"]
        self.assertEqual(measure(*verified(site, brief, org)), [dict(doors=1, status="unassigned_entrance")])

    def test_multiple_authorized_doors_are_ambiguous(self):
        site, brief, org = example()
        org["links"].append(dict(a="hall", b="lobby", kind="controlled_door", actors=["patient"], reason="分时"))
        self.assertEqual(measure(*verified(site, brief, org)), [dict(doors=2, status="ambiguous_door")])

    def test_return_through_same_door_does_not_measure_as_zero(self):
        site, brief, org = example()
        brief["journeys"][0]["stops"].append("hall")
        self.assertEqual(measure(*verified(site, brief, org)), [dict(doors=3, status="retrace")])

    def test_same_wall_is_not_a_path_through_the_room(self):
        site, brief, org = example()
        brief["rooms"][1]["max_area"] = 32
        boxes = dict(lobby=(1000, 1000, 5000, 5000), hall=(5000, 1000, 9000, 9000),
                     clinic=(1000, 5000, 5000, 9000))
        self.assertEqual(measure(*verified(site, brief, org, boxes)), [dict(doors=2, status="obstructed")])

    def test_column_in_the_line_of_sight_invalidates_the_span(self):
        p, geometry, paths = verified(*example())
        geometry["column_grid"]["columns"].append([3, 2.5])
        self.assertEqual(measure(p, geometry, paths), [dict(doors=2, status="obstructed")])

    def test_missing_path_or_authorized_door_is_inconsistent(self):
        p, geometry, paths = verified(*example())
        with self.assertRaises(ValueError):
            measure(p, geometry, {})
        with self.assertRaises(ValueError):
            measure(p, geometry | {"entrances": []}, paths)
        for opening in (dict(kind="window", actors=[]), dict(kind="controlled_door", actors=["staff"])):
            geometry["openings"][0].update(opening)
            with self.assertRaises(ValueError):
                measure(p, geometry, paths)
