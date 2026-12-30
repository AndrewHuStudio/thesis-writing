"""No model messages or network. Use real tools and two closed mathematical hexagons."""
from copy import deepcopy
from math import cos, pi, sin
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.launch import assemble, launch
from core.authority import Permissions
from core.data import Denied, decode, encode
from core.disclosure import policies
from core.engine import turn_tools, use_tool
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages, task_context, validate_action
from core.store import Journal
from test_agents_integration import organization
from test_agents_program import program
from test_tools_medigraph import semantics


def specimen():
    def polygon(radius):
        ring = [[round(radius * sin(2 * pi * i / 6), 3), round(radius * cos(2 * pi * i / 6), 3)]
                for i in range(6)]
        return [*ring, ring[0]]
    outer = polygon(50)
    entrances = [dict(id="south", role="patient", point=outer[3]),
                 dict(id="north", role="service", point=outer[0])]
    return dict(commission="应提供接诊、等候。", layout_site=dict(
        units="m", redline=outer, buildable=polygon(30), entrances=entrances))


class Outbound(unittest.TestCase):
    def setUp(self):
        self.project = specimen()
        self.roles, self.names, self.prompts = assemble()
        self.access = Permissions(self.names, False)
        self.wires = policies(self.roles, self.prompts, self.access, self.project)
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "projection.sqlite")
        self.session = self.db.begin("unit", "decision", "run", 0, {"project": self.project}, 32)
        self.addCleanup(self.session.close)
        self.task = "1" * 32

    def view(self, name):
        role = self.roles[name]
        return self.session.snapshot(role.reads, role.writes)

    def context(self, name):
        return task_context(self.project["commission"], self.view(name), name, self.task)

    def call(self, name, tool, args):
        result = use_tool(self.session, self.access, self.roles[name], tool, args, self.view(name),
                          self.task, self.project["commission"], self.session.status)
        return {"name": tool, "result": result}

    def serialize(self, name, context, wire=None):
        policy = wire or self.wires[name]
        messages = first_messages(self.prompts[name], context)
        tools = turn_tools(policy.role, policy.permissions, context=context)
        raw = body(MODEL, messages, tools, policy=policy)
        request = decode(raw)
        self.assertEqual(raw, encode(request))
        self.assertEqual(set(request), {"messages", "model", "stream", "tools", "parallel_tool_calls"})
        self.assertIs(request["parallel_tool_calls"], False)
        self.assertEqual(request["model"], MODEL)
        self.assertIs(request["stream"], False)
        self.assertEqual(request["tools"], tools)
        prompt, user = request["messages"]
        self.assertEqual(prompt["content"], self.prompts[name])
        self.assertEqual(user["role"], "user")
        self.assertEqual(self.session.status()["attempts"], 0)
        return decode(user["content"])

    def solve(self):
        results = {}
        def checked(role, name, args):
            rec = self.call(role, name, args)
            self.assertIsNone(rec["result"]["error"], name)
            results[name] = rec

        checked("Analyst", "audit_program", program() | {"project_version": 1})
        checked("Analyst", "journey_stations", {"draft_version": 1})
        checked("Analyst", "publish_brief", dict(draft_version=1, journeys=[
            dict(id="v", actor="patient", stops=["l", "r"])]))
        checked("Topology", "prediction_dictionary", {})
        checked("Topology", "predict_access", dict(brief_version=1, method="Frequency", spaces=semantics()))
        checked("Topology", "read_predictions", dict(brief_version=1, predictions_version=1))
        checked("Topology", "publish_topology", organization())
        checked("Layout", "solve_layout", dict(brief_version=1, topology_version=1, rationale="离线几何"))
        candidate = self.view("Lead").data["layout"]["candidates"][0]
        checked("Lead", "inspect_candidate", dict(layout_version=1, candidate_id=candidate["id"]))
        return results

    def test_real_serialization_per_role_and_purpose(self):
        report = launch("check", {"project": self.project})
        self.assertEqual(report["attempts"], 0)
        self.assertEqual(set(report["outbound"]), set(self.roles))
        records = self.solve()
        for name in self.roles:
            with self.subTest(name=name):
                context = self.context(name)
                receipts = [self.call(name, "read_commission", {})]
                receipts.extend(rec for tool, rec in records.items() if tool in self.names[name])
                outgoing = self.serialize(name, context | {"receipts": receipts})
                serialized = encode(outgoing).decode()
                for secret in ("geometry", "bounds", "measurements", "receipt", "input_digest",
                               "asset_sha256", "run_sha256", "split_sha256", "task_id", "spaces",
                               "reasoning_content", "tool_calls", "tool_call_id", "arguments"):
                    self.assertNotIn(f'"{secret}":', serialized)
                self.assertEqual(outgoing["data"]["project"], self.project)
                self.assertLessEqual(outgoing["data"].keys(), set(self.roles[name].reads))
                if name == "Lead":
                    self.assertEqual(outgoing["data"]["layout"], records["solve_layout"]["result"]["output"])
                if name == "Analyst":
                    self.assertEqual(outgoing["data"]["draft"]["rooms"], program()["rooms"])
                if name == "Topology":
                    self.assertEqual(len(outgoing["data"]["predictions"]["candidates"]), 1)
                if name == "Layout":
                    self.assertEqual(outgoing["data"]["topology"]["entrances"], organization()["entrances"])

    def test_lead_deduplicates_only_an_exact_checked_draft_of_this_brief(self):
        self.solve()
        context = self.context("Lead")
        self.assertNotIn("draft", self.serialize("Lead", context)["data"])
        context["versions"]["draft"] += 1
        self.assertIn("draft", self.serialize("Lead", context)["data"])
        context["versions"]["draft"] -= 1
        context["data"]["draft"]["rooms"][0]["name"] = "另一间诊室"
        self.assertIn("draft", self.serialize("Lead", context)["data"])
        context["data"]["draft"]["rooms"][0]["name"] = "联系人 test@example.org"
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.serialize("Lead", context)

    def test_disallowed_content_never_reaches_wire(self):
        for unsafe in ("联系电话 13800000000", "mail@invalid.example", "某市某区某街道",
                       "定位 116.12345, 39.12345", r"D:\private\file", "LangSmith trace",
                       "原图 https://invalid.example", "病历号 a", "Traceback: failure"):
            with self.subTest(unsafe=unsafe):
                project = self.project | {"commission": unsafe}
                check = launch("check", {"project": project})
                self.assertEqual(check["outbound"], {"reason": "disclosure_denied"})
        records = self.solve()
        for name, inject in (
            ("Analyst", {"layout": self.view("Lead").data["layout"]}),
            ("Lead", {"selection": {"receipt": {"raw": "local"}}}),
            ("Topology", {"asset": "counts"}),
            ("Layout", {"trace": True}),
        ):
            context = self.context(name)
            context["data"].update(inject)
            with self.assertRaises(Denied):
                self.serialize(name, context)
        context = self.context("Lead")
        context["data"]["layout"]["summary"]["candidates"][0]["geometry"] = {}
        with self.assertRaises(Denied):
            self.serialize("Lead", context)
        for extra in ({"geometry": {}}, {"columns": []}, {"receipt": {}}, {"raw_error": "x"}):
            bad = deepcopy(records["solve_layout"])
            bad["result"]["output"].update(extra)
            with self.assertRaises(Denied):
                self.serialize("Layout", self.context("Layout") | {"receipts": [bad]})
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_same_role_bounded_correction_only(self):
        role = "Analyst"
        permission = Permissions(self.names, False, "role_context_tools_same_role_validation")
        wire = policies(self.roles, self.prompts, permission, self.project)[role]
        feedback = validate_action("audit_program", {}, wire.schemas, permission, role, self.task)
        context = task_context(wire.goals[0], self.view(role), role, self.task, feedback)
        with self.assertRaises(Denied):
            self.serialize(role, context)
        message = self.serialize(role, context, wire)
        self.assertEqual(message["validation"]["issues"], feedback.issues)
        context["validation"]["issues"][0]["path"] = "secret.token"
        with self.assertRaises(Denied):
            self.serialize(role, context, wire)

    def test_catalog_and_messages_cannot_be_replaced(self):
        wire = self.wires["Lead"]
        messages = first_messages(wire.prompt, self.context("Lead"))
        for payload, tools in ((messages, []), (messages + [{"raw": "private"}], wire.tools),
                               (messages, self.wires["Analyst"].tools),
                               (first_messages("unbound", self.context("Lead")), wire.tools)):
            with self.assertRaises(Denied):
                body(MODEL, payload, tools, policy=wire)
        with self.assertRaisesRegex(Denied, "wrong_service"):
            body("other", messages, wire.tools, policy=wire)

    def test_nested_tool_metadata_does_not_mutate_registration(self):
        wire = self.wires["Lead"]
        messages = first_messages(wire.prompt, self.context("Lead"))
        altered = wire.tools
        altered[0]["function"]["parameters"]["description"] = "debug note"
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body(MODEL, messages, altered, policy=wire)
        self.assertNotIn("description", wire.tools[0]["function"]["parameters"])

    def test_reject_unknown_fields_in_error_history(self):
        args = program() | {"project_version": 1}
        args["rooms"][0]["positions"] = 1
        record = self.call("Analyst", "audit_program", args)
        self.assertEqual(record["result"]["error"], "unbalanced_program")
        context = self.context("Analyst") | {"receipts": [record]}
        result = self.serialize("Analyst", context)["receipts"][0]
        self.assertEqual(result["category"], "unbalanced_program")
        self.assertNotIn("path", encode(result).decode())
        record["result"]["output"]["traceback"] = "private"
        with self.assertRaises(Denied):
            self.serialize("Analyst", context)

    def test_final_readback_rejects_wrong_build_duplicate_and_modified_content(self):
        self.solve()
        candidate = self.view("Lead").data["layout"]["candidates"][0]
        args = dict(layout_version=1, candidate_id=candidate["id"], reason="单元测试",
                    pending=candidate["receipt"]["pending"])
        self.call("Lead", "select_candidate", args)
        receipt = self.db.read_terminal("unit")
        token = receipt["receipt_id"]
        self.assertEqual(receipt["slot"], 0)
        before = self.db.path.read_bytes()
        self.assertEqual(self.db.read_selection(token, None)["candidate"], candidate)
        with self.assertRaisesRegex(Denied, "stale_selection"):
            self.db.read_selection(token, "stale")
        self.assertEqual(before, self.db.path.read_bytes())
        with self.db.transaction() as db:
            stored = decode(db.execute("SELECT documents FROM jobs").fetchone()[0])
            stored["layout"][1]["candidates"].append(candidate)
            db.execute("UPDATE jobs SET documents=?", (encode(stored),))
        with self.assertRaisesRegex(Denied, "ambiguous_candidate"):
            self.db.read_selection(token, None)
        with self.db.transaction() as db:
            stored["layout"][1]["candidates"].pop()
            stored["layout"][1]["conflicts"] = [{"code": "room_budget"}]
            db.execute("UPDATE jobs SET documents=?", (encode(stored),))
        changed = self.db.path.read_bytes()
        with self.assertRaisesRegex(Denied, "invalid_selection"):
            self.db.read_selection(token, None)
        self.assertEqual(changed, self.db.path.read_bytes())
        with self.db.transaction() as db:
            stored["layout"][1]["conflicts"] = []
            stored["brief"][1]["rooms"][0]["name"] = "改写"
            db.execute("UPDATE jobs SET documents=?", (encode(stored),))
        with self.assertRaisesRegex(Denied, "receipt_mismatch"):
            self.db.read_selection(token, None)

    def test_nonempty_conflicts_refuse_seal_and_preserve_open_transaction(self):
        self.solve()
        layout = self.view("Lead").data["layout"]
        candidate = layout["candidates"][0]
        layout["conflicts"] = [{"owner": "Layout", "code": "room_budget"}]
        inputs = ("project", "brief", "topology")
        self.session.publish(self.session.snapshot(inputs, ("layout",)), {"layout": layout})
        prior = self.session.snapshot((*inputs, "layout"), ("selection",))
        record = dict(status="pending_review", completed=False, candidate_id=candidate["id"],
                      receipt=candidate["receipt"], pending=candidate["receipt"]["pending"],
                      layout_task=layout["task_id"], layout_version=2)
        before = self.session.status()
        with self.assertRaisesRegex(Denied, "invalid_selection"):
            self.session.publish(prior, {"selection": record}, terminal="selected")
        self.assertEqual(before, self.session.status())
        self.assertEqual(self.session.status()["attempts"], 0)
        with self.assertRaisesRegex(Denied, "missing_terminal"):
            self.db.read_terminal("unit")

    def test_last_debit_can_seal_an_already_verified_candidate(self):
        from core.runtime import collaborate
        from core.data import fingerprint
        self.solve()
        candidate = self.view("Lead").data["layout"]["candidates"][0]
        for index in range(32):
            self.session.reserve("Lead", str(index), fingerprint(index))
        self.call("Lead", "select_candidate", dict(layout_version=1, candidate_id=candidate["id"],
                  pending=candidate["receipt"]["pending"], reason="单元测试"))
        collaborate(self.roles, self.prompts, self.project["commission"], self.session,
                    self.access, None, None)
        record = self.db.read_terminal("unit")
        self.assertEqual((record["attempts"], record["terminal"]), (32, "selected"))
        self.assertEqual(self.db.read_selection(record["receipt_id"], None)["candidate"], candidate)
