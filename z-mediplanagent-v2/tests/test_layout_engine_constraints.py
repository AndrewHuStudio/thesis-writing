"""Physical and semantic counterexamples for the public geometry API."""
from copy import deepcopy
from hashlib import sha256
import json
from itertools import pairwise
import unittest

from agents.layout import layout_engine
from services.geometry.verification import verify
from test_layout_engine import data, witness


def chain(count):
    args = data()
    rooms, links = args["brief"]["rooms"], args["topology"]["links"]
    for i in range(2, count):
        key = chr(ord("a") + i) if i < 26 else f"room{i}"
        links.append(dict(links[0], a=rooms[-1]["id"], b=key))
        rooms.append(dict(rooms[0], id=key))
    return args


def contact_load(count, *, fork=False):
    """Synthetic graph only. No clinical program or coordinates are supplied."""
    args = chain(count)
    rooms = args["brief"]["rooms"]
    args["brief"]["journeys"][0]["stops"] = [rooms[0]["id"], rooms[-1]["id"]]
    if fork:
        args["topology"]["links"][-1]["a"] = rooms[count // 2]["id"]
    return args


def resign(candidate, args):
    def digest(value):
        return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":")).encode()).hexdigest()

    source, shape = digest(args), digest(candidate["geometry"])
    candidate["id"] = digest([source, shape])
    candidate["receipt"].update(candidate_id=candidate["id"],
                                input_digest=source, geometry_digest=shape)


