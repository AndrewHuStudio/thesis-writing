"""Role-specific route obligations survive separate publication and geometry reviews."""
from copy import deepcopy
import unittest

from agents.topology.tools import publish_topology
from infrastructure.data import fingerprint
from services.geometry.review import inspect_project
from test_layout_engine import data, witness


COMMISSION = "医护可进入诊室。两侧设置传递窗。"


def decision(inputs, effect="required_access", **changes):
    basis = "两侧设置传递窗" if effect == "service_window" else "医护可进入诊室"
    return dict(effect=effect, status="adopt", actor="staff", target="a", peer="",
                owner="topology", id="D1", ref="commission", basis=basis, reason="核对委托",
                brief_digest=fingerprint(inputs["brief"])) | changes


def publish(inputs, *decisions):
    prediction = dict(method="MLP", brief_digest=fingerprint(inputs["brief"]),
                      candidates=[dict(a="a", b="b", score=1)])
    state = dict(inputs, commission=COMMISSION, prediction=prediction, decisions=list(decisions))
    accepted = any(r["kind"] in ("door", "controlled_door") for r in inputs["topology"]["links"])
    reviews = [dict(a="a", b="b", decision="accept" if accepted else "reject", reason="核对通行")]
    return publish_topology.func(state=state, **inputs["topology"], strategy="入口分流", reviews=reviews)


def review(inputs, *decisions):
    return inspect_project(dict(inputs, commission=COMMISSION, candidate=witness(inputs), decisions=list(decisions)))


class ServiceAccess(unittest.TestCase):
    def test_patient_access_does_not_satisfy_staff_obligation(self):
        inputs = data()
        reason, result = publish(inputs, decision(inputs))
        self.assertIsNone(result, reason)
        self.assertIn("required_access", reason)
        self.assertIn("staff", reason)
        self.assertIn('"target":"a"', reason)

    def test_only_current_adopted_obligations_block(self):
        inputs = data()
        original = deepcopy(inputs)
        reason, result = publish(inputs, decision(inputs, status="pending"),
                                 decision(inputs, status="reject"), decision(inputs, brief_digest="old"),
                                 decision(inputs, effect="other"))
        self.assertIsNotNone(result, reason)
        self.assertIn("unreachable_access", reason)
        self.assertIn("staff", reason)
        self.assertEqual(original, inputs)

    def test_lead_independently_checks_actual_access(self):
        inputs = data()
        report = review(inputs)
        self.assertTrue(report["ok"])
        self.assertEqual(report["service_access"]["warnings"], [
            {"code": "unreachable_access", "target": "a", "actor": "staff"}])
        blocked = review(inputs, decision(inputs))
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["service_access"]["errors"][0]["code"], "required_access")
        inputs["topology"]["links"][0].update(kind="controlled_door", actors=["patient", "staff"])
        reason, published = publish(inputs, decision(inputs))
        self.assertIsNotNone(published, reason)
        good = review(inputs, decision(inputs))
        self.assertTrue(good["ok"])
        self.assertFalse(good["service_access"]["warnings"])
        self.assertFalse(good["service_access"]["errors"])

    def test_service_window_requires_nontraversable_opening_between_the_named_rooms(self):
        inputs = data()
        inputs["brief"]["journeys"] = []
        requested = decision(inputs, "service_window", target="b", actor="", peer="a")
        link = inputs["topology"]["links"][0]
        link.update(reason="发药窗口作仅患者可达的受控开口", kind="controlled_door")
        message, result = publish(inputs)
        self.assertIsNotNone(result, message)
        self.assertIn("window_as_door", message)
        report = review(inputs, requested)
        self.assertFalse(report["ok"])
        self.assertEqual(report["service_access"]["errors"][0]["code"], "service_window")
        for kind in ("door", "controlled_door", "wall"):
            with self.subTest(kind=kind):
                link.update(kind=kind, actors=[] if kind == "wall" else ["patient"])
                message, result = publish(inputs, requested)
                self.assertIsNone(result, message)
                self.assertIn("service_window", message)
        link.update(kind="window", actors=[])
        message, result = publish(inputs, requested)
        self.assertIsNotNone(result, message)
        report = review(inputs, requested)
        self.assertTrue(report["ok"])
        inputs["topology"]["links"].append(dict(link, kind="door", actors=["staff"]))
        message, result = publish(inputs, requested)
        self.assertIsNone(result, message)
        self.assertIn("service_window", message)

    def test_exit_or_unrelated_room_cannot_supply_a_route(self):
        inputs = data()
        inputs["site"]["entrances"][1]["role"] = "exit"
        inputs["topology"]["links"][0]["actors"].append("staff")
        message, result = publish(inputs, decision(inputs, target="b"))
        self.assertIsNone(result, message)
        self.assertIn("required_access", message)
        inputs["site"]["entrances"][1]["role"] = "service"
        message, result = publish(inputs, decision(inputs, target="other"))
        self.assertIsNone(result, message)
        self.assertIn("required_access", message)

    def test_a_door_serving_a_named_counter_is_not_itself_a_window(self):
        inputs = data()
        for text in ("窗口及咨询台面向候药侧，另一个房间仅设传物窗", "人员门避开传递窗", "门不作为窗口"):
            with self.subTest(text=text):
                inputs["topology"]["links"][0]["reason"] = text
                message, result = publish(inputs)
                self.assertIsNotNone(result, message)
                self.assertNotIn("window_as_door", message)

    def test_an_authorised_indirect_route_does_not_require_a_second_door_to_the_same_room(self):
        from test_layout_engine_constraints import chain
        inputs = chain(3)
        links = inputs["topology"]["links"]
        links[1]["actors"] = ["patient", "staff"]
        links.append(dict(a="a", b="c", kind="controlled_door", actors=["staff"], reason="工作路径"))
        message, result = publish(inputs, decision(inputs))
        self.assertIsNotNone(result, message)
        links[1].update(kind="window", actors=[])
        message, result = publish(inputs, decision(inputs))
        self.assertIsNone(result, message)
        self.assertIn("required_access", message)

    def test_violations_identify_the_adopted_decision_without_repeating_its_evidence(self):
        inputs = data()
        message, result = publish(inputs, decision(inputs, id="D4", basis="do-not-repeat"))
        self.assertIsNone(result, message)
        self.assertIn('"decision":"D4"', message)
        self.assertNotIn("do-not-repeat", message)
