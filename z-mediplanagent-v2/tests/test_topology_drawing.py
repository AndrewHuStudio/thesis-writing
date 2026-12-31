"""Offline readback of the printable topology, independent of the task journal."""
import unittest
from xml.etree import ElementTree as ET

from services.drawing.topology import render_topology
from services.geometry.inputs import digest
from test_layout_engine import data


class TopologyDrawing(unittest.TestCase):
    def test_sheet_preserves_room_identifiers_parallel_links_and_entries(self):
        source = data()
        brief, topology = source["brief"], source["topology"]
        brief["rooms"][0]["name"] = "接待 & <候诊>"
        brief["rooms"].append({"id": "Z", "name": "设备间"})
        topology["links"].append(dict(a="b", b="a", kind="window", actors=[]))
        topology["brief_digest"] = digest(brief)
        sheet = render_topology(brief, topology)
        self.assertEqual(sheet, render_topology(brief, topology))
        svg = ET.fromstring(sheet)
        self.assertEqual([svg.get("width"), svg.get("height")], ["420mm", "297mm"])
        self.assertCountEqual([g.get("data-room") for g in svg.findall(".//*[@data-room]")],
                              ["a", "b", "Z"])
        self.assertCountEqual([g.get("data-kind") for g in svg.findall(".//*[@data-kind]")],
                              ["door", "window", "entrance", "entrance"])
        text = "".join(svg.itertext())
        for item in ("接待 & <候诊>", "设备间", "south", "north", "传递窗", "空间拓扑图"):
            self.assertIn(item, text)
        self.assertNotIn("未落实", text)
        brief["rooms"][0]["name"] = "已修改"
        with self.assertRaises(ValueError):
            render_topology(brief, topology)

    def test_replay_matches_either_direction_but_requires_kind_and_entry_binding(self):
        source = data()
        brief, topology = source["brief"], source["topology"]
        topology["links"].extend([
            dict(a="a", b="b", kind="controlled_door", actors=["staff"]),
            dict(a="a", b="b", kind="window", actors=[]),
        ])
        geometry = dict(openings=[dict(a="b", b="a", kind="door", actors=["patient"]),
                                  dict(a="b", b="a", kind="controlled_door", actors=["patient"])],
                        entrances=[dict(id="south", room="a", actors=["patient"]),
                                   dict(id="north", room="a", actors=["staff"])])
        svg = ET.fromstring(render_topology(brief, topology, geometry=geometry,
                                             caption="本轮比较", note="未完成"))
        status = [(g.get("data-kind"), g.get("data-a"), g.get("data-b"), g.get("data-status"))
                  for g in svg.findall(".//*[@data-kind]")]
        self.assertCountEqual(status, [("door", "a", "b", "matched"),
                                       ("controlled_door", "a", "b", "missing"),
                                       ("window", "a", "b", "missing"),
                                       ("entrance", "south", "a", "matched"),
                                       ("entrance", "north", "b", "missing")])
        for text in ("本轮比较", "未完成", "未落实 3", "受控门"):
            self.assertIn(text, "".join(svg.itertext()))

    def test_openings_cannot_certify_walls_or_indirect_paths(self):
        source = data()
        brief, topology = source["brief"], source["topology"]
        topology["links"] = [dict(a="a", b="b", kind=kind, actors=[])
                             for kind in ("wall", "indirect")]
        svg = ET.fromstring(render_topology(brief, topology, geometry=dict(openings=[], entrances=[])))
        self.assertCountEqual([g.get("data-kind") for g in svg.findall(".//*[@data-status='unchecked']")],
                              ["wall", "indirect"])
        self.assertIn("另核", "".join(svg.itertext()))
