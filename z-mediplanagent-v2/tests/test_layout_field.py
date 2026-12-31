"""Allocate independent units and shared circulation on an empty polygonal site."""
import unittest

from services.geometry.verification import verify
from services.documents.spatial_program import derive
from agents.layout.layout_engine.field import allocate
from agents.topology.contacts import realize
from test_layout_regions import problem_for


class FloorField(unittest.TestCase):
    def inputs(self):
        p = problem_for("模拟设计委托，保留一处内庭的采光功能。", count=12, size=26)
        site, brief = p["site"], p["brief"]
        site["buildable"] = [[1,1],[23,1],[25,5],[25,23],[1,23]]
        site["entrances"].append(dict(id="b", point=[12,26], role="patient"))
        for r in brief["rooms"]:
            r["max_area"] = 160 if r["id"] in ("0","4","7") else 24
        brief["audit"]["spatial_program"] = derive(brief["audit"]["requirements"],brief["basis"],brief["rooms"])
        intent = dict(links=[], entrances=[dict(id="start", room="0", actors=["patient"]),
                                           dict(id="b", room="7", actors=["patient"])])
        return dict(site=site,brief=brief,organization=intent,connectors=["0","4","7"],
                    propose=realize,pitches=[(3400,3900)],target_m2=290)

    def test_unverified_interior_supports_cannot_pass(self):
        result = allocate(**self.inputs())
        self.assertFalse(result["candidates"])
        self.assertTrue(any(t.get("issue") == "interior_support_unverified" for t in result["trials"]))

    def test_multiple_entries_shared_service_and_enclosed_open_space(self):
        data = self.inputs()
        site, brief = data["site"],data["brief"]
        site["column_grid"] = dict(column_size=0.3)
        result = allocate(**data, wall_span=6)
        self.assertLessEqual(result["measurements"]["max_wall_span"], 6)
        self.assertEqual(result["status"],"feasible",result["trials"])
        c, = result["candidates"]
        self.assertEqual(verify(site=site,brief=brief,topology=result["topology"],candidate=c), c["receipt"])
        self.assertEqual(len(c["geometry"]["rooms"]), 12)
        self.assertEqual(len(c["geometry"]["entrances"]), 2)
        self.assertEqual(len(c["geometry"]["outdoor"]), 1)
        self.assertTrue(result["measurements"]["journey_paths"]["visit"])

    def test_proposals_cannot_remove_requested_links(self):
        data = self.inputs()
        data["organization"]["links"] = [dict(a="0", b="1", actors=["patient"],kind="door",reason="直接联系")]
        data["propose"] = lambda brief, org, carriers, pairs: org | {"links":[]}
        result = allocate(**data)
        self.assertEqual(result["candidates"], [])
        self.assertTrue(any(t.get("issue")=="lost_link" for t in result["trials"]))