class Replay(unittest.TestCase):
    def test_four_pairwise_contacts_have_a_proof_only_for_this_rectangle_representation(self):
        from services.geometry.precheck import repair_summary
        args = chain(4)
        links = args["topology"]["links"]
        links.extend(dict(a=a, b=b, kind=kind, actors=[], reason="界面") for a, b, kind in (
            ("a", "c", "wall"), ("d", "a", "window"), ("b", "d", "wall")))
        before = deepcopy(args)
        result = layout_engine.solve(**args)
        self.assertEqual(args, before)
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["candidates"], [])
        conflict, = result["conflicts"]
        self.assertEqual(conflict, dict(owner="Topology", code="rectangle_contact_conflict",
                                        rooms=["a", "b", "c", "d"], scope="single_axis_aligned_box"))
        self.assertEqual(repair_summary(conflict), conflict)
        self.assertIsNone(repair_summary(conflict | {"rooms": ["a", "b", "c", "c"]}))
        self.assertIsNone(repair_summary(conflict | {"scope": "all_geometry"}))

    def test_indirect_route_and_repeated_contact_pair_do_not_prove_four_mutual_interfaces(self):
        args = chain(4)
        links = args["topology"]["links"]
        links.extend(dict(a=a, b=b, kind=kind, actors=[], reason="界面") for a, b, kind in (
            ("a", "c", "wall"), ("d", "a", "indirect"), ("b", "d", "wall"), ("a", "b", "wall")))
        result = layout_engine.solve(**args)
        self.assertNotEqual(result["status"], "infeasible")
        self.assertFalse(any(c["code"] == "rectangle_contact_conflict" for c in result["conflicts"]))

    def test_same_unhandled_constraint_is_rejected_on_replay(self):
        original = witness(data())
        for field in ("link", "room", "journey", "brief", "topology", "overflow"):
            with self.subTest(field=field):
                args, candidate = data(), deepcopy(original)
                if field == "overflow":
                    args["brief"]["rooms"][0].update(min_area=10**400, max_area=10**401)
                else:
                    target = {"link": args["topology"]["links"][0], "room": args["brief"]["rooms"][0],
                              "journey": args["brief"]["journeys"][0], "brief": args["brief"],
                              "topology": args["topology"]}[field]
                    target["min_width"] = 70
                resign(candidate, args)
                with self.assertRaises(ValueError):
                    verify(candidate=candidate, **args)
                result = layout_engine.solve(**args)
                self.assertEqual(result["status"], "unknown")
                self.assertFalse(result["candidates"])

    def test_upstream_revision_and_purpose_are_checked_before_geometry(self):
        for change in ("brief_digest", "project_version", "purpose", "repeated"):
            with self.subTest(change=change):
                args = data()
                if change == "brief_digest":
                    args["topology"]["brief_digest"] = "stale"
                elif change == "project_version":
                    args["brief"]["project_version"] = 3
                    args["topology"]["project_version"] = 2
                elif change == "purpose":
                    args["topology"]["entrances"][0]["actors"] = ["staff"]
                elif change == "repeated":
                    args["brief"]["journeys"][0]["stops"] = ["a", "a"]
                self.assertEqual(layout_engine.solve(**args)["status"], "invalid")

    def test_countersigned_tampering_rejected_by_actual_geometry(self):
        args = data()
        base = witness(args)
        for defect in ("missing", "overlap", "area", "interface", "post", "door", "external", "access"):
            with self.subTest(defect=defect):
                c = deepcopy(base)
                g = c["geometry"]
                a, b = g["rooms"]
                if defect == "missing":
                    g["rooms"].pop()
                elif defect == "area":
                    b["bounds"] = [10, 10, 11, 11]
                elif defect == "overlap":
                    b["bounds"] = list(a["bounds"])
                elif defect == "interface":
                    b["bounds"] = [10, 10, 14, 14]
                elif defect == "post":
                    g["column_grid"]["columns"].append(g["openings"][0]["segment"][0])
                elif defect == "door":
                    g["openings"][0]["segment"] = [[10, 10], [11, 10]]
                elif defect == "external":
                    g["entrances"][0]["segment"][0] = args["site"]["entrances"][0]["point"]
                elif defect == "access":
                    g["openings"][0]["actors"].append("dirty")
                resign(c, args)
                with self.assertRaises(ValueError):
                    verify(candidate=c, **args)

    def test_concave_notch_between_corners_is_not_covered(self):
        args = data()
        base = witness(args)
        x, y, right, top = base["geometry"]["rooms"][0]["bounds"]
        args["site"]["buildable"] = [
            [5, 6], [x + 0.5, 6], [x + 0.5, y + 1], [x + 1.5, y + 1],
            [x + 1.5, 6], [54, 6], [54, 43], [5, 43],
        ]
        resign(base, args)
        with self.assertRaisesRegex(ValueError, "site_boundary"):
            verify(candidate=base, **args)
        witness(args)

    def test_window_and_indirect_preserve_order_and_real_intermediate_stop(self):
        args = chain(3)
        links = args["topology"]["links"]
        links[1]["kind"] = "controlled_door"
        links.append(dict(links[0], b="c", kind="indirect"))
        links.append(dict(links[0], b="c", kind="window", actors=[]))
        args["brief"]["journeys"][0]["stops"] = ["a", "c", "b"]
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "feasible", result)
        c = result["candidates"][0]
        self.assertEqual(verify(candidate=c, **args), c["receipt"])
        self.assertEqual(result["measurements"]["journey_paths"]["out"], ["a", "b", "c", "b"])
        self.assertEqual({d["kind"] for d in c["geometry"]["openings"]},
                         {"door", "controlled_door", "window"})
        links[1]["actors"] = ["staff"]
        self.assertEqual(layout_engine.solve(**args)["status"], "infeasible")

    def test_all_declared_actors_and_unauthorized_stations(self):
        for actor in ("patient", "staff", "clean", "dirty", "specimen", "medicine"):
            with self.subTest(actor=actor):
                args = data()
                for room in args["brief"]["rooms"]:
                    room.update(access=sorted({"patient", "staff", actor}))
                args["brief"]["journeys"][0]["actor"] = actor
                args["topology"]["links"][0].update(kind="controlled_door", actors=[actor])
                args["topology"]["entrances"][1]["actors"] = [actor]
                witness(args)
                args["brief"]["rooms"][0]["access"].remove(actor)
                self.assertEqual(layout_engine.solve(**args)["status"], "invalid")


