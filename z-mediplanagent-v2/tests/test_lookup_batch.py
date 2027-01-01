"""One ordered read-only batch shares inference without widening access or lifetime."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from langgraph.checkpoint.memory import InMemorySaver

from agents.topology import lookup, tools
from graph.state import initial
from graph.workflow import build
from services import medigraph
from test_lookup_access import fixture
from test_research_turn import answer, BatchScript


class LookupBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = fixture()

    def graph(self, queries):
        state = initial("复核人员和房间", {}, [], "design") | deepcopy(self.example)
        model = BatchScript(answer("transfer", [dict(target="topology", reason="按人群复核")]),
                            *(answer("lookup_access", row) for row in queries),
                            answer("pause", [dict(reason="结束补查")]))
        runner = build(model, InMemorySaver())
        return runner, state, {"configurable": {"thread_id": "check"}}

    def test_per_actor_permissions_and_one_expansion_per_turn(self):
        calls = [dict(target="c01", actor="patient"), dict(target="c01", actor="staff"),
                 dict(target="w", actor="staff"), dict(target="c00", actor="patient")]
        graph, state, config = self.graph([calls, calls[:2]])
        with patch.object(medigraph, "predict", wraps=medigraph.predict) as predict:
            result = graph.invoke(state, config)
        receipts = [e["note"] for e in result["events"] if e["action"] == "lookup_access"]
        self.assertEqual(len(receipts), 6)
        self.assertEqual(receipts[:2], receipts[-2:])
        self.assertIn("w", [v["peer"] for v in json.loads(receipts[0])["peers"]])
        self.assertNotIn("w", [v["peer"] for v in json.loads(receipts[1])["peers"]])
        self.assertIn("权限", receipts[2])
        self.assertEqual(json.loads(receipts[3])["target"], "c00")
        self.assertEqual(result["prediction"], state["prediction"])
        self.assertEqual(predict.call_count, 2)

    def test_stop_and_resume_rechecks_assets_instead_of_using_previous_receipt(self):
        calls = [dict(target="c01", actor="staff"), dict(target="c02", actor="patient")]
        runner, state, config = self.graph([calls])
        pending = runner.invoke(state, config, interrupt_after=["receive"])
        self.assertEqual(len(pending["research_batch"]["receipts"]), 1)
        with patch.object(medigraph, "ENTRY_SHA256", "untrusted"):
            resumed = runner.invoke(None, config)
        receipts = [e["note"] for e in resumed["events"] if e["action"] == "lookup_access"]
        self.assertEqual(json.loads(receipts[0])["target"], "c01")
        self.assertIn("无法核验", receipts[1])
        self.assertNotIn("peers", receipts[1])

    def test_changed_thread_call_or_model_must_reverify_within_same_turn(self):
        state = deepcopy(self.example)
        state.update(call={"tool_calls": [{"id": "a"}, {"id": "b"}]}, turn=4,
                     research_batch=dict(remaining=[dict(name="lookup_access")]))
        config = {"configurable": {"thread_id": "A"}}
        query = dict(state=state, target="c01", actor="staff")
        with patch.object(lookup, "get_config", return_value=config), patch.object(lookup, "_slot", None):
            reply, _ = tools.lookup_access.func(**query)
            self.assertIn("peers", json.loads(reply))
            with patch.object(medigraph, "expanded_mlp", side_effect=medigraph.PredictionError("untrusted")):
                config["configurable"]["thread_id"] = "B"
                self.assertIn("无法核验", tools.lookup_access.func(**query)[0])
                config["configurable"]["thread_id"] = "A"
                self.assertIn("无法核验", tools.lookup_access.func(**deepcopy(query))[0])
                with patch.object(medigraph, "ENTRY_SHA256", "changed"):
                    self.assertIn("无法核验", tools.lookup_access.func(**query)[0])
                state["prediction"]["checkpoint_sha256"] = "different"
                self.assertIn("无法核验", tools.lookup_access.func(**query)[0])
