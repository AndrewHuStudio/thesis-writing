"""No site, role answers or calls are supplied by intake."""
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from app.commission import check, commissioning, intake, parse, review_text
from services.documents.requirements import bind
from infrastructure.data import Denied


class Intake(unittest.TestCase):
    def test_external_markdown_and_separate_engineering_site(self):
        here = Path(__file__).resolve().parent
        with TemporaryDirectory(dir=here) as directory:
            file = Path(directory) / "clinical.md"
            text = "# 院区任务书\r\n护理、治疗。\r\n"
            file.write_bytes(text.encode())
            file = file.parent / ".." / file.parent.name / file.name
            site = here.parent / "examples/site_engineering_only.json"
            first = check(intake(file))
            second = check(intake(file, site))
            self.assertEqual(first["source_sha256"], second["source_sha256"])
            self.assertEqual(first["source_sha256"], sha256(text.encode()).hexdigest())
            self.assertNotEqual(first["project"], second["project"])
            self.assertEqual(second["site_status"], "supplied")
            self.assertEqual(set(second["roles"]), {"Lead", "Analyst", "Topology", "Layout"})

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
        report = check({"project": project})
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

    def test_local_grid_and_rectangular_rings(self):
        box = [[0, 0], [30, 0], [30, 20], [0, 20], [0, 0]]
        site = dict(units="m", redline=box, buildable=box, column_grid={"max_span": 8, "column_size": 0.4},
                    entrances=[dict(id="door", role="patient", point=[10, 0])])
        project = dict(commission="设置诊室1间。", layout_site=site)
        self.assertEqual(commissioning(project), project)
        self.assertEqual(check({"project": project})["requirements"]["hard"], 1)
        with self.assertRaisesRegex(Denied, "closure_required"):
            commissioning(project | {"layout_site": site | {"buildable": box[:-1]}})
        with self.assertRaisesRegex(Denied, "invalid_column_grid"):
            commissioning(project | {"layout_site": site | {"column_grid": {"max_span": False}}})
        with self.assertRaisesRegex(Denied, "invalid_project"):
            commissioning(project | {"private": "forged"})

    def test_block_sensitive_labels_nonlocal_coordinates_and_forged_input(self):
        box = [[0, 0], [30, 0], [30, 20], [0, 20], [0, 0]]
        site = dict(units="m", redline=box, buildable=box,
                    entrances=[dict(id="door", role="patient", point=[10, 0])])
        project = dict(commission="设置诊室1间。", layout_site=site)
        world = [[x + 340000, y + 2100000] for x, y in box]
        external = site | dict(redline=world, buildable=world,
                               entrances=[dict(id="door", role="patient", point=world[0])])
        for invalid in [project | {"commission": "ＡＰＩ＿ＫＥＹ 012345"},
                        project | {"commission": "https://example.org"},
                        project | {"commission": "定位\u200b"},
                        project | {"layout_site": external},
                        project | {"layout_site": site | {"entrances": [
                            dict(id="door", role="电话", point=[10, 0])]}}]:
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                commissioning(invalid)
            report = check({"project": invalid})
            self.assertEqual(report["roles"], [])
            self.assertEqual(report["reason"], "disclosure_denied")
            self.assertFalse(report["authorized"])
            self.assertEqual(report["attempts"], 0)
            self.assertNotIn(invalid["layout_site"]["entrances"][0]["role"], str(report))

    def test_supplement_has_the_same_text_gate(self):
        self.assertEqual(review_text("设置诊室。\r\n"), "设置诊室。\n")
        for text in ("", "  ", "电话", "地理位置", "patient@example.org"):
            with self.assertRaisesRegex(Denied, "disclosure_denied"):
                review_text(text)

    def test_redaction_preserves_road_class_and_does_not_hide_contacts(self):
        text = ("拟在东海省海山市新城区新建医院。海山是地级市。"
                "据海山市统计局，海山市新城区有居民 20 万人。参考建标 110-2021。\n北侧\t城市支路\t院区入口")
        project = dict(commission=text, source_sha256=sha256(text.encode()).hexdigest())
        visible = commissioning(project)
        self.assertEqual(visible["commission"], "拟在项目所在地新建医院。当地是地级市。"
                         "据当地统计局，项目所在地有居民 20 万人。参考建标〔编号留存本地〕。\n北侧\t支路\t院区入口")
        self.assertEqual(project["commission"], text)
        for secret in ("联系人省海山市新城区", "东海省联系人市新城区", "东海省海山市新城区青松街 １６ 号",
                       "青松大街66号", "青松路甲12号", "电话 13800000000", "http://private",
                       "12345678", "坐标系", "key@example.com", "位置定位", "定位 116.12345, 39.12345",
                       r"D:\private\file", "LangSmith trace", "病历号 a", "Traceback: failure"):
            with self.subTest(secret=secret), self.assertRaisesRegex(Denied, "disclosure_denied"):
                commissioning(dict(commission=secret, source_sha256=sha256(secret.encode()).hexdigest()))

    def test_source_view_rejects_crossing_repeated_and_outside_geometry(self):
        box = [[0, 0], [30, 0], [30, 20], [0, 20], [0, 0]]
        site = dict(units="m", redline=box, buildable=box,
                    entrances=[dict(id="door", role="patient", point=[10, 0])])
        for invalid in [
            {"redline": box + [box[0]]},
            {"redline": [box[i] for i in [0, 1, 3, 2, 0]]},
            {"buildable": [box[0], box[1], [32, 20], box[3], box[4]]},
            {"entrances": [dict(id="door", role="patient", point=[-1, 0])]},
        ]:
            with self.assertRaises(Denied):
                commissioning(dict(commission="指定位置", layout_site=site | invalid))
