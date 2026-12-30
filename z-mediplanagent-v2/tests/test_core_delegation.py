"""Native argument validation, delegated snapshots and final JSON, without a model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from uuid import uuid4

from app.commission import parse
from app.launch import assemble
from core import runtime
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.disclosure import policies
from core.engine import use_tool
from core.host import MODEL
from core.provider import body, reserve_request
from core.store import Journal
from core.validation import InvalidArguments, validate_call
from test_agents_program import program
from test_app_original import EXAMPLE, PROJECT
from test_core_outbound import specimen


class DelegatedGoals(unittest.TestCase):
    def start(self, project):
        self.roles, names, self.prompts = assemble()
        excluded = {"request_revision", "publish_design_organization", "trial_layout"}
        tools = {name: tuple(t for t in allowed if t not in excluded) for name, allowed in names.items()}
        self.assertEqual({k: len(v) for k, v in tools.items()},
                         {"Lead": 6, "Analyst": 8, "Topology": 6, "Layout": 2})
        self.access = Permissions(tools, False, "role_context_tools_same_role_validation")
        tmp = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.db = Journal(Path(tmp.name) / "local.sqlite")
        self.session = self.db.begin("local", "unit", "run", 0, {"project": project}, 32)
        self.addCleanup(self.session.close)
        self.project = project
        self.task = uuid4().hex

    def lead(self, *receipts):
        return runtime.prepare_turn(self.roles, self.prompts, self.session, self.access,
                                    "Lead", self.project["commission"], self.task, receipts)

    def raw(self, frame):
        wire = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)[frame.role]
        return body(MODEL, frame.messages, frame.definitions, policy=wire)

    def schema(self, parent):
        return next(t["function"]["parameters"] for t in decode(self.raw(parent))["tools"]
                    if t["function"]["name"] == "delegate")

    def child(self, parent, args):
        return runtime.delegate_frame(self.roles, self.prompts, self.session, self.access, parent, args)

    def test_free_form_inputs_rejected_at_declaration_and_runtime(self):
        self.start(parse(decode(EXAMPLE.read_bytes())))
        parent = self.lead()
        schema = self.schema(parent)
        for label, goal in (("field notation", "按 {department} 核对工位"), ("restricted term", "核对坐标系说明"),
                            ("length", "核" * 8001), ("private", "患者姓名"), ("blank", " "),
                            ("unlisted", "随意转述委托"), ("raw", self.project["commission"])):
            with self.subTest(case=label):
                args = {"role": "Analyst", "goal": goal}
                with self.assertRaises(InvalidArguments):
                    validate_call(schema, args)
                with self.assertRaises(Denied):
                    self.child(parent, args)
        self.assertEqual(self.session.status(), {"revision": 1, "attempts": 0, "versions": {"project": 1}})

    def test_every_declared_pair_matches_child_objective_and_snapshot(self):
        self.start(parse(decode(EXAMPLE.read_bytes())))
        parent = self.lead()
        schema = self.schema(parent)
        fields = schema["properties"]
        self.assertEqual(set(fields), {"role", "goal"})
        self.assertIn("enum", fields["goal"])
        for target in fields["role"]["enum"]:
            accepted = set()
            for goal in fields["goal"]["enum"]:
                args = dict(role=target, goal=goal)
                try:
                    validate_call(schema, args)
                except InvalidArguments:
                    with self.assertRaises(InvalidArguments):
                        self.child(parent, args)
                    continue
                child = self.child(parent, args)
                self.assertEqual(child.role, target)
                self.assertEqual(child.parent_id, parent.task_id)
                context = decode(decode(self.raw(child))["messages"][1]["content"])
                self.assertEqual(context["goal"], goal)
                self.assertEqual(fingerprint(context["data"]), PROJECT)
                self.assertEqual(context["versions"], {k: parent.turn.versions[k] for k in child.turn.versions})
                accepted.add(goal)
            expected = {"Analyst": {("audit_program", "publish_brief"), ("audit_program",), ("read_commission",)},
                        "Topology": {("read_commission",)}, "Layout": {("read_commission",)}}
            self.assertEqual({item.tools for item in self.roles["Lead"].delegations if item.goal in accepted},
                             expected[target])
            self.assertNotEqual(accepted, set(fields["goal"]["enum"]))

    def test_declared_goal_cannot_be_replaced_with_an_unlisted_child_instruction(self):
        self.start(specimen())
        frame = runtime.prepare_turn(self.roles, self.prompts, self.session, self.access, "Analyst",
                                     "另行转述任务", uuid4().hex, parent_id=self.task)
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.raw(frame)

    def test_limited_grant_removes_other_roles_and_ungranted_kinds_of_work(self):
        self.start(specimen())
        full = set(self.schema(self.lead())["properties"]["goal"]["enum"])
        self.access = Permissions({"Lead": ("delegate", "report_blocked"), "Analyst": ("read_commission",)}, False)
        parent = self.lead()
        fields = self.schema(parent)["properties"]
        self.assertEqual(fields["role"]["enum"], ["Analyst"])
        offered, = fields["goal"]["enum"]
        child = self.child(parent, dict(role="Analyst", goal=offered))
        context = decode(decode(self.raw(child))["messages"][1]["content"])
        self.assertEqual((context["data"]["project"], context["goal"]), (self.project, offered))
        self.assertEqual([d["function"]["name"] for d in child.definitions], ["read_commission"])
        for other in full - {offered}:
            with self.assertRaises(InvalidArguments):
                self.child(parent, dict(role="Analyst", goal=other))
        with self.assertRaisesRegex(Denied, "role_denied"):
            self.child(parent, dict(role="Layout", goal=offered))
        with self.assertRaisesRegex(Denied, "invalid_delegation"):
            self.child(child, dict(role="Analyst", goal=offered))

    def test_no_matching_objective_preserves_authorized_blocked_exit(self):
        self.start(specimen())
        self.access = Permissions({"Lead": ("delegate", "report_blocked"), "Analyst": ("journey_stations",)}, False)
        parent = self.lead()
        self.assertEqual([t["function"]["name"] for t in decode(self.raw(parent))["tools"]], ["report_blocked"])
        goal = next(d.goal for d in self.roles["Lead"].delegations if "journey_stations" in d.tools)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.child(parent, dict(role="Analyst", goal=goal))
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_read_then_delegation_then_publication_requires_a_current_parent(self):
        self.start(specimen())
        initial = self.lead()
        schema = self.schema(initial)
        read = use_tool(self.session, self.access, self.roles["Lead"], "read_commission", {},
                        initial.turn, self.task, initial.objective, self.session.status)
        after_read = self.lead(dict(name="read_commission", result=read))
        self.assertEqual(schema, self.schema(after_read))
        draft_goal = next(d.goal for d in self.roles["Lead"].delegations if d.tools == ("audit_program",))
        args = dict(role="Analyst", goal=draft_goal)
        child = self.child(after_read, args)
        result = use_tool(self.session, self.access, self.roles[child.role], "audit_program",
                          program() | {"project_version": 1}, child.turn, child.task_id,
                          child.objective, self.session.status)
        self.assertEqual(result["published"], {"draft": 1})
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.child(after_read, args)
        reference = dict(role=child.role, task=child.task_id, published=result["published"])
        returned = self.lead(dict(name="delegate", result=reference))
        parent_context = decode(decode(self.raw(returned))["messages"][1]["content"])
        self.assertEqual(parent_context["receipts"][0]["status"], "published")
        next_goal = next(d.goal for d in self.roles["Lead"].delegations if "journey_stations" in d.tools)
        following = self.child(returned, dict(role="Analyst", goal=next_goal))
        visible = decode(decode(self.raw(following))["messages"][1]["content"])
        self.assertEqual(visible["goal"], next_goal)
        self.assertEqual(visible["data"]["project"], self.project)
        self.assertEqual(visible["data"]["draft"], parent_context["data"]["draft"])
        self.assertEqual(visible["versions"], dict(project=1, draft=1, revision=0, brief=0))
        self.assertNotIn("receipts", visible)

    def test_schema_correction_is_bounded_and_local_details_never_reach_the_child(self):
        self.start(specimen())
        parent = self.lead()
        schemas = {"delegate": self.schema(parent)}
        goal = next(d.goal for d in self.roles["Lead"].delegations if d.role == "Analyst")
        args = dict(role="Analyst", goal=goal)
        for invalid, expected in ((args | {"unlisted_note": "内部资料"}, ("$", "unknown_field")),
                                  ({"role": "Analyst"}, ("goal", "required")),
                                  (args | {"role": "Layout"}, ("goal", "enum")),
                                  (args | {"goal": "自定义内容"}, ("goal", "enum"))):
            feedback = runtime.validate_action("delegate", invalid, schemas, self.access, "Lead", self.task)
            self.assertEqual(feedback.rejection, expected)
            updated = runtime.prepare_turn(self.roles, self.prompts, self.session, self.access, "Lead",
                                           parent.objective, self.task, feedback=feedback)
            raw = self.raw(updated)
            context = decode(decode(raw)["messages"][1]["content"])
            self.assertEqual(context["validation"], {"error": "invalid_arguments",
                             "issues": [{"path": expected[0], "kind": expected[1]}]})
            self.assertNotIn("rejection", context)
            self.assertNotIn(b"unlisted_note", raw)
            child = self.child(updated, args)
            self.assertNotIn("validation", decode(decode(self.raw(child))["messages"][1]["content"]))
        self.assertEqual(self.session.status()["attempts"], 0)

    def test_only_closed_categories_and_declared_fields_can_be_persisted(self):
        self.start(specimen())
        parent = self.lead()
        seq = reserve_request(self.session, "Lead", fingerprint(1), self.raw(parent))
        self.session.record(seq, outcome="tool_calls", names=["delegate"])
        for unsafe in (("unknown_field", "enum"), ("goal", "raw error"), ("role", "enum", "extra")):
            with self.assertRaisesRegex(Denied, "invalid_rejection"):
                self.session.record(seq, outcome="failed", reason="invalid_arguments", rejection=unsafe)
        for value, kind in (("核" * 8001, "length"), ("含有\u200b隐形字符", "restricted"),
                            ("｛字段｝", "restricted"), (" ", "blank")):
            with self.assertRaises(runtime.DelegationDenied) as caught:
                self.child(parent, dict(role="Analyst", goal=value))
            self.assertEqual(caught.exception.rejection, ("goal", kind))
        self.assertEqual(self.session.status()["attempts"], 1)

    def test_private_goal_stops_locally_and_seals_only_a_bounded_category(self):
        self.start(specimen())
        parent = self.lead()
        seq = reserve_request(self.session, "Lead", fingerprint(1), self.raw(parent))
        self.session.record(seq, outcome="tool_calls", names=["delegate"])
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            with runtime.guarded_turn(self.session, RLock()), runtime.processing(self.session, seq):
                self.child(parent, {"role": "Analyst", "goal": "请核对患者姓名"})
        end = self.db.read_terminal("local")
        self.assertEqual((end["terminal"], end["attempts"], end["versions"]), ("blocked", 1, {"project": 1}))
        step, = end["steps"]
        self.assertEqual((step["outcome"], step["reason"]), ("failed", "disclosure_denied"))
        self.assertEqual(step["rejection"], {"field": "goal", "kind": "restricted"})
        self.assertEqual(step["delivery"], "not_sent")
        self.assertNotIn("患者姓名", encode(end).decode())
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.lead()
