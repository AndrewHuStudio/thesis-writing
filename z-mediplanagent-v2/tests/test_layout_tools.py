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
