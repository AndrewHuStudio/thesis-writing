"""The archived input is immutable. All geometry here is validation-only."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from app.commission import parse
from app.launch import assemble, launch
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import commissioning, policies, text
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages, task_context
from core.store import Snapshot

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/commission_five_specialties.json"
SOURCE = "8e64f734a3ffb81091c7004cf39e4aea46bcaf967cc10c68f4f9465f81855891"
PROJECT = "7383608556a509b7df244776f3322c7c57e263a7a175083bfcaabfbd396c7827"


class Original(unittest.TestCase):
    def setUp(self):
        raw = EXAMPLE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), SOURCE)
        self.payload = decode(raw)
        self.project = self.payload["project"]
        self.site = self.project["layout_site"]

    def test_exact_version_and_all_connections_survive_check(self):
        before = encode(self.payload)
        self.assertEqual(fingerprint(self.payload), PROJECT)
        project = parse(self.payload)
        self.assertIs(project, self.project)
        for ring in ("redline", "buildable"):
            points = self.site[ring]
            self.assertEqual(len(points), 7)
            self.assertEqual(points[0], points[-1])
            self.assertEqual(len(set(map(tuple, points))), 6)
        self.assertEqual([entry["id"] for entry in self.site["entrances"]],
                         ["main", "staff", "logistics", "waste"])
        report = launch("check", self.payload)
        self.assertEqual(report["project"], PROJECT)
        self.assertEqual(set(report["outbound"]), {"Lead", "Analyst", "Topology", "Layout"})
        self.assertEqual((report["attempts"], report["authorized"]), (0, False))
        self.assertEqual(encode(self.payload), before)
        self.assertEqual(sha256(EXAMPLE.read_bytes()).hexdigest(), SOURCE)

    def test_each_initial_request_preserves_exact_approved_data(self):
        roles, names, prompts = assemble()
        wires = policies(roles, prompts, Permissions(names, False), self.project)
        for role, wire in wires.items():
            with self.subTest(role=role):
                view = Snapshot("", self.payload, {"project": 1}, (), {}, {})
                context = task_context(self.project["commission"], view, role, "2" * 32)
                raw = body(MODEL, first_messages(prompts[role], context), wire.tools, policy=wire)
                actual = decode(decode(raw)["messages"][1]["content"])
                self.assertEqual(fingerprint(actual["data"]), PROJECT)
                self.assertEqual(encode(actual["data"]["project"]), encode(self.project))
                self.assertEqual(actual["versions"]["project"], 1)

    def test_generic_computation_does_not_mutate_either_ring(self):
        opened = deepcopy(self.payload)
        for points in ("redline", "buildable"):
            opened["project"]["layout_site"][points].pop()
        self.assertEqual(parse(opened), opened["project"])
        self.assertNotEqual(fingerprint(opened), PROJECT)
        with self.assertRaisesRegex(Denied, "seven_points_required"):
            commissioning(opened["project"])

    def test_single_closure_and_local_precision_are_not_errors(self):
        project = self.project | {"commission": "门诊"}
        self.assertEqual(commissioning(project), project)

    def test_privacy_filter_distinguishes_words(self):
        for value in ("非任务书限定位置", "尚未确定位置", "不固定位置", "指定位置", "接驳位置"):
            with self.subTest(value=value):
                text(value)
        for value in ("手机定位", "定位信息", "地理定位", "位置定位", "给定位置后共享定位",
                      "GPS 定位", "坐标系", "经纬度", "定位 116.3,39.9", "地理位置坐标", "定位链接"):
            with self.subTest(value=value), self.assertRaisesRegex(Denied, "disclosure_denied"):
                text(value)

    def test_intersections_repeats_and_outside_edges_are_rejected(self):
        for change in ("internal", "twice", "cross", "outside", "connection", "overflow"):
            site = deepcopy(self.site)
            ring = site["redline"]
            if change == "internal":
                ring[2] = ring[1]
            if change == "twice":
                ring.append(ring[0])
            if change == "cross":
                ring[1], ring[3] = ring[3], ring[1]
            if change == "outside":
                site["buildable"][2][0] = 111
            if change == "connection":
                site["entrances"][0]["point"][0] = -1
            if change == "overflow":
                ring[1][0] = 1e10
            with self.subTest(change=change), self.assertRaises(Denied):
                parse({"project": self.project | {"layout_site": site}})
            with self.subTest(projection=change), self.assertRaises(Denied):
                commissioning(self.project | {"commission": "门诊", "layout_site": site})

    def test_wrong_or_missing_closing_point_is_not_approved(self):
        for key in ("redline", "buildable"):
            site = deepcopy(self.site)
            ring = site[key]
            ring[-1] = [(ring[0][i] + ring[-2][i]) / 2 for i in (0, 1)]
            with self.subTest(key=key), self.assertRaisesRegex(Denied, "closure_required"):
                commissioning(self.project | {"commission": "门诊", "layout_site": site})
