"""No site, role answers or calls are supplied by intake."""
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from app.commission import intake, parse
from app.launch import launch
from shared.requirements import bind
from core.data import Denied
from core.disclosure import commissioning


class Intake(unittest.TestCase):
    def test_external_markdown_and_separate_engineering_site(self):
        here = Path(__file__).resolve().parent
        with TemporaryDirectory(dir=here) as directory:
            file = Path(directory) / "clinical.md"
            text = "# 院区任务书\r\n护理、治疗。\r\n"
            file.write_bytes(text.encode())
            file = file.parent / ".." / file.parent.name / file.name
            site = here.parent / "examples/site_engineering_only.json"
            first = launch("check", intake(file))
            second = launch("check", intake(file, site))
            self.assertEqual(first["source_sha256"], second["source_sha256"])
            self.assertEqual(first["source_sha256"], sha256(text.encode()).hexdigest())
            self.assertNotEqual(first["project"], second["project"])
            self.assertEqual(second["site_status"], "supplied")
            self.assertEqual(set(second["outbound"]), {"Lead", "Analyst", "Topology", "Layout"})

    def test_scope_and_scale_are_separate(self):
        raw = "所属医院约 420 张住院床位。医院总建筑面积暂按约 56,000 m²；本次拟设计的单层门诊面积约 900–1,200 m²。"
        contract = bind(dict(commission=raw, source_sha256=sha256(raw.encode()).hexdigest()), 1)
        beds, hospital, floor = contract["measures"]
        self.assertEqual(beds["value"], 420)
        self.assertIsNone(beds["approved_capacity"])
        self.assertEqual((hospital["lower"], hospital["scope"]), (56000, "hospital"))
        self.assertEqual((floor["lower"], floor["upper"], floor["floor"]), (900, 1200, None))
        self.assertEqual(contract["source_lines"], [1, 1, 1])

    def test_markdown_clause_preserves_shared_and_separate_uses(self):
        text = "# 诊疗任务\n## 功能空间\n皮肤科、内科门诊；共享超声、药房，以及医护工作、清洁与污物处理空间。"
        contract = bind({"commission": text}, 1)
        self.assertEqual(contract["unresolved"], [])
        self.assertEqual([x["name"] for x in contract["hard"]],
                         ["皮肤科", "内科", "超声", "药房", "医护工作", "清洁", "污物处理"])

    def test_source_without_site_is_planning_only(self):
        text = "# 任务书\n## 功能空间\n全科、内科门诊。"
        project = dict(commission=text, source_sha256=sha256(text.encode()).hexdigest())
        parsed = parse({"project": project})
        self.assertEqual(commissioning(parsed), project)
        report = launch("check", {"project": project})
        self.assertEqual(report["site_status"], "required_for_geometry")
        self.assertFalse(report["authorized"])
        self.assertEqual(report["attempts"], 0)
        with self.assertRaisesRegex(Denied, "source_changed"):
            parse({"project": project | {"commission": text + "修改"}})
        with self.assertRaises(Denied):
            parse({"project": {"commission": text}})

    def test_exclusion_and_contradiction(self):
        contract = bind({"commission": "不设住院病区。全科、治疗。"}, 1)
        self.assertEqual(contract["exclusions"], ["住院病区"])
        self.assertTrue(bind({"commission": "不设换药室。应设换药室。"}, 1)["conflicts"])
        self.assertTrue(bind({"commission": "## 应设化验室"}, 1)["unresolved"])

    def test_windows_line_ending_is_only_canonicalized_on_the_wire(self):
        raw = "# 任务书\r\n## 功能空间\r\n登记、候诊。\r\n"
        project = dict(commission=raw, source_sha256=sha256(raw.encode()).hexdigest())
        self.assertEqual(commissioning(project)["commission"], raw.replace("\r\n", "\n"))
        self.assertEqual(project["commission"], raw)
        for bad in (raw + "\r", raw + "电话", raw + "file:///work"):
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                commissioning(dict(commission=bad, source_sha256=sha256(bad.encode()).hexdigest()))
