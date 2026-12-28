"""Geometry-only print checks. No model, selection or production store."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from core.data import Denied
from test_layout_engine import data, witness
from test_layout_engine_constraints import chain

from tools.drawing.sheet import render
from tools.drawing.checks import verified

NS = "{http://www.w3.org/2000/svg}"


def specimen():
    problem = data()
    problem["brief"]["rooms"][0]["name"] = "甲区 & <测试>"
    problem["topology"]["links"].append(
        dict(a="a", b="b", kind="window", actors=[], reason="unit test"))
    return problem, witness(problem)


class Drawing(unittest.TestCase):
    def test_single_page_readback(self):
        problem, candidate = specimen()
        receipt = verified(problem, candidate, candidate["receipt"])
        svg = render(problem["brief"], candidate["geometry"], receipt, ["几何试验"])
        self.assertEqual(svg, render(problem["brief"], candidate["geometry"], receipt, ["几何试验"]))
        with TemporaryDirectory(dir=Path(__file__).parent, prefix="test_drawing_") as folder:
            path = Path(folder) / "geometry.svg"
            path.write_bytes(svg)
            root = ET.parse(path).getroot()
        self.assertEqual(root.tag, NS + "svg")
        self.assertFalse(root.findall(".//" + NS + "svg"))
        self.assertTrue(root.get("width").endswith("mm"))
        self.assertEqual(root.get("data-status"), "pending_review")
        self.assertEqual(root.get("data-completed"), "false")
        for key in ("candidate_id", "input_digest", "geometry_digest"):
            self.assertEqual(root.get("data-" + key.replace("_", "-")), receipt[key])
        self.assertEqual(root.find(NS + "desc").text, " / ".join(receipt["pending"]))
        caption = "".join(root.itertext())
        for item in ["甲区 & <测试>", "待专业复核", "未完成", "服务窗", "几何试验",
                     "结构", "净空", "设备", "专业审查", "1:", candidate["id"]]:
            self.assertIn(item, caption)
        self.assertEqual(len(root.findall(".//*[@data-room]")), 2)
        geometry = candidate["geometry"]
        posts = root.findall(".//*[@data-column]")
        self.assertEqual(len(posts), len(geometry["column_grid"]["columns"]))
        openings = root.findall(".//*[@data-opening]")
        self.assertCountEqual([e.get("data-opening") for e in openings],
                              ["door", "window", "entrance", "entrance"])
        self.assertFalse(root.findall(".//" + NS + "image"))
        self.assertFalse(root.findall(".//" + NS + "script"))

    def test_wall_length_excludes_every_opening_and_does_not_double_shared_wall(self):
        problem, _ = specimen()
        problem["topology"]["links"][0]["kind"] = "controlled_door"
        candidate = witness(problem)
        geometry = candidate["geometry"]
        receipt = verified(problem, candidate, candidate["receipt"])
        root = ET.fromstring(render(problem["brief"], geometry, receipt, ["试验"]))
        self.assertEqual(len(root.findall(".//*[@data-opening='controlled_door']")), 1)
        box = geometry["rooms"][0]["bounds"]
        room = root.find(".//*[@data-room]/" + NS + "rect")
        mm_per_m = float(room.get("width")) / (box[2] - box[0])
        projected = root.findall(".//*[@id='walls']/" + NS + "line")
        length = sum(abs(float(line.get(axis + "1")) - float(line.get(axis + "2")))
                     for line in projected for axis in ("x", "y"))
        perimeter = sum(2 * (r - x + t - y) for x, y, r, t in
                        (row["bounds"] for row in geometry["rooms"]))
        other = geometry["rooms"][1]["bounds"]
        shared = max(min(a, b) - max(c, d) for a, b, c, d in
                     zip(box[2:], other[2:], box[:2], other[:2]))
        cuts = sum(abs(a - b) for item in geometry["openings"] + geometry["entrances"]
                   for a, b in zip(*item["segment"]))
        self.assertAlmostEqual(length / mm_per_m, perimeter - shared - cuts, places=4)

    def test_dense_sheet_room_labels_fit_or_use_index(self):
        problem = chain(40)
        long_name = "较长的中文空间名称需要查阅右侧索引"
        problem["brief"]["rooms"][0]["name"] = long_name
        candidate = witness(problem)
        receipt = verified(problem, candidate, candidate["receipt"])
        svg = render(problem["brief"], candidate["geometry"], receipt, ["几何试验"])
        root = ET.fromstring(svg)
        self.assertIn(long_name, "".join(root.find(".//*[@id='index']").itertext()))
        groups = root.findall(".//*[@data-room]")
        self.assertEqual(len(groups), 40)
        numbers = set()
        for group in groups:
            rect = group.find(NS + "rect")
            x, y, w, h = (float(rect.get(k)) for k in ("x", "y", "width", "height"))
            labels = group.findall(NS + "text")
            numbers.add(labels[0].text)
            previous = y
            for label in labels:
                cx, cy = float(label.get("x")), float(label.get("y"))
                size = float(label.get("font-size"))
                self.assertGreater(cy - size, previous)
                self.assertLess(cy + .3 * size, y + h)
                self.assertGreater(min(cx - x, x + w - cx) * 2, len(label.text) * size)
                previous = cy
        self.assertEqual(len(numbers), 40)

    def test_replay_rejects_changed_inputs_checks_and_receipts(self):
        problem, candidate = specimen()
        for change in ("name", "opening", "post", "pending", "checks", "receipt", "identity"):
            with self.subTest(change=change), self.assertRaises(Denied):
                source, item, receipt = deepcopy((problem, candidate, dict(candidate["receipt"])))
                if change == "name":
                    source["brief"]["rooms"][0]["name"] = "改名"
                elif change == "opening":
                    item["geometry"]["openings"].pop()
                elif change == "post":
                    item["geometry"]["column_grid"]["columns"].pop()
                elif change == "pending":
                    receipt["pending"] = list(reversed(receipt["pending"]))
                elif change == "checks":
                    item["receipt"]["checks"]["interfaces"] = 1
                elif change == "receipt":
                    receipt["geometry_digest"] = "stale"
                else:
                    item["id"] = "different"
                verified(source, item, receipt)

