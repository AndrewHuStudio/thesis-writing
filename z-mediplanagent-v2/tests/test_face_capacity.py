"""Single-box contact proofs use synthetic dimensions, never a saved layout."""
import unittest

from services.geometry.fabric import build
from services.geometry.verification import inspect
from services.geometry.inputs import read
from services.geometry.face_capacity import contact_shortage


def fan(widths, *, area=14, side=1.8, doors=1, column=0.3):
    def room(name, width, maximum):
        return dict(id=name, name=name, department="unit", function="test", access=["staff"],
                    min_area=1, max_area=maximum, min_side=width)

    rooms = [room("hub", side, area)]
    links = []
    for i, width in enumerate(widths):
        name = f"peer{i}"
        rooms.append(room(name, width, 40))
        links.append(dict(a=name, b="hub", kind="door", actors=["staff"], reason="access"))
    points = [dict(id=f"e{i}", role="staff", point=[10.651 + i, 0]) for i in range(doors)]
    bindings = [dict(id=p["id"], room="hub", actors=["staff"]) for p in points]
    site = dict(units="m", redline=[[0, 0], [50, 0], [50, 50], [0, 50]],
                buildable=[[1, 1], [49, 1], [49, 49], [1, 49]],
                column_grid=dict(column_size=column), entrances=points)
    return dict(site=site, brief=dict(rooms=rooms, journeys=[]),
                topology=dict(links=links, entrances=bindings))


