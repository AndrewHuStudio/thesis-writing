"""A trip can collect something at a service window without entering its back room."""
from copy import deepcopy
import unittest

from agents.analyst.tools import publish_brief
from agents.layout.layout_engine import solve
from services.geometry.circulation import routes
from services.geometry.inputs import read
from services.geometry.review import inspect_project
from test_layout_engine_constraints import chain


def supplied():
    data = chain(3)
    data["brief"]["rooms"][2]["access"] = ["staff"]
    data["brief"]["journeys"][0]["windows"] = [{"room": "b", "peer": "c"}]
    data["topology"]["links"][1].update(kind="window", actors=[])
    data["topology"]["entrances"][1].update(room="c")
    data["topology"]["waiting_services"] = [dict(room="a", serves=["b"])]
    return data


class WindowJourneys(unittest.TestCase):
    def test_public_stop_and_physical_window_are_checked_separately(self):
        args = supplied()
        message, artifact = publish_brief.func(state={}, rationale="前台取物，后台补给", **args["brief"])
        self.assertTrue(artifact, message)
        args.update(artifact)
        result = solve(**args)
        self.assertEqual(result["status"], "feasible", result["conflicts"])
        self.assertEqual(result["measurements"]["journey_paths"]["out"], ["a", "b"])
        plan = result["candidates"][0]
        report = inspect_project(dict(args, candidate=plan))
        self.assertTrue(report["ok"])
        self.assertEqual(report["window_stops"], {"out": [{"room": "b", "peer": "c"}]})
        problem = read(**args)
        links = deepcopy(plan["geometry"]["openings"])
        for bad in ("door", "wall", "indirect"):
            links[1].update(kind=bad, actors=["staff"] if bad == "door" else [])
            conflict = routes(problem, links, plan["geometry"]["entrances"])[2]
            self.assertEqual(conflict["code"], "journey_window_missing")
            self.assertEqual(conflict["journey"], "out")

    def test_window_does_not_authorize_transit_or_replace_fixed_stop(self):
        args = supplied()
        brief = args["brief"]
        trip = brief["journeys"][0]
        fixed = [dict(id="out", actor="patient", stops=["a", "b", "c"])]
        self.assertIsNone(publish_brief.func(state={"journeys": fixed}, rationale="固定", **brief)[1])
        args["topology"]["waiting_services"][0]["serves"] = ["c"]
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "waiting_service_mismatch")
        args["topology"].pop("waiting_services")
        brief["rooms"][2]["access"].append("patient")
        args["topology"]["links"][0].update(kind="wall", actors=[])
        args["topology"]["links"].extend(
            [dict(a=x, b="c", kind="door", actors=["patient"], reason="借道") for x in "ab"])
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "journey_window_as_door")
        args["topology"]["links"].pop()
        args["topology"]["links"].append(dict(a="c", b="d", kind="door", actors=["patient"], reason="绕行"))
        args["topology"]["links"].append(dict(a="d", b="b", kind="door", actors=["patient"], reason="绕行"))
        brief["rooms"].append(dict(brief["rooms"][0], id="d"))
        self.assertEqual(solve(**args)["conflicts"][0]["code"], "journey_avoidance")
        self.assertEqual(trip["stops"], ["a", "b"])

    def test_invalid_or_duplicate_windows_rejected_at_both_boundaries(self):
        pair = dict(room="b", peer="c")
        for windows in ([pair, pair], [dict(room="c", peer="b")], [dict(room="b", peer="a")],
                        [dict(room="a", peer="missing")], ["c"], [], None):
            args = supplied()
            args["brief"]["journeys"][0]["windows"] = windows
            with self.subTest(windows=windows):
                self.assertIsNone(publish_brief.func(state={}, rationale="取物", **args["brief"])[1])
                with self.assertRaises(ValueError):
                    read(**args)

    def test_reviewed_intake_keeps_fixed_window_and_rejects_unknown_back_room(self):
        from app.constraints import validate
        from infrastructure.data import Denied
        args = supplied()["brief"]
        fixed = deepcopy(args["journeys"])
        extra = dict(journeys=fixed, requirements=[
            dict(id=r["id"], name=r["name"], min_area=12, max_area=16, min_side=2) for r in args["rooms"]])
        validate(extra)
        self.assertEqual(fixed, args["journeys"])
        _, result = publish_brief.func(state={"journeys": fixed}, rooms=args["rooms"], rationale="按固定业务")
        self.assertEqual(result["brief"]["journeys"], fixed)
        for peer in ("unknown", "a", "", None):
            fixed[0]["windows"][0]["peer"] = peer
            with self.assertRaises(Denied):
                validate(extra)
