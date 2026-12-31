"""Supplementary rankings never replace the official Topology prediction."""
from copy import deepcopy
import json
import unittest

from agents.topology import tools
from infrastructure.data import fingerprint


def fixture(count=9):
    spaces = [dict(id=f"c{i:02}", type="consultation", functional_zone="Z02",
                   known="confirmed", scope="outpatient", level="room") for i in range(count)]
    spaces.append(dict(id="w", type="hall", functional_zone="Z01",
                       known="confirmed", scope="outpatient", level="open_space"))
    rooms = [dict(id=row["id"], access=["patient", "staff"] if row["id"] != "w" else ["patient"])
             for row in spaces]
    state = {"brief": {"rooms": rooms}}
    reply, result = tools.predict_access.func(state=state, spaces=spaces)
    if not result:
        raise AssertionError(reply)
    state.update(result)
    return state


class LookupAccess(unittest.TestCase):
    def test_global_pairs_can_concentrate_on_two_spaces_and_omit_rest(self):
        from graph.context import _prediction
        state = deepcopy(self.initial)
        pairs = [dict(a=a, b=b, score=1) for a in ("w", "c00") for b in ("c01", "c02", "c03")]
        state["prediction"]["candidates"] = pairs
        before = deepcopy(state)
        summary = _prediction(state)["候选覆盖"]
        self.assertEqual(summary["涉及空间数"], 5)
        self.assertEqual(summary["未涉及空间数"], 5)
        self.assertEqual(summary["未涉及示例"], ["c04", "c05", "c06", "c07", "c08"])
        self.assertEqual(summary["最集中两处"], ["w", "c00"])
        self.assertEqual(summary["涉及其中任一的对数"], 6)
        pairs.append(dict(a="w", b="c00", score=0))
        self.assertEqual(_prediction(state)["候选覆盖"]["涉及其中任一的对数"], 7)
        pairs.pop()
        self.assertEqual(state, before)
        for room in state["brief"]["rooms"]:
            if room["id"] == "c01":
                room["access"] = ["staff"]
        context = _prediction(state)
        self.assertEqual(context["无共同人员权限"]["对数"], 1)
        self.assertEqual(context["无共同人员权限"]["示例"], [["w", "c01"]])
        self.assertEqual(context["candidates"], before["prediction"]["candidates"])

    @classmethod
    def setUpClass(cls):
        cls.initial = fixture()

    def test_staff_query_beyond_global_budget_with_ties_and_adopted_window(self):
        self.assertIn("lookup_access", [t.name for t in tools.TOOLS])
        state = deepcopy(self.initial)
        state["decisions"] = [dict(brief_digest=fingerprint(state["brief"]), status="adopt",
                                   effect="service_window", target="c00", peer="c08")]
        before = deepcopy(state)
        reply, artifact = tools.lookup_access.func(state=state, target="c08", actor="staff")
        report = json.loads(reply)
        self.assertIsNone(artifact)
        self.assertEqual(state, before)
        self.assertEqual(report["eligible"], 7)
        self.assertEqual(report["covered"], 7)
        self.assertFalse(report["global_truncated"])
        self.assertEqual(report["tied_omitted"], 1)
        self.assertEqual(len(report["peers"]), 6)
        self.assertFalse({"w", "c00", "c08"} & {row["peer"] for row in report["peers"]})
        self.assertTrue(all(not row["official"] for row in report["peers"]))
        self.assertNotIn("sha256", reply)
        self.assertNotIn("spaces", reply)

    def test_context_explains_staff_gap_and_supplement_respects_window_stops(self):
        from graph.context import messages
        from graph.state import initial
        state = initial("门诊", {}, [], "design") | deepcopy(self.initial) | {"role": "topology"}
        state["brief"]["journeys"] = [
            dict(id="pickup", actor="patient", stops=["w", "c08"], windows=[dict(room="c08", peer="c00")])]
        state["prediction"]["brief_digest"] = fingerprint(state["brief"])
        context = json.loads(messages(state)[1]["content"])["prediction"]
        self.assertEqual(context["共同权限对数"], {"staff": 1, "patient": 10})
        self.assertEqual(context["集中最多"], {"room": "w", "pairs": 9})
        reply, _ = tools.lookup_access.func(state=state, target="c08", actor="staff")
        self.assertNotIn("c00", [row["peer"] for row in json.loads(reply)["peers"]])

    def test_reject_stale_wrong_model_wrong_actor_and_no_permission(self):
        for mutation in ("stale", "model", "actor", "room", "absent", "weights"):
            with self.subTest(mutation=mutation):
                state = deepcopy(self.initial)
                actor, target = "staff", "c00"
                if mutation == "stale":
                    state["brief"]["rooms"].pop()
                elif mutation == "model":
                    state["prediction"]["method"] = "GCN"
                elif mutation == "actor":
                    actor = "dirty"
                elif mutation == "room":
                    target = "w"
                elif mutation == "weights":
                    state["prediction"]["checkpoint_sha256"] = "wrong"
                else:
                    del state["prediction"]
                reply, artifact = tools.lookup_access.func(state=state, target=target, actor=actor)
                self.assertIsNone(artifact)
                self.assertNotIn("peers", reply)

    def test_limit_on_global_coverage_is_visible(self):
        state = fixture(47)
        reply, artifact = tools.lookup_access.func(state=state, target="c46", actor="staff")
        report = json.loads(reply)
        self.assertIsNone(artifact)
        self.assertTrue(report["global_truncated"])
        self.assertEqual(report["eligible"], 46)
        self.assertLess(report["covered"], report["eligible"])
        self.assertGreater(report["global_tied_omitted"], 0)
        self.assertIn("reviews", report["note"])
