"""Offline drawing must never promote a trial or silently mix revisions."""
from copy import deepcopy
import unittest
from xml.etree import ElementTree as ET

from test_layout_engine import data, witness
from services.geometry.inputs import mm
from research.plan_sheets import sheets


class SheetPair(unittest.TestCase):
    def setUp(self):
        self.state = data()
        self.state.update(candidate=witness(self.state), turn=8, versions={"brief": 2, "topology": 3})
        geo = self.state["candidate"]["geometry"]
        self.trial = dict(input_digest=self.state["candidate"]["receipt"]["input_digest"],
                          bounds_mm={r["id"]: list(map(mm, r["bounds"])) for r in geo["rooms"]})

    def test_candidate_replayed_and_same_rooms_on_both_sheets(self):
        before = deepcopy(self.state)
        topology, plan = sheets(self.state)
        for svg in [topology, plan]:
            root = ET.fromstring(svg)
            self.assertEqual({r.get("data-room") for r in root.findall(".//*[@data-room]")}, {"a", "b"})
            self.assertIn("拓扑第 3 版", "".join(root.itertext()))
        self.assertEqual(before, self.state)
        self.state["candidate"]["geometry"]["openings"].clear()
        with self.assertRaises(ValueError):
            sheets(self.state)

    def test_trial_retains_failed_contacts_without_becoming_a_candidate(self):
        self.state["candidate"] = None
        self.trial["bounds_mm"] = {"a": [13000, 9000, 17000, 13000], "b": [15000, 26000, 19000, 30000]}
        before = deepcopy(self.state)
        topology, plan = sheets(self.state, trial=self.trial, scale=150)
        missing = ET.fromstring(topology).findall(".//*[@data-status='missing']")
        self.assertEqual([(e.get("data-a"), e.get("data-b")) for e in missing], [("a", "b")])
        self.assertIn("离线诊断", plan.decode())
        self.assertIn("a–b", plan.decode())
        self.assertEqual(before, self.state)
        self.state["topology"]["version"] = 4
        with self.assertRaisesRegex(ValueError, "trial_revision"):
            sheets(self.state, trial=self.trial)

    def test_partial_trial_and_overlapping_boxes_cannot_claim_a_floor(self):
        self.state["candidate"] = None
        trial = deepcopy(self.trial)
        del trial["bounds_mm"]["a"]
        _, image = sheets(self.state, trial=trial)
        self.assertIn("局部试排", image.decode())
        self.assertNotIn('data-room="a"', image.decode())
        self.trial["bounds_mm"]["a"] = self.trial["bounds_mm"]["b"]
        with self.assertRaisesRegex(ValueError, "no_overlap"):
            sheets(self.state, trial=self.trial)