class FaceCapacity(unittest.TestCase):
    def test_handoff_carries_only_measured_shortage_for_current_rejected_proposal(self):
        import json
        from graph.signals import signals
        from graph.state import initial
        data = fan([3] * 20, side=4, area=90)
        org = data.pop("topology")
        org["strategy"] = "不可转发的讨论"
        version = {"brief": 1, "prediction": 1}
        state = initial("任务", data["site"], [], "design") | data
        call = dict(tool_calls=[dict(function=dict(name="publish_topology", arguments=json.dumps(org)))])
        state.update(role="lead", versions=version, turn=4, history={"topology": [[call, {}]]},
                     events=[dict(role="topology", action="publish_topology", turn=3, versions=version),
                             dict(role="topology", action="transfer", turn=4, target="lead")])
        for role in ("lead", "analyst"):
            hint = signals(state | {"role": role})["前序接面超限"]
            self.assertEqual(hint["上次提案轮次"], 3)
            self.assertEqual(hint["按单矩形和角柱复核"][0]["area_lower_m2"], 90.416)
            self.assertNotIn("不可转发", str(hint))
        self.assertNotIn("前序接面超限", signals(state | {"versions": {"brief": 2}}))
        self.assertNotIn("前序接面超限", signals(state | {"topology": org}))

    def test_many_contacts_have_a_conservative_advisory_before_expensive_search(self):
        from services.geometry.face_capacity import perimeter_shortages
        data = fan([3] * 20, side=4, area=90)
        p = read(**data)
        self.assertIsNone(contact_shortage(p))  # the existing search limit is unchanged
        check = perimeter_shortages(p)
        self.assertEqual(len(check), 1)
        self.assertEqual(check[0]["room"], "hub")
        self.assertEqual(check[0]["min_perimeter_mm"], 53208)
        self.assertEqual(check[0]["area_lower_m2"], 90.416)
        self.assertEqual(check[0]["neighbors"], 20)
        data["brief"]["rooms"][0]["max_area"] = 90.416
        self.assertEqual(perimeter_shortages(read(**data)), [])

    def test_advisory_never_double_counts_door_and_window_on_same_face(self):
        from services.geometry.face_capacity import perimeter_shortages
        args = fan([3] * 20, side=4, area=90.416)
        args["topology"]["links"].append(dict(a="peer1", b="hub", kind="window", actors=[], reason="service"))
        self.assertEqual(perimeter_shortages(read(**args)), [])

    def test_perimeter_alone_overlooks_opposite_face_lengths(self):
        widths = [1.5, 1.8, 1.8, 2, 2.4, 2.8, 3, 3.3, 3.3, 3.5]
        for order in (widths, widths[::-1]):
            problem = read(**fan(order))
            proof = contact_shortage(problem)
            self.assertIsNotNone(proof)
            self.assertEqual(proof["scope"], "single_axis_aligned_box_corner_posts")
            self.assertEqual(proof["room"], "hub")
            self.assertEqual(set(proof["neighbors"]), set(problem.rooms) - {"hub"})
            self.assertEqual(proof["interface_count"], 10)
            self.assertEqual(proof["entrance_count"], 1)
            self.assertEqual(proof["area_lower_m2"], 14.0472)
            self.assertEqual(proof["max_area_m2"], 14)
            self.assertEqual(proof["opening_mm"], [1302])
            self.assertIsNone(contact_shortage(read(**fan(order, area=14.0472))))

    def check_witness(self, args, boxes):
        problem = read(**args)
        geometry, error = build(problem, boxes)
        self.assertIsNone(error)
        receipt, _ = inspect(problem, geometry)
        self.assertTrue(all(receipt["checks"].values()))
        self.assertIsNone(contact_shortage(problem))

    def test_all_four_neighbors_can_extend_over_corners(self):
        args = fan([3] * 4, area=1.700416, side=1.304, column=0.301)
        args["topology"]["entrances"][0]["room"] = "peer0"
        self.check_witness(args, dict(hub=(10000, 10000, 11304, 11304),
                                      peer0=(8304, 7000, 11304, 10000),
                                      peer1=(7000, 10000, 10000, 13000),
                                      peer2=(10000, 11304, 13000, 14304),
                                      peer3=(11304, 8304, 14304, 11304)))
        # Odd column widths protect 151 mm at each end plus 1 mm clearance.
        args["brief"]["rooms"][0].update(min_side=1.303, max_area=1.697809)
        proof = contact_shortage(read(**args))
        self.assertEqual(proof["opening_mm"], [1304])
        self.assertEqual(proof["area_lower_m2"], 1.700416)

    def test_two_exterior_doors_share_endpoint_posts(self):
        args = fan([1.302] * 3, area=2.999808, side=1.302, doors=2)
        self.check_witness(args, dict(hub=(10000, 10000, 12304, 11302),
                                      peer0=(8000, 10000, 10000, 11302),
                                      peer1=(10000, 11302, 12304, 14302),
                                      peer2=(12304, 10000, 14304, 11302)))

    def test_only_distinct_pairs_with_apertures_use_wall_slots(self):
        args = fan([2] * 4, area=1.695204, side=1.302)
        links = args["topology"]["links"]
        self.assertIsNotNone(contact_shortage(read(**args)))
        links[-1].update(kind="indirect")
        links.append(dict(links[0], kind="wall", actors=[]))
        links.append(dict(links[0], kind="window", actors=[]))
        self.assertIsNone(contact_shortage(read(**args)))

    def test_missing_dimensions_and_incomplete_proofs_allow_search(self):
        from unittest.mock import patch
        args = fan([2] * 4, area=1.695204, side=1.302)
        with patch("services.geometry.face_capacity.MAX_NODES", 1):
            self.assertIsNone(contact_shortage(read(**args)))
        del args["brief"]["rooms"][1]["min_side"]
        self.assertIsNone(contact_shortage(read(**args)))
        self.assertIsNone(contact_shortage(read(**fan([2] * 50, area=14))))

    def test_equal_width_neighbors_keep_their_distinct_contacts(self):
        proof = contact_shortage(read(**fan([3] * 9, side=2, area=11)))
        self.assertIsNotNone(proof)
        self.assertEqual(proof["interface_count"], 9)
        self.assertGreater(proof["area_lower_m2"], 11)
