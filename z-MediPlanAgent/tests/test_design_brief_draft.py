import tempfile
import unittest
from functools import partial
from pathlib import Path


from core.artifacts import validate_value
from core.store import Store
from core.tools import ToolError
from test_requirements import BriefCheck, confirmed, example_brief
from test_runtime import ToolCheck
from tools.design_brief import BRIEF_KEY, DESIGN_BRIEF
from tools.design_brief_draft import CREATE_BRIEF_DRAFT, DRAFT, DRAFT_KEY, PUBLISH_BRIEF
from tools.read_brief_draft import READ_BRIEF_DRAFT


def room_requirement(room):
    return {"id": f"req_{room['id']}", "kind": "service", "entity_ids": [room["id"]],
            "priority": "preferred", "description": "满足使用条件",
            "status": "inferred", "basis": "概念策划建议"}


class DraftTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state.sqlite3"
        self.store = Store(self.path)

    def test_partial_brief_remains_private_and_can_be_completed_after_reopening(self):
        brief = example_brief()
        first_room, second_room = brief["rooms"]
        first_batch = brief | {"rooms": [first_room], "relationships": []}
        plan = {"room_types": 2, "room_names": [r["name"] for r in brief["rooms"]],
                "room_specific_requirements": True}
        draft = BriefCheck(self.store)
        draft.create(patch=first_batch, coverage=plan)
        draft.reject_publication("draft_incomplete", 0, 1)
        lead = ToolCheck(draft.runtime, "lead")
        lead.rejected("invalid_input", "read_state", keys=[DRAFT_KEY])
        with self.assertRaises(ToolError):
            draft.completion()
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (0, None))
        self.assertEqual(self.store.read([DRAFT_KEY])[DRAFT_KEY][0], 1)
        requirements = [room_requirement(room) for room in brief["rooms"]]
        reopened = BriefCheck(Store(self.path))
        reopened.accepted(READ_BRIEF_DRAFT, view="rooms", revision=1)
        reopened.update(1, {"rooms": [second_room], "relationships": brief["relationships"]})
        reopened.reject_publication("stale_draft", 0, 1)
        reopened.reject_publication("draft_incomplete", 0, 2)
        reopened.update(2, {"requirements": requirements})
        reopened.publish(0, 3)
        self.assertEqual(reopened.completion()["artifact"], {"key": BRIEF_KEY, "revision": 1})
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief | {"requirements": requirements}))

    def test_publish_validator_rejects_invalid_reference_and_formal_base_race(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        bad_room = {"id": "exam", "group_id": "unknown"}
        self.store.publish("stage", key=DRAFT_KEY, expected_revision=0, request="stage",
                           produce=partial(CREATE_BRIEF_DRAFT.run, {
                               "expected_revision": 0, "base_revision": 1,
                               "patch": {"rooms": [bad_room]},
                           }), validate=partial(validate_value, DRAFT_KEY, DRAFT))

        def commit_formal(expected_revision):
            return self.store.publish("publish", key=BRIEF_KEY, expected_revision=expected_revision, request="publish",
                                      produce=partial(PUBLISH_BRIEF.run, {"draft_revision": 1}),
                                      validate=partial(validate_value, BRIEF_KEY, DESIGN_BRIEF))

        with self.assertRaisesRegex(ToolError, "Unknown group"):
            commit_formal(1)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        revised = brief | {"summary": "另一个已发布的有效版本"}
        self.store.commit("other", key=BRIEF_KEY, expected_revision=1, value=revised)
        with self.assertRaisesRegex(ToolError, "predates formal brief revision 2"):
            commit_formal(2)
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, revised))

    def test_staged_revision_inherits_untouched_formal_data(self):
        brief = example_brief()
        self.store.seed({BRIEF_KEY: brief})
        draft = BriefCheck(self.store, "revise")
        net_area = confirmed(21, "Revised")
        draft.create(0, 1, {"rooms": [dict(id="exam", unit_net_m2=net_area)]})
        draft.publish(1, 1)
        self.assertEqual(draft.completion()["artifact"]["revision"], 2)
        expected = example_brief()
        expected["rooms"][0]["unit_net_m2"] = net_area
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (2, expected))
        self.assertEqual(self.store.read_revision(BRIEF_KEY, 1)[0], brief)

    def test_ordinary_publication_can_recover_from_an_unreported_issue_id(self):
        brief = example_brief()
        unknown = "00000000-0000-0000-0000-000000000001"
        draft = BriefCheck(self.store)
        draft.create(patch=brief)
        rejected = draft.reject_publication("invalid_issue_response", 0, 1,
                                            issue_responses=[dict(issue_id=unknown, change="Unknown issue")])
        self.assertEqual(rejected["affected_entities"], [unknown])
        self.assertIn("omit issue_responses", rejected["message"])
        draft.publish(0, 1, issue_responses=[])
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))

    def test_projected_reads_and_delta_edits_preserve_downstream_until_publication(self):
        brief = example_brief()
        brief["requirements"] = [room_requirement(brief["rooms"][0])]
        self.store.seed({BRIEF_KEY: brief})
        self.store.commit("downstream", key="example_topology", expected_revision=0, value={"nodes": []},
                          dependencies=lambda _: [(BRIEF_KEY, 1)])
        draft = BriefCheck(self.store, "revise")
        draft.create(0, 1, coverage={"room_types": 2})
        summary = draft.accepted(READ_BRIEF_DRAFT, view="summary")
        group_first = draft.accepted(READ_BRIEF_DRAFT, view="group", group_id="clinical", limit=1,
                                     requirement_id="unused_filter")
        group_next = draft.accepted(READ_BRIEF_DRAFT, view="group", group_id="clinical", limit=1,
                                    offset=1, revision=1)
        areas = draft.accepted(READ_BRIEF_DRAFT, view="areas", group_id="clinical")
        draft.update(1, {"requirements": [{"id": "req_exam", "basis": "Updated design evidence"}],
                         "rooms": [{"id": "exam", "unit_net_m2": confirmed(20, "Updated net area")}]})
        requirement = draft.accepted(READ_BRIEF_DRAFT, view="requirements", requirement_id="req_exam")
        self.assertEqual(summary["counts"]["rooms"], 2)
        self.assertNotIn("rooms", summary)
        self.assertEqual(group_first["next_offset"], 1)
        self.assertEqual(group_next["items"][0]["value"]["id"], "wait")
        self.assertEqual((areas["known_net_m2"], areas["net_m2"], areas["missing_room_types"]), (360, None, 1))
        self.assertEqual(requirement["requirement"], brief["requirements"][0] | {"basis": "Updated design evidence"})
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (1, brief))
        self.assertFalse(self.store.describe(["example_topology"])["example_topology"][2])

        draft.update(2, {"remove_room_ids": ["wait"],
                         "remove_relationships": [{"from_id": "wait", "to_id": "exam", "relation": "near"}],
                         "site": {"site_m2": confirmed(3200, "Updated site area")}}, coverage={"room_types": 1})
        draft.publish(1, 3)
        draft.completion()
        self.assertTrue(self.store.describe(["example_topology"])["example_topology"][2])
        _, published = self.store.read([BRIEF_KEY])[BRIEF_KEY]
        self.assertEqual([room["id"] for room in published["rooms"]], ["exam"])
        self.assertEqual(published["relationships"], [])
        self.assertEqual(published["site"], brief["site"] | {"site_m2": confirmed(3200, "Updated site area")})

    def test_large_draft_can_publish_once_after_six_incremental_updates(self):
        original = example_brief()
        template = original["rooms"][0]
        rooms = [template | {"id": f"room_{index}", "name": f"Room {index}"} for index in range(60)]
        coverage = {"room_types": 60, "room_names": [room["name"] for room in rooms],
                    "room_specific_requirements": True}
        initial = original | {"rooms": [], "relationships": []}
        batches = [rooms[start:start + 10] for start in range(0, len(rooms), 10)]
        draft = BriefCheck(self.store)
        draft.create(patch=initial, coverage=coverage)
        for revision, batch in enumerate(batches, start=1):
            draft.update(revision, {"rooms": batch, "requirements": [room_requirement(room) for room in batch]})
        draft.publish(0, 7)
        draft.completion()
        self.assertEqual(self.store.read([BRIEF_KEY])[BRIEF_KEY], (
            1, initial | {"rooms": rooms, "requirements": [room_requirement(room) for room in rooms]},
        ))
