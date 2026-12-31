"""Read back the printable drawing independently of the design workflow."""
from copy import deepcopy
from itertools import pairwise
import unittest
from xml.etree import ElementTree as ET

from test_drawing import NS, specimen
from services.drawing.architectural import render_plan


class ArchitecturalPlan(unittest.TestCase):
    def test_print_scale_original_labels_and_checked_geometry(self):
        inputs, candidate = specimen()
        brief, geometry = inputs["brief"], candidate["geometry"]
        original = deepcopy((brief, geometry))
        note = "诊断图，待复核" + "甲" * 43
        svg = render_plan(brief, geometry, caption="一层平面图", note=note)
        self.assertEqual(original, (brief, geometry))
        root = ET.fromstring(svg)
        self.assertEqual((root.get("width"), root.get("height")), ("420mm", "297mm"))
        self.assertEqual(root.get("viewBox"), "0 0 420 297")
        text = [x.text for x in root.iter(NS + "text")]
        for item in ("一层平面图", note, "1:100"):
            self.assertIn(item, text)
        for room in brief["rooms"]:
            group = root.find(f".//*[@data-room='{room['id']}']")
            printed = "".join(t.text for t in group.iter(NS + "text"))
            self.assertIn(room["name"], printed)
            self.assertIn(room["id"], printed)
        self.assertFalse(root.findall(".//*[@id='index']"))
        for node in root.iter():
            for prop in ("stroke", "fill"):
                self.assertIn(node.get(prop), (None, "none", "#000", "#fff"))
        grid = geometry["column_grid"]
        posts = root.findall(".//*[@data-column]")
        self.assertEqual(len(posts), len(grid["columns"]))
        for tag, (x, y) in zip(posts, grid["columns"]):
            self.assertAlmostEqual(float(tag.get("width")), grid["column_size"] * 10)
            self.assertAlmostEqual(float(tag.get("height")), grid["column_size"] * 10)
            dx = float(tag.get("x")) - float(posts[0].get("x"))
            dy = float(tag.get("y")) - float(posts[0].get("y"))
            self.assertAlmostEqual(dx, (x - grid["columns"][0][0]) * 10)
            self.assertAlmostEqual(dy, (grid["columns"][0][1] - y) * 10)
        for key in ("x", "y"):
            ticks = grid[key]
            for a, b in [*pairwise(ticks), (ticks[0], ticks[-1])]:
                self.assertGreaterEqual(text.count(str(round((b - a) * 1000))), 2)
        self.assertEqual(len(root.findall(".//" + NS + "circle")),
                         2 * (len(grid["x"]) + len(grid["y"])))

    def test_shared_wall_cut_at_real_doors_and_window(self):
        inputs, candidate = specimen()
        geometry = candidate["geometry"]
        svg = render_plan(inputs["brief"], geometry, caption="局部平面图")
        root = ET.fromstring(svg)
        openings = root.findall(".//*[@data-opening]")
        self.assertCountEqual([e.get("data-opening") for e in openings],
                              ["door", "window", "entrance", "entrance"])
        window = root.find(".//*[@data-opening='window']")
        rails = [e for e in window.iter(NS + "line")
                 if e.get("y1") == e.get("y2") or e.get("x1") == e.get("x2")]
        lengths = [abs(float(e.get("x1")) - float(e.get("x2")))
                   + abs(float(e.get("y1")) - float(e.get("y2"))) for e in rails]
        self.assertGreaterEqual(lengths.count(8), 2)
        projected = root.findall(".//*[@id='walls']/" + NS + "line")
        lengths = sum(abs(float(e.get(k + "1")) - float(e.get(k + "2")))
                      for e in projected if e.get("stroke") == "#000" for k in "xy")
        first, second = [r["bounds"] for r in geometry["rooms"]]
        perimeter = sum(2 * (u - x + v - y) for x, y, u, v in (first, second))
        shared = max(min(first[k+2], second[k+2]) - max(first[k], second[k]) for k in (0, 1))
        cuts = sum(abs(u - v) for e in geometry["openings"] + geometry["entrances"]
                   for u, v in zip(*e["segment"]))
        self.assertAlmostEqual(lengths, (perimeter - shared - cuts) * 10, places=4)
        self.assertIn("开向待核", "".join(root.itertext()))

    def test_partial_plan_dense_grid_arrows_and_room_name(self):
        name = "无障碍卫生间"
        brief = dict(rooms=[dict(id="R09", name=name), dict(id="R10", name="未落实")])
        geometry = dict(rooms=[dict(id="R09", bounds=[0, 0, 1.5, 1.8])],
                        column_grid=dict(column_size=.3, columns=[[0, 0], [1.5, 1.8]],
                                         x=[0, .3, .6, 1.5], y=[0, .4, .8, 1.8]),
                        openings=[], entrances=[])
        for k, sign in ((0, 1), (0, -1), (1, 1), (1, -1)):
            edge = (1.5 if k == 0 else 0) if sign < 0 else (0 if k == 0 else 1.8)
            segment = [[edge, t] if k == 0 else [t, edge] for t in (.25, 1.25)]
            geometry["entrances"] = [dict(id="E", room="R09", segment=segment)]
            root = ET.fromstring(render_plan(brief, geometry, caption="诊断"))
            printed = "".join(e.text for e in root.iter(NS + "text"))
            self.assertIn(name, printed)
            self.assertIn("R09", printed)
            entrance = root.find(".//*[@data-entry='E']")
            self.assertEqual([t.text for t in entrance.iter(NS + "text")], ["E"])
            self.assertNotIn("未落实", printed)
            self.assertNotIn("R10", printed)
            self.assertFalse(root.findall(".//*[@data-opening='door']"))
            bubbles = [(float(e.get("cx")), float(e.get("cy")), float(e.get("r")))
                       for e in root.iter(NS + "circle")]
            for i, (x, y, r) in enumerate(bubbles):
                for u, v, s in bubbles[:i]:
                    self.assertGreater((x - u) ** 2 + (y - v) ** 2, (r + s) ** 2)
            arrow = root.find(".//*[@data-entry='E']/" + NS + "polygon")
            tip, a, b = [tuple(map(float, p.split(","))) for p in arrow.get("points").split()]
            self.assertGreater(sign * (tip[k] - a[k]), 0)
            self.assertEqual(a[k], b[k])
            self.assertAlmostEqual(tip[1-k], (a[1-k] + b[1-k]) / 2)

    def test_name_wrap_and_threshold_clearance(self):
        inputs, candidate = specimen()
        inputs["brief"]["rooms"][0]["name"] = "公共门厅及公共走道"
        geometry = candidate["geometry"]
        geometry["openings"][0]["kind"] = "controlled_door"
        root = ET.fromstring(render_plan(inputs["brief"], geometry, caption="图", scale=110))
        room = root.find(".//*[@data-room='a']")
        words = [e.text for e in room.iter(NS + "text") if e.text != "a"]
        self.assertEqual("".join(words), "公共门厅及公共走道")
        self.assertTrue(all(len(word) > 1 for word in words))
        door = root.find(".//*[@data-opening='controlled_door']")
        lines = list(door.iter(NS + "line"))
        dashed = next(e for e in lines if e.get("stroke-dasharray"))
        self.assertTrue(any(e.get("stroke") == "#fff" and
                            all(e.get(k) == dashed.get(k) for k in ("x1", "x2", "y1", "y2"))
                            for e in lines[:lines.index(dashed)]))
