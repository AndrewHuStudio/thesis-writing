"""Exercise the new tool boundary with real engine output and state injection."""
from copy import deepcopy
from json import dumps
import unittest
from xml.etree import ElementTree

from langchain_core.messages import AIMessage
from langgraph.graph import StateGraph
from langgraph.prebuilt import ToolNode

from agents.layout.tools import TOOLS
from services.drawing import draw
from services.geometry.review import review
from test_layout_engine import data


def call(state, placements):
    msg = AIMessage("", tool_calls=[dict(id="layout", name="solve", args={"placements": placements})])
    graph = StateGraph(dict)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.set_entry_point("tools")
    graph.set_finish_point("tools")
    return graph.compile().invoke({**state, "messages": [msg]})["messages"][0]


class LayoutTools(unittest.TestCase):
    def test_tool_draw_and_independent_replay(self):
        state = data()
        original = deepcopy(state)
        result = call(state, [])
        self.assertEqual(original, state)
        self.assertIsNotNone(result.artifact, result.content)
        item = result.artifact["candidate"]
        checked = review(**state, candidate=item)
        self.assertTrue(checked["ok"])
        self.assertEqual(checked["rooms"], 2)
        self.assertEqual(checked["entrances"], 2)
        self.assertEqual(checked["openings"], 1)
        self.assertTrue(checked["pending"])
        self.assertEqual(checked["candidate_id"], item["id"])
        self.assertEqual(checked["floor_area"], sum(checked["room_areas"].values()))
        self.assertNotIn('"bounds"', dumps(checked, allow_nan=False))
        svg = ElementTree.fromstring(draw(state["brief"], item))
        self.assertEqual(svg.get("data-candidate-id"), item["id"])
        self.assertEqual(len(svg.findall(".//*[@data-room]")), 2)
        state["brief"]["rooms"][0]["name"] = "变更"
        self.assertFalse(review(**state, candidate=item)["ok"])
        item["geometry"]["openings"].clear()
        self.assertFalse(review(**original, candidate=item)["ok"])
        with self.assertRaises(ValueError):
            draw(original["brief"], item)

    def test_layout_decision_reaches_wall(self):
        state = data()
        for side, axis in (("x_max", 0), ("y_max", 1)):
            result = call(state, [dict(anchor="a", room="b", side=side)])
            self.assertIsNotNone(result.artifact, result.content)
            rooms = result.artifact["candidate"]["geometry"]["rooms"]
            boxes = {r["id"]: r["bounds"] for r in rooms}
            self.assertEqual(boxes["a"][axis + 2], boxes["b"][axis])

    def test_no_candidate_for_invalid_or_blocked_work(self):
        state = data()
        self.assertIsNone(call(state, [dict(anchor="a", room="z", side="x_max")]).artifact)
        state["topology"]["links"].clear()
        result = call(state, [])
        self.assertIsNone(result.artifact)
        self.assertIn("Topology", result.content)
        self.assertIsNone(call({}, []).artifact)
        self.assertFalse(review(**state, candidate=None)["ok"])

    def test_invalid_state_and_inconclusive_search_are_distinct(self):
        state = data()
        state["brief"]["rooms"][0]["min_side"] = 4.001
        unknown = call(state, [])
        self.assertIsNone(unknown.artifact)
        self.assertIn("unknown", unknown.content)
        state["topology"].pop("links")
        for choices in ([], [dict(anchor="a", room="b", side="y_max")]):
            invalid = call(state, choices)
            self.assertIsNone(invalid.artifact)
            self.assertIn("invalid", invalid.content)

    def test_exhausted_search_reports_distribution_as_well_as_last_conflict(self):
        from agents.layout.tools import _feedback
        import json
        counts = {"empty_domain": 35, "column_grid": 3, "entrances": 1}
        note, artifact = _feedback(dict(status="unknown", conflicts=[dict(code="attempt_limit")],
                                        measurements=dict(attempts=40, rejected=counts, empty_by_room={"r": 35},
                                                          failed_entries=[dict(entry="e", room="t", count=1)],
                                                          last_conflict={"check": "entrances"})))
        self.assertIsNone(artifact)
        detail = json.loads(note[note.index("{"):])
        self.assertEqual(detail["rejected"], counts)
        self.assertEqual(detail["empty_by_room"], {"r": 35})
        self.assertEqual(detail["failed_entries"], [dict(entry="e", room="t", count=1)])
        self.assertEqual(detail["last_conflict"]["check"], "entrances")
        self.assertIn("不等于无解", note)

    def test_blocked_entrance_is_recorded_at_the_check_that_fails(self):
        from unittest.mock import patch
        from agents.layout.layout_engine.search import search
        from services.geometry.inputs import read
        state = data()
        problem = read(state["site"], state["brief"], state["topology"])
        with patch("services.geometry.fabric.outside_door", side_effect=lambda *args: iter(())), \
                patch("agents.layout.layout_engine.search.dimensions", return_value=[(4000, 4000)]):
            for limit in (8, 20):
                stats = {}
                self.assertIsNone(search(problem, stats, attempt_limit=limit))
                self.assertEqual(stats["attempts"], min(limit, 9))
                self.assertGreater(stats["rejected"]["entrances"], 0)
                self.assertEqual(stats["failed_entries"], [
                    dict(entry="south", room="a", count=stats["rejected"]["entrances"])])

    def test_contact_proof_reaches_layout_without_spending_a_search_or_suggesting_a_waiver(self):
        from json import loads
        from test_face_capacity import fan
        from services.geometry.precheck import organization_conflict
        from services.geometry.inputs import read

        state = fan([3] * 9, side=2, area=11)
        result = call(state, [])
        self.assertIsNone(result.artifact)
        self.assertTrue(result.content.startswith("infeasible"), result.content)
        detail = loads(result.content[result.content.index("{"):])
        self.assertEqual(detail["code"], "rectangle_face_capacity")
        self.assertEqual(detail["scope"], "single_axis_aligned_box_corner_posts")
        self.assertEqual(detail["owner"], "Topology")
        self.assertEqual(detail["room"], "hub")
        self.assertEqual(detail["interface_count"], 9)
        self.assertGreater(detail["area_lower_m2"], detail["max_area_m2"])
        self.assertNotIn("attempts", detail)
        problem = read(**state)
        self.assertIsNone(organization_conflict(problem, single_box=False))
        self.assertEqual(organization_conflict(problem)["code"], detail["code"])
