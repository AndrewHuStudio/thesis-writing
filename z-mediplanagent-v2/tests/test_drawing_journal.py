"""Native terminal seals in temporary geometry-only journals. No host overrides."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

from core.data import Denied, decode, encode, fingerprint
from core.store import Journal
from test_drawing import specimen
from test_layout_engine import witness
from tools.drawing.__main__ import _sheet, _save, draw


class JournalDrawing(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path(__file__).parent, prefix="test_drawing_")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.journal = Journal(self.root / "geometry.sqlite")
        self.build = "geometry-test"
        problem, _ = specimen()
        brief = problem["brief"]
        brief["project_version"] = 1
        problem["topology"].update(project_version=1, brief_version=1, brief_digest=fingerprint(brief))
        self.candidate = witness(problem)
        self.project = {"layout_site": problem["site"], "commission": "仅验证几何投影"}
        self.session = self.journal.begin("unit", "test", "run", 0, {"project": self.project},
                                          1, build=self.build)
        self.addCleanup(self.session.close)
        self.publish(("project",), "brief", brief)
        self.publish(("project", "brief"), "topology", problem["topology"])
        receipt = self.candidate["receipt"]
        self.choice = dict(layout_task="geometry", task_id="test", layout_version=1,
                           pending=receipt["pending"], completed=False, status="pending_review",
                           candidate_id=self.candidate["id"], receipt=receipt, reason="几何测试")
        self.layout = dict(task_id="geometry", project_version=1, brief_version=1, topology_version=1,
                           status="feasible", blocked=False, conflicts=[], candidates=[self.candidate])

    def publish(self, reads, key, data, terminal=None):
        view = self.session.snapshot(reads, (key,))
        self.session.publish(view, {key: data}, terminal=terminal)

    def seal(self):
        self.publish(("project", "brief", "topology"), "layout", self.layout)
        self.publish(("project", "brief", "topology", "layout"), "selection", self.choice, "selected")
        self.session.close()
        return self.journal.read_terminal("unit")["receipt_id"]

    def export(self, token, *, journal=None, build=None):
        record = (journal or self.journal).read_selection(token, build or self.build)
        content = _sheet(token, record)
        return _save(self.root, token, content)

    def assert_refused(self, token, **params):
        with self.assertRaises(Denied):
            self.export(token, **params)
        self.assertFalse(list(self.root.rglob("*.svg")))
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_second_slot_pending_no_writeback_or_overwrite(self):
        # A second independently solved geometry in another input revision cannot be drawn by default.
        _, other = specimen()
        self.assertNotEqual(other["id"], self.candidate["id"])
        self.layout["candidates"].insert(0, other)
        token = self.seal()
        before = self.journal.path.read_bytes()
        path = self.export(token)
        self.assertEqual(path, self.root / "drawings" / (token + ".svg"))
        root = ET.parse(path).getroot()
        text = "".join(root.itertext())
        for value in ("待专业复核", "未完成", "槽位 1", self.candidate["id"], token, "unit"):
            self.assertIn(value, text)
        self.assertNotIn(other["id"], text)
        self.assertEqual(self.export(token).read_bytes(), path.read_bytes())
        self.assertEqual(before, self.journal.path.read_bytes())
        self.assertEqual(self.journal.read_terminal("unit")["terminal"], "selected")
        result = self.journal.read_selection(token, self.build)
        self.assertIs(result["selection"]["completed"], False)
        path.write_bytes(b"preexisting")
        with self.assertRaises(Denied):
            self.export(token)
        self.assertEqual(path.read_bytes(), b"preexisting")

    def test_no_selection_or_wrong_journal_build_slot(self):
        self.assert_refused("0" * 64)
        token = self.seal()
        self.assert_refused(token, build="stale")
        copied = self.root / "copy.sqlite"
        copied.write_bytes(self.journal.path.read_bytes())
        self.assert_refused(token, journal=Journal(copied))
        with self.journal.transaction() as db:
            db.execute("UPDATE terminal_receipts SET slot=1")
        self.assert_refused(token)

    def test_tamper_after_seal(self):
        token = self.seal()
        with self.journal.transaction() as db:
            docs = decode(db.execute("SELECT documents FROM jobs").fetchone()[0])
            docs["selection"][1]["status"] = "withdrawn"
            db.execute("UPDATE jobs SET documents=?", (encode(docs),))
        self.assert_refused(token)

    def test_blocked_terminal(self):
        self.publish(("project",), "selection", {"status": "blocked", "completed": False}, "blocked")
        self.session.close()
        self.assert_refused(self.journal.read_terminal("unit")["receipt_id"])

    def test_returned_terminal(self):
        self.publish(("project",), "selection", {"status": "returned", "completed": False}, "returned")
        self.session.close()
        self.assert_refused(self.journal.read_terminal("unit")["receipt_id"])

    def test_seal_alone_cannot_replace_verify(self):
        self.candidate["geometry"]["openings"].pop()
        self.assert_refused(self.seal())

    def test_selection_cannot_rewrite_pending_or_status(self):
        token = self.seal()
        record = self.journal.read_selection(token, self.build)
        for change in (dict(completed=True), dict(blocked=True), dict(pending=[]), dict(status="selected"),
                       dict(status="withdrawn"), dict(candidate_id="wrong"), dict(layout_version=True)):
            damaged = deepcopy(record)
            damaged["selection"].update(change)
            with self.subTest(change=change), self.assertRaises(Denied):
                _sheet(token, damaged)

    def test_stop_leaves_no_product(self):
        token = self.seal()
        (self.root / "STOP").touch()
        self.assert_refused(token)

    def test_selected_task_with_failed_check(self):
        self.choice["receipt"]["checks"]["room_set"] = False
        self.assert_refused(self.seal())

    def test_wrong_versions_and_layout_task(self):
        token = self.seal()
        record = self.journal.read_selection(token, self.build)
        for key in ("project", "brief", "topology", "layout", "selection"):
            with self.subTest(key=key), self.assertRaises(Denied):
                changed = deepcopy(record)
                del changed["versions"][key]
                _sheet(token, changed)
        record["selection"]["layout_task"] = ""
        with self.assertRaises(Denied):
            _sheet(token, record)

    def test_cli_never_takes_a_file_as_selection(self):
        for value in ("", "auto", str(self.journal.path), "../input.json", "1" * 63):
            with self.assertRaisesRegex(Denied, "invalid_receipt"):
                draw(value)

