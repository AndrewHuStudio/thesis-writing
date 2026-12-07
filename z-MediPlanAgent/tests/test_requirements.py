import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context

from core.store import Store
from mediplan import continue_graph, graph_config, mediplan
from test_runtime import ScriptedModel, call, finish, reply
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


def delegate(operation, **confirmed_inputs):
    return reply(call("delegate", {"agent": "analyst", "assignment": "按用户要求编制或修订任务书",
                                   "task_scope": {"operation": operation, **confirmed_inputs}}))


def create(expected_revision, base_revision, patch=None, **options):
    if patch is not None:
        options["patch"] = patch
    return reply(call(CREATE_BRIEF_DRAFT.name, {
        "expected_revision": expected_revision, "base_revision": base_revision, **options,
    }))


def update(expected_revision, patch, **options):
    return reply(call(UPDATE_BRIEF_DRAFT.name, {"expected_revision": expected_revision, "patch": patch, **options}))


def publish(expected_revision, draft_revision):
    return reply(call(PUBLISH_BRIEF.name, {"expected_revision": expected_revision, "draft_revision": draft_revision}))


def report():
    return reply(call(REPORT_ANALYSIS.name, {
        "summary": "普通诊室面积有两个相互冲突的目标",
        "findings": [{"conclusion": "保留每间20平方米或改为22平方米",
                      "basis": "用户同时给出两个目标", "status": "conflict",
                      "measurements": [{"label": "方案差额", "value": 40, "unit": "m2"}]}],
        "open_questions": ["确认单间净面积"],
    }))


class RequirementsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.sqlite3"
        self.store = Store(self.path)
        self.config = graph_config(str(uuid4()))

    def run_turn(self, responses, goal, kind=None, scope=None):
        model = ScriptedModel(*responses)
        options = {"task_type": kind, "task_scope": scope} if kind else {}
        with SqliteSaver.from_conn_string(str(self.path)) as saver, tracing_context(enabled=False):
            graph = mediplan(model, self.store, checkpointer=saver)
            snapshot = graph.get_state(self.config)
            args = continue_graph(snapshot, goal, options)[1] if snapshot.values else {"goal": goal, **options}
            events = list(graph.stream(args, self.config, stream_mode="custom", subgraphs=True))
            state = graph.get_state(self.config).values
        return state, [event for _, event in events]

    def test_handoff_uses_exact_published_room_schedule_for_net_area(self):
        brief = example_brief() | {"summary": "模型草稿把已知净面积误记为 460 m²。"}
        state, _ = self.run_turn(
            [delegate("draft"), create(0, 0, brief), publish(0, 1), finish(),
             reply(call(READ_BRIEF_AREAS, {"revision": 1})), finish()],
            "编制任务书并核对净面积", "requirements", {"operation": "draft"},
        )
        official = state["completion_result"]["area_statistics"]
        self.assertEqual(official["known_net_m2"], 360)
        self.assertEqual(official["missing_room_types"], 1)
        self.assertIsNone(official["net_m2"])
        area_read = next(item["receipt"]["data"] for item in state["evidence"] if item["tool"] == READ_BRIEF_AREAS)
        self.assertEqual(area_read["artifact"], state["completion_result"]["artifact"])
        self.assertEqual(area_read["area_statistics"], official)
        self.assertEqual(area_read["items"][0]["value"]["known_net_m2"], 360)

    def test_delegate_draft_then_revise_and_query_in_same_thread(self):
        brief = example_brief()
        confirmed_rooms = [{"name": "普通诊室", "count": 20, "unit_net_m2": 18}]
        draft, events = self.run_turn(
            [delegate("draft", confirmed_site_m2=3000, confirmed_rooms=confirmed_rooms), finish(),
             create(0, 0, brief), publish(0, 1), finish(), finish()],
            "20间普通诊室，每间18平方米", "requirements", {"operation": "draft"},
        )
        self.assertEqual(draft["status"], "completed")
        self.assertEqual(draft["completion_result"]["artifact"], {"key": BRIEF_KEY, "revision": 1})
        self.assertTrue(any(e["kind"] == "delegated" and e["specialist"] == "analyst" for e in events))
        self.assertTrue(any(e["kind"] == "completion_checked" and e["agent"] == "analyst" and not e["verified"]
                            for e in events))

        area = confirmed(20, "用户修改为单间20平方米")
        revised, _ = self.run_turn(
            [delegate("revise", confirmed_rooms=[{"room_id": "exam", "unit_net_m2": 20}]),
             reply(call("read_artifact", {"key": BRIEF_KEY, "revision": 1})),
             create(1, 1, {"rooms": [{"id": "exam", "unit_net_m2": area}]}), publish(1, 2),
             finish(), finish()],
            "仅修改普通诊室面积", "requirements", {"operation": "revise"},
        )
        self.assertEqual(revised["status"], "completed")
        self.assertEqual(revised["completion_result"]["artifact"]["revision"], 2)
        expected = example_brief()
        expected["rooms"][0]["unit_net_m2"] = area
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))
        self.assertEqual(self.store.read_revision(BRIEF_KEY, 1)[0], brief)

        query, events = self.run_turn(
            [reply(call("write_state", {"key": "area_memo", "expected_revision": 0, "value": {}})),
             reply(call("read_artifact", {"key": BRIEF_KEY, "revision": 2, "path": ["rooms", 0]})), finish()],
            "普通诊室面积是多少", "read_state", {"keys": [BRIEF_KEY]},
        )
        self.assertEqual(query["status"], "completed")
        rejected, = [e["receipt"] for e in events if e["kind"] == "tool_result" and not e["receipt"]["ok"]]
        self.assertEqual(rejected["error"]["code"], "permission_denied")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))

    def test_invalid_references_and_stale_revision_do_not_create_versions(self):
        brief = example_brief()
        bad = brief | {"rooms": [brief["rooms"][0] | {"group_id": "missing"}]}
        draft, _ = self.run_turn(
            [delegate("draft"), create(0, 0, bad), publish(0, 1),
             update(1, {"rooms": brief["rooms"]}), publish(0, 2), finish(), finish()],
            "生成任务书", "requirements", {"operation": "draft"},
        )
        self.assertEqual(draft["evidence"][1]["receipt"]["error"]["code"], "invalid_artifact")

        revised, _ = self.run_turn(
            [delegate("revise"), publish(2, 2), finish("blocked"), finish("blocked")],
            "尝试修改旧任务书", "requirements", {"operation": "revise"},
        )
        self.assertEqual(revised["evidence"][0]["receipt"]["error"]["code"], "stale_revision")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))

    def test_initial_task_can_correct_its_draft_before_completion(self):
        brief = example_brief()
        draft, _ = self.run_turn(
            [delegate("draft", confirmed_rooms=[{"name": "普通诊室", "unit_net_m2": 20}]),
             create(0, 0, brief, coverage={"confirmed_rooms": [{"room_id": "exam", "unit_net_m2": 20}]}),
             publish(0, 1),
             update(1, {"rooms": [{"id": "exam", "unit_net_m2": confirmed(20, "用户要求单间20平方米")}]}),
             publish(0, 2), finish(), finish()],
            "按已有场地初拟门诊策划", "requirements", {"operation": "draft"},
        )
        self.assertEqual(draft["status"], "completed")
        self.assertEqual(draft["completion_result"]["artifact"]["revision"], 1)
        self.assertEqual(draft["evidence"][1]["receipt"]["error"]["code"], "draft_incomplete")

    def test_read_only_analysis_can_report_and_cannot_publish_directly_or_through_delegation(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        state, events = self.run_turn(
            [delegate("revise"), delegate("analyze"),
             publish(1, 1), finish(), report(), finish(), finish()],
            "评估诊室需求冲突，只做分析", "requirements", {"operation": "analyze"},
        )
        receipts = [event["receipt"] for event in events if event["kind"] == "tool_result"]
        self.assertEqual([r["error"]["code"] for r in receipts if not r["ok"]],
                         ["permission_denied", "permission_denied", "completion_unverified"])
        self.assertEqual([e["specialist"] for e in events if e["kind"] == "delegated"], ["analyst"])
        finding, = state["completion_result"]["analysis"]["findings"]
        self.assertEqual(finding["status"], "conflict")
        self.assertEqual(finding["measurements"][0]["value"], 40)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))

    def test_confirming_a_conflict_resumes_the_original_task_and_reuses_prior_analysis(self):
        self.store.seed({BRIEF_KEY: example_brief()})
        paused, _ = self.run_turn(
            [delegate("analyze"), report(), finish(), finish("needs_input", "请确认每间净面积")],
            "需要在20或22平方米中确认一个数值", "requirements", {"operation": "revise"},
        )
        self.assertEqual(paused["status"], "needs_input")
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY][0], 1)
        resumed, events = self.run_turn(
            [delegate("revise", confirmed_rooms=[{"room_id": "exam", "unit_net_m2": 22}]),
             create(0, 1, {"rooms": [{"id": "exam", "unit_net_m2": confirmed(22, "用户恢复时确认22平方米")}]}),
             publish(1, 1), finish(), finish()],
            "我确认22平方米",
        )
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["task_id"], paused["task_id"])
        self.assertEqual(resumed["task_start"], paused["task_start"])
        self.assertEqual(resumed["evidence"][0], paused["evidence"][0])
        self.assertEqual([e["specialist"] for e in events if e["kind"] == "delegated"], ["analyst"])
        self.assertFalse(any(e["kind"] == "tool_started" and e["tool"] == REPORT_ANALYSIS.name for e in events))
        revision, brief = self.store.read([BRIEF_KEY])[BRIEF_KEY]
        self.assertEqual((revision, brief["rooms"][0]["unit_net_m2"]["value"]), (2, 22))

    def test_history_query_does_not_accept_a_stale_brief(self):
        self.store.seed({"project": {"site_m2": 3000}})
        brief = example_brief() | {"project_revision": 1}
        self.run_turn([delegate("draft"), create(0, 0, brief), publish(0, 1), finish(), finish()],
                      "根据项目地块编制任务书", "requirements", {"operation": "draft"})
        self.store.commit("site-updated", key="project", expected_revision=1, value={"site_m2": 2600})
        restored, events = self.run_turn(
            [reply(call("read_state", {"keys": [BRIEF_KEY]})), finish(), finish("blocked")],
            "恢复当前有效任务书", "read_state", {"keys": [BRIEF_KEY]},
        )
        self.assertEqual(restored["status"], "blocked")
        checks = [e for e in events if e["kind"] == "completion_checked"]
        self.assertEqual([e["verified"] for e in checks], [False])
