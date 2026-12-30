import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from core.store import Store
from core.tools import ToolError
from mediplan import graph_config
from test_runtime import ToolCheck, runtime_for
from tools.brief_areas import READ_BRIEF_AREAS
from tools.design_brief import BRIEF_KEY
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, PUBLISH_BRIEF, UPDATE_BRIEF_DRAFT
from tools.requirements_analysis import REPORT_ANALYSIS


def confirmed(value, basis):
    return {"value": value, "status": "user_confirmed", "basis": basis}


def example_brief():
    unknown = {"value": None, "status": "pending", "basis": "规划条件未提供"}
    return {
        "summary": "概念任务书",
        "site": {"site_m2": confirmed(3000, "用户提供用地面积"),
                 "buildable_footprint_m2": unknown, "target_gross_floor_m2": unknown},
        "groups": [{"id": "clinical", "name": "诊疗"}],
        "rooms": [
            {"id": "exam", "group_id": "clinical", "name": "普通诊室",
             "count": confirmed(20, "用户要求20间"), "unit_net_m2": confirmed(18, "用户要求单间18平方米")},
            {"id": "wait", "group_id": "clinical", "name": "候诊区", "count": unknown, "unit_net_m2": unknown},
        ],
        "requirements": [],
        "relationships": [{"from_id": "wait", "to_id": "exam", "relation": "near",
                           "status": "inferred", "basis": "减少到诊路径"}],
        "open_questions": ["核实退线与容积率"], "project_revision": None,
    }


class BriefCheck(ToolCheck):
    def __init__(self, store, operation="draft", **scope):
        super().__init__(runtime_for(store), "analyst", "requirements", operation=operation, **scope)

    def create(self, expected=0, base=0, patch=None, **options):
        if patch is not None:
            options["patch"] = patch
        return self.accepted(CREATE_BRIEF_DRAFT.name, expected_revision=expected, base_revision=base, **options)

    def update(self, revision, patch, **options):
        return self.accepted(UPDATE_BRIEF_DRAFT.name, expected_revision=revision, patch=patch, **options)

    def publish(self, expected, draft, **options):
        return self.accepted(PUBLISH_BRIEF.name, expected_revision=expected, draft_revision=draft, **options)

    def reject_publication(self, code, expected, draft, **options):
        return self.rejected(code, PUBLISH_BRIEF.name, expected_revision=expected, draft_revision=draft, **options)


class RequirementsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.sqlite3"
        self.store = Store(self.path)
        self.config = graph_config(str(uuid4()))

    def test_handoff_uses_exact_published_room_schedule_for_net_area(self):
        brief = example_brief() | {"summary": "Incorrect estimate of 460 m²"}
        draft = BriefCheck(self.store)
        draft.create(patch=brief)
        draft.publish(0, 1)
        result = draft.completion()
        official = result["area_statistics"]
        lead = ToolCheck(draft.runtime, "lead")
        area_read = lead.accepted(READ_BRIEF_AREAS, revision=1)
        self.assertEqual(area_read["artifact"], result["artifact"])
        self.assertEqual(official["known_net_m2"], 360)
        self.assertEqual(official["missing_room_types"], 1)
        self.assertIsNone(official["net_m2"])
        self.assertEqual(area_read["area_statistics"], official)
        self.assertEqual(area_read["items"][0]["value"]["known_net_m2"], 360)

    def test_draft_revise_and_read_current_version(self):
        brief = example_brief()
        draft = BriefCheck(self.store, confirmed_site_m2=3000,
                           confirmed_rooms=[dict(name=brief["rooms"][0]["name"], count=20, unit_net_m2=18)])
        with self.assertRaises(ToolError):
            draft.completion()
        draft.create(patch=brief)
        draft.publish(0, 1)
        self.assertEqual(draft.completion()["artifact"], {"key": BRIEF_KEY, "revision": 1})
        revised = BriefCheck(Store(self.path), "revise", confirmed_rooms=[dict(room_id="exam", unit_net_m2=20)])
        area = confirmed(20, "Updated area")
        revised.create(1, 1, {"rooms": [{"id": "exam", "unit_net_m2": area}]})
        revised.publish(1, 2)
        self.assertEqual(revised.completion()["artifact"]["revision"], 2)
        expected = example_brief()
        expected["rooms"][0]["unit_net_m2"] = area
        self.assertEqual(self.store.read_revision(BRIEF_KEY, 1)[0], brief)
        query = ToolCheck(draft.runtime, "lead", "read_state", keys=[BRIEF_KEY])
        query.rejected("permission_denied", "write_state", key="area_memo", expected_revision=0, value={})
        query.accepted("read_artifact", key=BRIEF_KEY, revision=2, path=["rooms", 0])
        query.completion()
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))

    def test_invalid_references_and_stale_revision_do_not_create_versions(self):
        brief = example_brief()
        draft = BriefCheck(self.store)
        draft.create(patch=brief | {"rooms": [brief["rooms"][0] | {"group_id": "missing"}]})
        draft.reject_publication("invalid_artifact", 0, 1)
        draft.update(1, {"rooms": brief["rooms"]})
        draft.publish(0, 2)
        draft.reject_publication("stale_revision", 2, 2)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))

    def test_initial_task_can_correct_its_draft_before_completion(self):
        rooms = [dict(room_id="exam", unit_net_m2=20)]
        draft = BriefCheck(self.store, confirmed_rooms=rooms)
        draft.create(patch=example_brief(), coverage={"confirmed_rooms": rooms})
        draft.reject_publication("draft_incomplete", 0, 1)
        draft.update(1, {"rooms": [{"id": "exam", "unit_net_m2": confirmed(20, "Updated area")}]})
        draft.publish(0, 2)
        self.assertEqual(draft.completion()["artifact"]["revision"], 1)

    def test_read_only_analysis_can_report_but_cannot_publish(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        analysis = BriefCheck(self.store, "analyze")
        analysis.reject_publication("permission_denied", 1, 1)
        with self.assertRaises(ToolError):
            analysis.completion()
        analysis.accepted(REPORT_ANALYSIS.name, **{
        "summary": "普通诊室面积有两个相互冲突的目标",
        "findings": [{"conclusion": "保留每间20平方米或改为22平方米",
                      "basis": "用户同时给出两个目标", "status": "conflict",
                      "measurements": [{"label": "方案差额", "value": 40, "unit": "m2"}]}],
        "open_questions": ["确认单间净面积"],
        })
        finding, = analysis.completion()["analysis"]["findings"]
        self.assertEqual(finding["status"], "conflict")
        self.assertEqual(finding["measurements"][0]["value"], 40)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        revision = BriefCheck(Store(self.path), "revise", confirmed_rooms=[dict(room_id="exam", unit_net_m2=22)])
        revision.state["evidence"].extend(analysis.state["evidence"])
        with self.assertRaises(ToolError):
            revision.completion()
        revision.create(0, 1, {"rooms": [dict(id="exam", unit_net_m2=confirmed(22, "Confirmed"))]})
        revision.publish(1, 1)
        self.assertEqual(revision.completion()["artifact"]["revision"], 2)

    def test_history_query_does_not_accept_a_stale_brief(self):
        self.store.seed({"project": {"site_m2": 3000}})
        draft = BriefCheck(self.store)
        draft.create(patch=example_brief() | {"project_revision": 1})
        draft.publish(0, 1)
        self.store.commit("site-updated", key="project", expected_revision=1, value={"site_m2": 2600})
        reader = ToolCheck(draft.runtime, "lead", "read_state", keys=[BRIEF_KEY])
        reader.accepted("read_state", keys=[BRIEF_KEY])
        with self.assertRaises(ToolError):
            reader.completion()
