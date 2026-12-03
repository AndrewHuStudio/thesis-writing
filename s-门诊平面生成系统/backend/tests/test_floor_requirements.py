"""First-floor acceptance and the intake boundary. All approvals here are test inputs."""

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from docx import Document

from tools.floor_brief import is_floor_schedule
from tools.floor_cases import recommend_cases
from domain.floor_draft import accept_topology_input, refresh
from agents.requirements.floor_composition import compose_floor
from agents.requirements.floor_requirements import new_draft, process
from domain.standard_evidence import CLAUSES, clause_record
from tools.floor_standards import locate_standard, retrieve_standards
from domain.inputs import DesignError


BRIEF = Path(__file__).resolve().parents[3] / "b-任务书/片区综合医院建筑设计任务书.docx"


class FloorRequirementsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = new_draft(BRIEF)

    def setUp(self):
        self.draft = copy.deepcopy(self.original)

    def act(self, action, **changes):
        result = process(dict(draft=self.draft, action=action, **changes))
        if "draft" in result:
            self.draft = result["draft"]
        return result

    def approved_fixture(self):
        self.act("confirm_site")
        self.act("select_cases")
        self.draft["standards"] = dict(clauses=[clause_record(row, "test_fixture.pdf") for row in CLAUSES],
                                       gaps=[], source="test_fixture")
        self.act("confirm_standards")

    def test_word_inventory_and_area_ledger(self):
        d = self.draft
        self.assertTrue(is_floor_schedule(BRIEF))
        self.assertEqual((d["project"]["location"], d["project"]["beds"]), ("深圳", 150))
        self.assertEqual([x["id"] for x in d["departments"]], list("PMCEILDS"))
        self.assertEqual((len(d["spaces"]), sum(r["count"] for r in d["spaces"])), (85, 116))
        a = d["area_account"]
        self.assertEqual([a[k] for k in ("scheduled_net_m2","internal_m2","shared_m2","total_m2")],
                         [2758,1422,1220,5400])
        self.assertTrue(all(row["difference_m2"] == 0 for row in a["departments"]))
        self.assertEqual(len(d["route_tasks"]), 4)
        self.assertIn("复诊", d["route_tasks"][0]["instructions"])
        ordinary = d["route_tasks"][0]["paths"][0]["steps"]
        self.assertEqual(ordinary[5]["same_instance_as"], ordinary[3]["stage_id"])
        self.assertEqual(len(d["route_tasks"][1]["paths"]), 2)
        self.assertEqual(len(d["pending"]), 3)

    def test_changed_word_content_and_upper_floor(self):
        with tempfile.TemporaryDirectory() as temp:
            doc = Document(BRIEF)
            table = next(t for t in doc.tables if t.rows[1].cells[0].text.startswith("M01"))
            table.cell(1,1).text = "5"
            doc.add_paragraph("二层空间清单")
            rows = doc.add_table(rows=2, cols=3)
            for row, values in zip(rows.rows, (["空间","数量","㎡/处"],["X99　二层检查室","1","10"])):
                for cell, value in zip(row.cells, values):
                    cell.text = value
            p = Path(temp)/"另一所医院.docx"
            doc.save(p)
            d = new_draft(p)
        self.assertEqual(len(d["spaces"]), 85)
        self.assertEqual(d["area_account"]["departments"][1]["difference_m2"], -16)
        self.assertEqual(d["status"], "draft")

    def test_upload_stream_reports_actual_read_and_finishes_before_result(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from run import main

        def upload(path, show):
            output = StringIO()
            with patch("sys.stdin", StringIO(json.dumps(dict(path=str(path), report_progress=show)))), redirect_stdout(output):
                main(["extract", "--pipe"])
            return [json.loads(line) for line in output.getvalue().splitlines()]

        events = upload(BRIEF, True)
        self.assertEqual([e["status"] for e in events[:-1]], ["running"] * 4 + ["completed"])
        self.assertEqual(events[-1]["status"], "floor_draft")
        self.assertIn("85 项空间", events[1]["activity"])
        self.assertIn("任务书坐标定位全部 3 个进场点", events[2]["activity"])
        self.assertIn("2,758 m²", events[3]["activity"])
        self.assertEqual(events[-1]["draft"]["review_issues"], [])
        self.assertEqual([e["kind"] for e in upload(BRIEF, False)], ["result"])
        bad = upload(BRIEF.with_name("missing-floor-brief.docx"), True)
        self.assertEqual(bad[-1]["kind"], "error")
        self.assertFalse(any(e.get("status") == "completed" for e in bad))

    def test_window_is_not_a_door_and_transport_is_not_adjacency(self):
        groups = self.draft["relations"]
        door = groups[0]["items"][0]
        self.assertEqual((door["targets"], door["scope"]), (["M08","M06"], "at_least_one_pair"))
        self.assertEqual(groups[1]["items"][0]["strength"], "preference")
        self.assertEqual(groups[2]["items"][0]["scope"], "non_walkable")
        self.assertEqual({x["kind"] for x in groups[2]["items"]}, {"transfer_window","staff_route"})
        self.assertEqual(groups[3]["items"][1]["targets"], ["E04","I02","I06"])

    def test_site_confirmation_and_replacement(self):
        site = self.draft["site"]
        self.assertEqual(site["redline"]["ring_m"][2], [200,120])
        self.assertEqual(site["footprint"]["ring_m"][0], [50,35])
        self.assertEqual([x["point_m"] for x in site["entries"]], [[100,0],[200,60],[45,120]])
        with self.assertRaises(DesignError):
            self.act("confirm_site", entry_points={"entry-1":[100,35]})
        self.act("confirm_site")
        self.act("edit_site", entry_points={"entry-1":[110,0]})
        self.assertNotIn("site", self.draft["approvals"])
        self.assertEqual(self.draft["site"]["entries"][0]["brief_point_m"], [100,0])
        self.act("edit_site", redline_m=[[0,0],[90,0],[90,80],[0,80],[0,0]])
        self.assertTrue(any("超出" in b for b in self.draft["blockers"]))

    def test_no_footprint_is_required_when_only_land_is_given(self):
        self.draft["site"].update(redline=None, footprint=None, entries=[])
        self.act("suggest_redline")
        self.assertEqual(len(self.draft["site"]["entries"]), 3)
        self.assertNotIn("site", self.draft["approvals"])
        self.act("confirm_site")
        self.assertIsNone(self.draft["site"]["footprint"])

    def test_unconfirmed_draft_and_modified_packet_are_rejected(self):
        with self.assertRaises(DesignError):
            self.act("release")
        self.approved_fixture()
        packet = self.act("release")["handoff"]
        instances = packet["space_instances"]
        self.assertEqual(len({row["id"] for row in instances}), 116)
        self.assertEqual(sum(row["space_id"] == "M08" for row in instances), 2)
        saved = json.loads(json.dumps(packet))
        self.assertEqual(accept_topology_input(saved), packet)
        self.assertEqual(process(dict(action="receive", packet=saved))["status"], "received")
        self.assertEqual(packet["case_references"], [])
        packet["spaces"][0]["count"] += 1
        with self.assertRaises(DesignError):
            accept_topology_input(packet)
        self.draft["site"]["entries"][0]["point_m"] = [30,0]
        self.assertEqual(refresh(self.draft)["status"], "draft")

    def test_area_revision_preserves_brief_and_blocks_stale_release(self):
        self.approved_fixture()
        self.act("release")
        self.act("revise_space", space_id="E04", count=1, target_net_m2=55, reason="测试院方修改")
        room = next(s for s in self.draft["spaces"] if s["id"]=="E04")
        self.assertEqual(room["brief_values"]["target_net_m2"], 60)
        self.assertEqual(self.draft["area_account"]["departments"][3]["difference_m2"], -5)
        with self.assertRaises(DesignError):
            self.act("release")

    def test_conversation_revision_preserves_imported_schedule_targets(self):
        original = copy.deepcopy(self.draft)
        basis = {"kind": "user", "ref": "message", "reason": "按本轮要求调整抢救室净面积。"}
        edits = {"spaces": [{"id": "E04", "target_net_m2": 55, "basis": basis, "area_basis": basis}]}
        with patch("agents.requirements.floor_composition.ask_json", return_value=edits):
            revised, changes = compose_floor(None, {"action": "revise_floor", "current_draft": self.draft,
                                                    "message": "把 E04 抢救室改为单处 55 平方米"})
        self.assertEqual(self.draft, original)
        self.assertEqual(revised["budget"], original["budget"])
        self.assertEqual(revised["project"], original["project"])
        self.assertEqual(revised["relations"], original["relations"])
        room = next(row for row in revised["spaces"] if row["id"] == "E04")
        self.assertEqual(room["brief_values"]["target_net_m2"], 60)
        self.assertEqual(revised["area_account"]["departments"][3]["difference_m2"], -5)
        self.assertEqual(changes[0]["after"], {"target_net_m2": 55})

    def test_area_can_balance_while_a_per_bed_constraint_fails(self):
        self.approved_fixture()
        self.act("revise_space", space_id="E04", count=1, target_net_m2=55, reason="面积调配测试")
        self.act("revise_space", space_id="E07", count=1, target_net_m2=29, reason="面积调配测试")
        self.assertEqual(self.draft["area_account"]["status"], "balanced")
        self.assertTrue(any("每床下限" in b for b in self.draft["blockers"]))
        with self.assertRaises(DesignError):
            self.act("release")

    def test_standard_cannot_gain_a_stronger_rule_on_resume(self):
        self.approved_fixture()
        self.draft["standards"]["clauses"][0]["constraint"] = "儿科必须另设场地入口。"
        with self.assertRaises(DesignError):
            self.act("confirm_standards")

    def test_removing_redline_preserves_schedule_and_source(self):
        self.act("confirm_site")
        self.act("clear_redline")
        self.assertIsNone(self.draft["site"]["redline"]["ring_m"])
        self.assertEqual(self.draft["site"]["redline"]["brief_ring_m"][2], [200,120])
        self.assertEqual(len(self.draft["spaces"]), 85)
        with self.assertRaises(DesignError):
            self.act("confirm_site")

    def test_selected_case_only(self):
        urls = [f"https://www.archdaily.com/zh/{number}/sample" for number in range(123451, 123454)]
        def case_page(url):
            return dict(name=url.rsplit("/", 2)[-2], url=url, highlight="沿门诊主廊安排候诊。", source="project_page")
        with patch("tools.floor_cases.read_case", side_effect=case_page):
            self.draft["cases"] = recommend_cases(self.draft["project"], urls)
        options = self.draft["cases"]["options"]
        self.assertEqual(len(options), 3)
        self.approved_fixture()
        self.act("select_cases", selected=[options[2]["id"]])
        packet = self.act("release")["handoff"]
        self.assertEqual(packet["case_references"], [options[2]])

    def test_folder_filter_pagination_and_version_conflict(self):
        def fake(operation, body):
            if operation == "search_knowledge_base":
                return dict(info_list=[dict(kb_id="kb",kb_name="医院建筑设计",base_type="个人知识库")])
            if operation == "get_knowledge_list" and "folder_id" not in body:
                return dict(knowledge_list=[dict(title="医院设计规范",media_type=99,media_id="folder")])
            if operation == "get_knowledge_list":
                if not body["cursor"]:
                    return dict(knowledge_list=[],next_cursor="next",is_end=False)
                return dict(knowledge_list=[dict(title="GB 51039 旧版.pdf",media_id="old"),
                                            dict(title="GB 51039 修订.pdf",media_id="new")])
            return dict(info_list=[dict(media_id=s) for s in hits])
        hits = ["outside"]
        with patch("tools.floor_standards.ima_api", side_effect=fake):
            with self.assertRaisesRegex(DesignError,"缺少"):
                locate_standard(["急诊"])
            hits.append("new")
            self.assertEqual(locate_standard([])["media_id"],"new")
            hits.append("old")
            result = retrieve_standards(self.draft["project"],["急诊"])
        self.assertEqual(result["clauses"], [])
        self.assertIn("多个版本", result["gaps"][0])

    def test_unreadable_or_changed_standard_stays_pending(self):
        with patch("tools.floor_standards.locate_standard", return_value={"title":"sample.pdf"}):
            with patch("tools.floor_standards.original_pdf", side_effect=OSError):
                self.draft["standards"] = retrieve_standards(self.draft["project"],["急诊"])
            with self.assertRaises(DesignError):
                self.act("confirm_standards")
            with patch("tools.floor_standards.original_pdf", return_value=BRIEF):
                result = retrieve_standards(self.draft["project"],["急诊"])
            self.assertFalse(result["clauses"])
            self.assertTrue(any("版本" in s for s in result["gaps"]))

    def test_knowledge_library_name_and_saved_gap(self):
        with patch("tools.floor_standards.locate_standard", side_effect=OSError):
            report = retrieve_standards(self.draft["project"], ["急诊"])
        self.assertEqual(report["source"], "项目自建知识库 / 医院建筑设计 / 医院设计规范")
        self.assertIn("项目自建知识库", report["gaps"][0])
        old_gap = "读取 ima 原件或识别原页失败，请重试。"
        self.draft["standards"]["gaps"] = [old_gap]
        self.act("resume")
        self.assertIn("读取项目自建知识库原件或识别原页失败，请重试。", self.draft["review_issues"])
        self.assertEqual(self.draft["standards"]["gaps"], [old_gap])


if __name__ == "__main__":
    unittest.main()