class Search(unittest.TestCase):
    def test_entry_room_cannot_lose_its_interface_to_later_contacts(self):
        for count in (19, 24):
            with self.subTest(count=count):
                candidate = witness(contact_load(count))
                openings = candidate["geometry"]["openings"]
                self.assertEqual(len(openings), count - 1)
                self.assertIn(("a", "b"), {(item["a"], item["b"]) for item in openings})
                self.assertEqual({door["room"] for door in candidate["geometry"]["entrances"]}, {"a", "b"})

    def test_declared_contacts_and_branch_change_under_same_probe_limit(self):
        for count in (24, 75):
            for fork in (False, True):
                with self.subTest(count=count, fork=fork):
                    args = contact_load(count, fork=fork)
                    result = layout_engine.solve(**args)
                    self.assertEqual(result["status"], "feasible", result["measurements"])
                    metrics = result["measurements"]
                    self.assertEqual(metrics["attempt_limit"], 6000)
                    self.assertLessEqual(metrics["attempts"], metrics["attempt_limit"])
                    self.assertEqual(metrics["deepest_placed"], count)
                    self.assertGreaterEqual(metrics["dimension_probes"], count)
                    self.assertLessEqual(metrics["dimension_probes"], metrics["attempts"])
                    c = result["candidates"][0]
                    self.assertEqual(verify(candidate=c, **args), c["receipt"])
                    self.assertEqual(len(c["geometry"]["rooms"]), count)
                    self.assertEqual({(item["a"], item["b"]) for item in c["geometry"]["openings"]},
                                     {(item["a"], item["b"]) for item in args["topology"]["links"]})
                    ordered = [room["id"] for room in args["brief"]["rooms"]]
                    expected = ordered[:count // 2 + 1] + ordered[-1:] if fork else ordered
                    self.assertEqual(metrics["journey_paths"]["out"], expected)

    def test_varying_area_bands_preserve_posts_and_all_rooms(self):
        args = contact_load(75)
        rooms = args["brief"]["rooms"]
        for index, room in enumerate(rooms):
            room.update(min_area=10 + index % 5, max_area=15 + index % 5)
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "feasible", result["measurements"])
        self.assertLessEqual(result["measurements"]["dimension_probes"],
                             result["measurements"]["attempts"])
        candidate = result["candidates"][0]
        receipt = verify(candidate=candidate, **args)
        self.assertEqual(receipt, candidate["receipt"])
        self.assertTrue(receipt["checks"]["column_grid"])
        actual = result["measurements"]["room_areas"]
        self.assertEqual(len(actual), len(rooms))
        for room in rooms:
            self.assertLessEqual(room["min_area"], actual[room["id"]])
            self.assertLessEqual(actual[room["id"]], room["max_area"])

    def test_room_work_limit_reports_unknown_without_partial_witness(self):
        args = chain(600)
        for room in args["brief"]["rooms"]:
            room.update(min_area=2, max_area=3)
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["conflicts"][0]["code"], "room_budget")
        self.assertEqual(result["measurements"].get("attempts", 0), 0)
        self.assertEqual(result["candidates"], [])

    def test_indirect_authorization_needs_intermediate_door_even_if_direct_exists(self):
        args = chain(3)
        links = args["topology"]["links"]
        links.extend([dict(links[0], b="c"), dict(links[0], b="c", kind="indirect")])
        witness(args)
        links[1]["actors"] = ["staff"]
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["conflicts"][0]["code"], "indirect_no_path")

    def test_internal_unassigned_cell_and_exterior_notch(self):
        from services.geometry.geometry import has_void

        strips = [(0, 0, 3, 1), (0, 2, 3, 3), (0, 1, 1, 2)]
        self.assertFalse(has_void(strips))
        strips.append((2, 1, 3, 2))
        self.assertTrue(has_void(strips))
        strips.append((1, 1, 2, 2))
        self.assertFalse(has_void(strips))

    def test_changed_connections_change_the_actual_floor(self):
        contacts = []
        for kind in ("chain", "star", "cycle"):
            args = chain(4)
            links = args["topology"]["links"]
            if kind == "star":
                for edge in links:
                    edge["a"] = "a"
            if kind == "cycle":
                links.append(dict(links[0], a="d", b="a"))
            geometry = witness(args)["geometry"]
            boxes = {row["id"]: row["bounds"] for row in geometry["rooms"]}
            self.assertEqual({(item["a"], item["b"]) for item in geometry["openings"]},
                             {(edge["a"], edge["b"]) for edge in links})
            contacts.append(boxes)
        self.assertNotEqual(contacts[0], contacts[1])
        self.assertNotEqual(contacts[1], contacts[2])
        self.assertNotEqual(contacts[0], contacts[2])

    def test_no_proof_when_unsupported_dimensions_or_probe_budget_exhausted(self):
        for defect in ("size", "width", "budget"):
            with self.subTest(defect=defect):
                args = data()
                if defect == "size":
                    args["brief"]["rooms"][0].update(min_area=10**400, max_area=10**401)
                elif defect == "width":
                    args["topology"]["links"][0]["min_width"] = 70
                else:
                    for room in args["brief"]["rooms"]:
                        room.update(min_area=0.1, max_area=0.11)
                result = layout_engine.solve(**args)
                self.assertEqual(result["status"], "unknown")
                self.assertFalse(result["candidates"])
                if defect == "budget":
                    self.assertEqual(result["conflicts"][0]["code"], "attempt_limit")
                    self.assertEqual(result["measurements"]["attempts"],
                                     result["measurements"]["attempt_limit"])

    def test_wall_without_opening_requires_real_common_boundary(self):
        args = data()
        args["brief"]["journeys"] = []
        args["topology"]["links"][0].update(kind="wall", actors=[])
        result = layout_engine.solve(**args)
        c = witness(args)
        self.assertIn("journey_sequences", c["receipt"]["pending"])
        self.assertEqual(c["geometry"]["openings"], [])
        self.assertGreater(result["measurements"]["shared_walls"][0]["length"], 0)
        self.assertGreater(result["measurements"]["max_wall_span"], 0)
        a, b = [row["bounds"] for row in c["geometry"]["rooms"]]
        lengths = [min(a[k + 2], b[k + 2]) - max(a[k], b[k]) for k in (0, 1)]
        self.assertEqual(min(lengths), 0)
        self.assertAlmostEqual(max(lengths), result["measurements"]["shared_walls"][0]["length"])
        c["geometry"]["rooms"][1]["bounds"] = [10, 10, 14, 14]
        resign(c, args)
        with self.assertRaisesRegex(ValueError, "interfaces"):
            verify(candidate=c, **args)


    def test_changed_span_reaches_coordinates_and_supports(self):
        args = data()
        old = witness(args)["geometry"]
        args["site"]["column_grid"] = {"max_span": 3, "column_size": 0.25}
        new = witness(args)["geometry"]
        self.assertNotEqual(new["rooms"], old["rooms"])
        self.assertEqual(new["column_grid"]["column_size"], 0.25)
        columns = new["column_grid"]["columns"]
        for room in new["rooms"]:
            box = room["bounds"]
            for k in (0, 1):
                for c in (box[1-k], box[3-k]):
                    chain = sorted(p[k] for p in columns if p[1-k] == c and box[k] <= p[k] <= box[k+2])
                    self.assertEqual([chain[0], chain[-1]], [box[k], box[k+2]])
                    self.assertTrue(all(end - start <= 3.000001 for start, end in pairwise(chain)))

    def test_span_below_prototype_door_is_not_a_global_proof(self):
        args = data()
        args["site"]["column_grid"] = {"max_span": 1.0}
        result = layout_engine.solve(**args)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["conflicts"][0]["code"], "span_opening_conflict")
        self.assertEqual(result["measurements"].get("attempts", 0), 0)

    def test_nine_room_branching_does_not_starve_alternative_contacts(self):
        args = chain(9)
        args["brief"]["journeys"][0]["stops"] = ["a", "i"]
        c = witness(args)
        self.assertEqual(len(c["geometry"]["rooms"]), 9)
        self.assertEqual(len(c["geometry"]["openings"]), 8)

    def test_malformed_or_unsupported_inputs_are_not_solved(self):
        for field, value, status in (
            ("units", "ft", "invalid"), ("column_grid", {"x": [1]}, "unknown"),
            ("buildable", [[0, 0], [20, 10], [0, 5], [10, 0]], "invalid"),
            ("buildable", [[1, 1], [55, 1], [55, 52], [1, 5]], "invalid"),
            ("buildable", [[5, 5], [6, 5], [6, 6], [5, 5], [5, 5]], "invalid"),
            ("column_grid", {"column_size": 0.3001}, "unknown"),
        ):
            with self.subTest(field=field, value=value):
                args = data()
                args["site"][field] = value
                result = layout_engine.solve(**args)
                self.assertEqual(result["status"], status)
                self.assertFalse(result["candidates"])
                self.assertTrue(result["conflicts"])

    def test_closed_and_fine_triangles_reach_the_actual_area_proof(self):
        for points, area in (([[5, 5], [6, 5], [6, 6], [5, 5]], 0.5),
                             ([[5, 5], [6, 5], [6, 6.0001]], 0.50005)):
            with self.subTest(points=points):
                args = data()
                args["site"]["buildable"] = points
                result = layout_engine.solve(**args)
                self.assertEqual(result["status"], "infeasible")
                self.assertEqual(result["candidates"], [])
                self.assertEqual(result["measurements"]["buildable_area"], area)
                self.assertEqual(result["conflicts"][0]["code"], "minimum_exceeds_buildable")
