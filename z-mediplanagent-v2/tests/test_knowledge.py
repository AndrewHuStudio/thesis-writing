"""Evidence binding and consumption through native tools. No network or model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.data import Denied, encode
from shared.knowledge import ROOT, catalog, read_many, search
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class Library(unittest.TestCase):
    def test_no_catalog(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as folder:
            with self.assertRaisesRegex(Denied, "knowledge_unavailable"):
                search("门诊", root=Path(folder))


@unittest.skipUnless((ROOT / "active.json").is_file(), "private local literature not imported")
class ProfessionalEvidence(NativeTurns):
    def setUp(self):
        hits = search("综合医院 5.2.4 单人诊室")
        if not hits:
            self.skipTest("no general hospital standard in this private library")
        self.key = hits[0]["id"]
        self.start(specimen(), evidence=(self.key,))
        self.frame = self.child("Analyst")
        self.args = capacity(2)
        self.args["rooms"][0].update(min_side=3)
        self.args["basis"]["decisions"] = [dict(
            evidence_id=self.key, decision="apply", condition="离线双人诊室边界检查",
            field="min_side", room_ids=["r"], value=3, unit="m", calculation="双人诊室净开间下限",
            reason="原型用短边检查，实际净宽另核")]

    def advance(self, frame, name, args):
        result = self.call(frame, name, args)
        self.assertIsNone(result["result"]["error"], result)
        return self.current(frame, result)

    def test_local_read_to_geometry_and_disclosure(self):
        query = self.advance(self.frame, "search_knowledge", {"query": "单人诊室"})
        hit, = self.visible(query)[0]["receipts"][0]["hits"]
        self.assertEqual(hit["id"], self.key)
        read = self.advance(query, "read_evidence", {"id": self.key})
        proof = self.visible(read)[0]["receipts"][0]["evidence"]
        self.assertIn("3.00", proof["text"])
        self.assertEqual((proof["title"], proof["scope"]), ("5.2.4", "body"))
        self.assertNotIn("version", proof)
        draft = self.advance(read, "audit_program", self.args)
        self.advance(draft, "publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        topo = self.child("Topology")
        brief = self.visible(topo)[0]["data"]["brief"]
        self.assertEqual(brief, self.visible(self.parent)[0]["data"]["brief"])
        self.assertEqual(brief["basis"]["decisions"], self.args["basis"]["decisions"])
        self.assertNotIn("audit", brief)
        self.assertNotIn(proof["text"], str(brief))
        topo = self.advance(topo, "predict_access", dict(brief_version=1, method="Frequency", spaces=semantics()))
        self.assertEqual(len(self.visible(topo)[0]["data"]["predictions"]["candidates"]), 1)
        self.advance(topo, "publish_topology", organization())
        self.parent = self.current(self.parent)
        layout = self.child("Layout")
        self.assertEqual(self.visible(layout)[0]["data"]["brief"], brief)
        self.advance(layout, "solve_layout", dict(brief_version=1, topology_version=1, rationale="离线验证"))
        data = self.session.snapshot(("layout",), ()).data["layout"]
        self.assertEqual(data["status"], "feasible")
        rooms = data["candidates"][0]["geometry"]["rooms"]
        x, y, r, t = next(room["bounds"] for room in rooms if room["id"] == "r")
        self.assertGreaterEqual(min(r-x, t-y), 3 - 1e-9)
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_unread_unauthorized_and_mismatched(self):
        bad = self.call(self.frame, "audit_program", self.args)["result"]
        self.assertEqual(bad["error"], "unbalanced_program")
        self.assertFalse(bad["published"])
        with self.assertRaisesRegex(Denied, "evidence_denied"):
            self.call(self.frame, "read_evidence", {"id": "b"*64})
        frame = self.advance(self.frame, "read_evidence", {"id": self.key})
        self.args["rooms"][0]["min_side"] = 2
        bad = self.call(frame, "audit_program", self.args)["result"]
        self.assertEqual(bad["error"], "unbalanced_program")
        self.assertFalse(bad["published"])

    def test_wrong_record_and_unavailable_keyword_return_no_excerpt(self):
        frame = self.advance(self.frame, "search_knowledge", {"query": "无此记录的跨页表"})
        view = self.visible(frame)[0]["receipts"][0]
        self.assertEqual((view["status"], view["hits"]), ("no_match", []))
        self.assertNotIn("evidence", view)
        with self.assertRaisesRegex(Denied, "evidence_withdrawn"):
            read_many(["a" * 64])

    def test_ungranted_or_forged_evidence_cannot_leave_the_role(self):
        result = self.call(self.frame, "read_evidence", {"id": self.key})
        result["result"]["output"]["evidence"]["page"] += 1
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.raw(self.current(self.frame, result))

    def test_revocation_and_wrong_index(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder)
            item = catalog()[0]
            active = path / "active.json"
            active.write_bytes(encode([item]))
            (path / (item["index"] + ".json")).write_bytes(encode({}))
            with self.assertRaisesRegex(Denied, "index_changed"):
                read_many([self.key], path)
            active.unlink()
            with self.assertRaisesRegex(Denied, "knowledge_unavailable"):
                read_many([self.key], path)

    def test_conflict_and_reversed_evidence_do_not_publish(self):
        frame = self.advance(self.frame, "read_evidence", {"id": self.key})
        ref = self.args["basis"]["decisions"][0]
        ref.update(decision="conflict", reason="未核适用条件")
        frame = self.advance(frame, "audit_program", self.args)
        refusal = self.call(frame, "publish_brief", trip("l", "r"))["result"]
        self.assertEqual(refusal["error"], "unbalanced_program")
        self.assertFalse(refusal["published"])
        ref.update(decision="apply", field="journey", room_ids=["r", "l"], journey_id="visit")
        frame = self.advance(frame, "audit_program", self.args | {"draft_version": 1, "replace_ids": ["r", "l"]})
        refusal = self.call(frame, "publish_brief", trip("l", "r") | {"draft_version": 2})["result"]
        self.assertFalse(refusal["published"])
        self.assertNotIn("brief", self.session.status()["versions"])
