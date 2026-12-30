"""Local business transactions only. No provider, grants, generated replies or delivery."""
from copy import deepcopy
from pathlib import Path
import json
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
import unittest

from app.commission import parse
from app.launch import assemble
from core.authority import Permissions
from core.data import Denied, decode, encode, fingerprint
from core.engine import use_tool
from core.disclosure import policies
from core.store import Journal
from core.validation import InvalidArguments
from agents.layout.solver import solve
from shared.geometry import verify, conflict_summary
from test_agents_program import program
from test_app_original import EXAMPLE, PROJECT
from test_tools_medigraph import semantics


def organization():
    return dict(brief_version=1, predictions_version=1,
                reviews=[dict(a="l", b="r", decision="accept", reason="患者进入诊室")],
                strategy="候诊联系接诊，后勤限医护",
                entrances=[dict(id="south", room="l", actors=["patient"]),
                           dict(id="north", room="r", actors=["staff"])],
                links=[dict(a="l", b="r", kind="door", actors=["patient"], reason="接诊")])


def legacy_topology(args, source, versions):
    predictions = source["predictions"]
    return dict(args, project_version=versions["project"], brief_digest=predictions["brief_digest"],
                method=predictions["method"])


def seed_legacy_topology(session, args):
    """Start downstream tests with a previously published, unchecked organization."""
    view = session.snapshot(("project", "brief", "predictions"), ("topology",))
    session.publish(view, {"topology": legacy_topology(args, view.data, view.versions)})


class CommissionReadback(unittest.TestCase):
    def test_all_roles_receive_only_the_approved_five_specialties_project(self):
        original = decode(EXAMPLE.read_bytes())
        self.assertEqual(fingerprint(original), PROJECT)
        expected = encode(original["project"])
        project = parse(original)
        roles, _, _ = assemble()
        self.assertEqual(set(roles), {"Lead", "Analyst", "Topology", "Layout"})
        access = Permissions({name: ("read_commission",) for name in roles}, False)
        with TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_agents_") as directory:
            journal = Journal(Path(directory) / "commission.sqlite")
            with closing(journal.begin("original", "one", "run", 0, {"project": project}, 1)) as session:
                for name, role in roles.items():
                    with self.subTest(role=name):
                        turn = session.snapshot(role.reads, role.writes)
                        result = use_tool(session, access, role, "read_commission", {}, turn,
                                          "original", project["commission"], session.status)
                        self.assertIsNone(result["error"])
                        self.assertEqual(result["published"], {})
                        output = result["output"]
                        self.assertEqual(encode(output["project"]), expected)
                        self.assertEqual(output["versions"]["project"], 1)
                        self.assertIsNone(output["revision"])
                self.assertEqual(session.status(), {"revision": 1, "attempts": 0, "versions": {"project": 1}})


class BusinessTools(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.roles, catalog, prompts = assemble()
        self.assertEqual(set(prompts), {"Lead", "Analyst", "Topology", "Layout"})
        self.access = Permissions(catalog, False)
        self.prompts = prompts
        temp = TemporaryDirectory(dir=root / "tests", prefix="test_agents_")
        self.addCleanup(temp.cleanup)
        self.db = Journal(Path(temp.name) / "business.sqlite")
        self.source = json.loads((root / "examples/commission.json").read_bytes())
        # This geometry fixture varies the second use. Only reception is mandatory.
        self.source["project"]["commission"] = "应提供接诊。"
        self.session = self.db.begin("unit", "one", "run", 0, self.source, 1)
        self.args = program() | {"project_version": 1}
        self.trip = dict(draft_version=1, journeys=[dict(id="v", actor="patient", stops=["l", "r"])])
        self.prediction = dict(brief_version=1, method="Frequency", spaces=semantics())

    def call(self, name, tool, args, *, prior=None):
        role = self.roles[name]
        turn = prior or self.session.snapshot(role.reads, role.writes)
        return use_tool(self.session, self.access, role, tool, args, turn,
                        "business", "离线核验", self.session.status)

    def save(self, name, tool, args, key, version=1):
        result = self.call(name, tool, args)
        self.assertEqual(result["published"], {key: version}, result)

    def brief(self):
        self.save("Analyst", "audit_program", self.args, "draft")
        self.save("Analyst", "publish_brief", self.trip, "brief")

    def predict(self):
        self.brief()
        self.save("Topology", "predict_access", self.prediction, "predictions")

    def test_read_filter_and_permissions_expire(self):
        self.brief()
        info = self.call("Topology", "read_commission", {})["output"]
        self.assertEqual(info["project"], self.source["project"])
        self.assertNotIn("brief", info["versions"])
        self.assertNotIn("draft", info["versions"])
        prior = self.session.snapshot(self.roles["Topology"].reads, self.roles["Topology"].writes)
        self.session.close()
        self.session = self.db.begin("unit", "two", "resume", 3, self.source, 1)
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.call("Topology", "predict_access", self.prediction, prior=prior)
        self.access = Permissions({"Topology": ("read_commission",)}, False)
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call("Topology", "predict_access", self.prediction)

    def test_changed_program_requires_fresh_room_semantics(self):
        self.predict()
        read = dict(brief_version=1, predictions_version=1)
        prior = self.call("Topology", "read_predictions", read)["output"]
        self.args["rooms"][1].update(id="c", name="通道", function="公共通行")
        self.trip["journeys"][0]["stops"][0] = "c"
        self.save("Analyst", "audit_program", dict(project_version=1, draft_version=1,
                  replace_ids=["l"], rooms=self.args["rooms"][1:]), "draft", 2)
        self.save("Analyst", "publish_brief", self.trip | {"draft_version": 2}, "brief", 2)
        self.assertNotIn("predictions", self.session.snapshot(("predictions",), ()).data)
        new = self.prediction | {"brief_version": 2}
        self.assertEqual(self.call("Topology", "predict_access", new)["error"], "space_mismatch")
        new["spaces"][1].update(id="c", type="corridor", functional_zone="Z14")
        self.save("Topology", "predict_access", new, "predictions", 2)
        self.assertEqual(self.call("Topology", "read_predictions", read)["error"], "stale_version")
        current = self.call("Topology", "read_predictions",
                            dict(brief_version=2, predictions_version=2))["output"]
        self.assertNotEqual(current["brief_digest"], prior["brief_digest"])
        first, second = prior["candidates"][0], current["candidates"][0]
        self.assertEqual((first["a"], first["b"]), ("r", "l"))
        self.assertEqual((second["a"], second["b"]), ("r", "c"))
        self.assertNotEqual(first["score"], second["score"])
        self.assertEqual(self.session.provenance("predictions")["dependencies"]["brief"], 2)

    def test_missing_prediction_prevents_publication_until_it_is_supplied(self):
        self.brief()
        before = self.session.status()
        failure = self.call("Topology", "publish_topology", organization())
        self.assertEqual(failure["error"], "missing_dependency")
        self.assertEqual(failure["output"]["key"], "predictions")
        self.assertFalse(failure["published"])
        self.assertEqual(self.session.status(), before)
        self.save("Topology", "predict_access", self.prediction, "predictions")
        self.save("Topology", "publish_topology", organization(), "topology")

    def test_unavailable_model_blocks_without_fallback(self):
        from unittest.mock import patch
        from shared import medigraph
        self.brief()
        prior = self.session.snapshot(("brief",), ("selection",))
        with patch.object(medigraph, "REPOSITORY", self.db.path.parent):
            result = self.call("Topology", "predict_access", self.prediction | {"method": "MLP"})
        self.assertEqual(result["error"], "model_unavailable")
        self.assertFalse(result["published"])
        documents = self.assert_sealed("blocked", prior)
        self.assertNotIn("topology", documents)
        self.assertNotIn("predictions", documents)

    def test_default_mlp_flows_through_topology_and_layout(self):
        self.brief()
        self.save("Topology", "predict_access", dict(brief_version=1, spaces=semantics()), "predictions")
        pred = self.session.snapshot(("predictions",), ()).data["predictions"]
        self.assertEqual(pred["method"], "MLP")
        self.assertNotIn("actors", pred["candidates"][0])
        self.save("Topology", "publish_topology", organization(), "topology")
        visible = self.session.snapshot(("topology",), ()).data["topology"]
        self.assertEqual(visible["method"], "MLP")
        self.save("Layout", "solve_layout", dict(brief_version=1, topology_version=1,
                 rationale="复核已评议关系"), "layout")
        layout = self.session.snapshot(("layout",), ()).data["layout"]
        self.assertEqual(layout["status"], "feasible")

    def test_stale_prediction_not_readable_after_reissue(self):
        self.predict()
        repeated = self.call("Analyst", "audit_program", self.args)
        self.assertEqual(repeated["published"], {})
        self.assertIn("predictions", self.session.snapshot(("predictions",), ()).data)
        self.save("Analyst", "audit_program", dict(project_version=1, draft_version=1, replace_ids=["r"],
                  rooms=[self.args["rooms"][0] | {"min_area": 15}]), "draft", 2)
        self.save("Analyst", "publish_brief", self.trip | {"draft_version": 2}, "brief", 2)
        failure = self.call("Topology", "read_predictions", dict(brief_version=2, predictions_version=1))
        self.assertEqual(failure["error"], "missing_dependency")
        self.assertNotIn("candidates", failure["output"])
        self.assertFalse(failure["published"])
        self.assertNotIn("terminal", self.session.status())
        self.save("Topology", "predict_access", self.prediction | {"brief_version": 2}, "predictions", 2)

    def test_corrected_input_preserves_task_until_success(self):
        invalid = deepcopy(self.args)
        del invalid["basis"]["departments"][0]["hours"]
        before = self.session.status()
        with self.assertRaises(InvalidArguments) as error:
            self.call("Analyst", "audit_program", invalid)
        self.assertIn({"path": "basis.departments[0].hours", "kind": "required"}, error.exception.issues)
        self.assertEqual(self.session.status(), before)
        self.save("Analyst", "audit_program", self.args, "draft")
        self.assertNotIn("terminal", self.session.status())

    def test_unrelated_revision_cannot_turn_identical_program_into_a_new_version(self):
        self.predict()
        change = dict(target="Topology", source="predictions", source_version=1, reason="核对语义",
                      affected=["r"])
        self.save("Lead", "request_revision", change, "revision")
        before = self.session.status()
        replay = self.call("Analyst", "audit_program", self.args)
        self.assertEqual(replay["published"], {})
        self.assertEqual(self.session.status(), before)
        visible = self.session.snapshot(("brief", "predictions", "revision"), ()).data
        self.assertEqual(set(visible), {"brief", "predictions", "revision"})

    def test_revision_is_history_not_a_cycle(self):
        self.predict()
        self.save("Topology", "publish_topology", organization(), "topology")
        specialists = ("Analyst", "Topology", "Layout")
        for name in specialists:
            before = self.call(name, "read_commission", {})["output"]
            self.assertEqual(before["versions"]["revision"], 0)
            self.assertIsNone(before["revision"])
        role = self.roles["Analyst"]
        previous = self.session.snapshot(role.reads, role.writes)
        change = dict(target="Analyst", source="topology", source_version=1, reason="复核日量",
                      affected=["r"])
        self.save("Lead", "request_revision", change, "revision")
        for name in specialists:
            after = self.call(name, "read_commission", {})["output"]
            self.assertEqual(after["versions"]["revision"], 1)
            self.assertEqual({k: after["revision"][k] for k in change}, change)
            with self.assertRaisesRegex(Denied, "tool_denied"):
                self.call(name, "read_commission", {})
        with self.assertRaisesRegex(Denied, "stale_turn"):
            self.call("Analyst", "audit_program", self.args, prior=previous)
        self.args["basis"]["daily"] = 45
        self.args["basis"]["departments"][0]["daily"] = 45
        self.save("Analyst", "audit_program", dict(project_version=1, draft_version=1,
                  basis=self.args["basis"]), "draft", 2)
        self.assertEqual(self.session.provenance("draft")["history"]["revision"], 1)
        self.assertEqual(self.session.snapshot(("brief", "predictions", "topology"), ()).data, {})
        self.save("Analyst", "publish_brief", self.trip | {"draft_version": 2}, "brief", 2)
        self.assertEqual(self.call("Topology", "predict_access", self.prediction)["error"], "stale_version")
        self.save("Topology", "predict_access", self.prediction | {"brief_version": 2}, "predictions", 2)
        self.assertFalse(self.call("Topology", "publish_topology", organization())["published"])
        updated = organization() | {"brief_version": 2, "predictions_version": 2}
        self.save("Topology", "publish_topology", updated, "topology", 2)
        self.assertEqual(self.session.provenance("topology")["dependencies"]["predictions"], 2)
        self.assertEqual(self.session.snapshot(("topology",), ()).data["topology"]["links"],
                         updated["links"])
        self.assertEqual(self.session.status()["attempts"], 0)

    def solve(self):
        self.predict()
        self.save("Topology", "publish_topology", organization(), "topology")
        solve = dict(brief_version=1, topology_version=1, rationale="核对两处接驳及诊室门")
        solved = self.call("Layout", "solve_layout", solve)
        self.assertEqual(solved["published"], {"layout": 1})
        layout = self.session.snapshot(("layout",), ()).data["layout"]
        self.assertEqual(layout["status"], "feasible", layout)
        candidate = layout["candidates"][0]
        return solved, layout, candidate

    def readback(self):
        with closing(sqlite3.connect(self.db.path.as_uri() + "?mode=ro", uri=True)) as db:
            revision, terminal, documents = db.execute(
                "SELECT revision, terminal, documents FROM jobs WHERE job=?", (self.session.job,)
            ).fetchone()
            attempts, = db.execute("SELECT COUNT(*) FROM debits WHERE job=?", (self.session.job,)).fetchone()
        return revision, terminal, attempts, json.loads(documents)

    def assert_sealed(self, terminal, previous):
        before = self.readback()
        revision, actual, attempts, documents = before
        self.assertEqual(actual, terminal)
        self.assertEqual(attempts, 0)
        receipt = self.db.read_terminal(self.session.job)
        self.assertEqual(receipt["job_id"], self.session.job)
        self.assertEqual(receipt["terminal"], terminal)
        self.assertEqual(receipt["revision"], revision)
        self.assertEqual(receipt["versions"], {key: row[0] for key, row in documents.items()})
        self.assertEqual(receipt["attempts"], attempts)
        self.assertRegex(receipt["receipt_id"], "^[a-f0-9]{64}$")
        if terminal == "selected":
            self.assertEqual(receipt["slot"], 0)
        else:
            self.assertIsNone(receipt["slot"])
            with self.assertRaisesRegex(Denied, "not_selected"):
                self.db.read_selection(receipt["receipt_id"], None)
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.publish(previous, {"selection": {"status": "withdrawn"}})
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.session.reserve("Lead", "delegate", "late")
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.call("Lead", "request_revision", dict(target="Layout", source="layout",
                      source_version=1, reason="复核跨度", affected=["r"]))
        self.session.close()
        with self.assertRaisesRegex(Denied, "task_finished"):
            Journal(self.db.path).begin(self.session.job, "readback", "resume", revision, self.source, 1)
        reopened = Journal(self.db.path)
        self.assertEqual(reopened.read_terminal(self.session.job), receipt)
        self.assertEqual(self.readback(), before)
        return documents

    def test_layout_summary_only(self):
        solved, layout, candidate = self.solve()
        summary = solved["output"]
        self.assertEqual(set(summary), {"project_version", "brief_version", "topology_version",
                                       "status", "blocked", "candidates", "conflicts"})
        self.assertEqual(summary, layout["summary"])
        self.assertIn("geometry", candidate)
        self.assertIn("measurements", layout)
        self.assertEqual(summary["candidates"], [dict(candidate_id=candidate["id"],
                          checks=candidate["receipt"]["checks"], pending=candidate["receipt"]["pending"])])
        self.assertNotIn("receipt", json.dumps(summary))
        self.assertNotIn("geometry", json.dumps(summary))
        policy = policies(self.roles, self.prompts, self.access, self.source["project"])
        self.assertEqual(policy["Lead"].document("layout", layout), summary)
        visible = policy["Layout"].receipt({"name": "solve_layout", "result": solved})
        self.assertEqual(visible["summary"], summary)
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            policy["Lead"].document("layout", layout | {"summary": layout})

    def test_engine_errors_are_reduced_to_known_categories(self):
        _, _, candidate = self.solve()
        data = self.session.snapshot(("project", "brief", "topology"), ()).data
        problem = dict(site=data["project"]["layout_site"], brief=data["brief"], topology=data["topology"])
        for section in ("site", "topology"):
            problem[section]["entrances"][0]["id"] = "D:/private-location/path"
        problem["topology"]["entrances"][0]["unexpected"] = True
        local = solve(problem)
        self.assertEqual(local.output["status"], "unknown")
        conflict = local.output["conflicts"][0]
        self.assertIn("private-location", conflict["code"])
        self.assertEqual(conflict_summary(conflict), {"owner": "Layout", "code": "geometry_input"})
        rejected = verify(problem, candidate)
        self.assertEqual(rejected.error, "verification_failed")
        self.assertEqual(rejected.output, {"owner": "Layout", "blocked": True})

    def test_real_geometry_and_review(self):
        _, _, candidate = self.solve()
        args = dict(layout_version=1, candidate_id=candidate["id"])
        review = self.call("Lead", "inspect_candidate", args)
        self.assertEqual(review["output"], {**args, "checks": candidate["receipt"]["checks"],
                                            "pending": candidate["receipt"]["pending"]})
        self.assertTrue(review["output"]["pending"])
        select = args | dict(reason="离线复核", pending=[])
        self.assertFalse(self.call("Lead", "select_candidate", select)["published"])
        wrong = self.call("Lead", "inspect_candidate", args | {"candidate_id": "wrong"})
        self.assertEqual(wrong["error"], "candidate_mismatch")
        old = self.call("Lead", "inspect_candidate", args | {"layout_version": 2})
        self.assertEqual(old["error"], "stale_version")
        view = self.session.snapshot(("project", "brief", "topology"), ()).data
        problem = dict(site=view["project"]["layout_site"], brief=view["brief"], topology=view["topology"])
        for defect in ("pending", "geometry", "missing", "failed", "wrong", "absent"):
            damaged = deepcopy(candidate)
            receipt = damaged["receipt"]
            if defect == "pending":
                receipt["pending"].pop()
            elif defect == "geometry":
                damaged["geometry"]["rooms"][0]["bounds"][0] += .5
            elif defect == "missing":
                receipt["checks"].pop("column_grid")
            elif defect == "failed":
                receipt["checks"]["journeys"] = False
            elif defect == "wrong":
                receipt["candidate_id"] = "wrong"
            else:
                del damaged["receipt"]
            rejected = verify(problem, damaged)
            self.assertEqual(rejected.error, "verification_failed", defect)
            self.assertEqual(set(rejected.output), {"owner", "blocked"})
        self.assertIsNone(verify(problem, candidate).error)
        changed = deepcopy(problem)
        changed["brief"]["draft_version"] += 1
        self.assertEqual(verify(changed, candidate).error, "verification_failed")
        pending = candidate["receipt"]["pending"]
        self.assertFalse(self.call("Lead", "select_candidate", select | {
            "pending": list(reversed(pending))})["published"])
        self.assertNotIn("terminal", self.session.status())

    def test_selected_is_read_only_and_not_completed(self):
        _, _, candidate = self.solve()
        pending = candidate["receipt"]["pending"]
        prior = self.session.snapshot(("layout",), ("selection",))
        select = dict(layout_version=1, candidate_id=candidate["id"], pending=pending, reason="离线复核")
        result = self.call("Lead", "select_candidate", select)
        self.assertEqual(result["published"], {"selection": 1})
        self.assertEqual(result["output"]["terminal"], "selected")
        self.assertNotIn("receipt", result["output"])
        docs = self.assert_sealed("selected", prior)
        evidence = self.db.read_terminal(self.session.job)
        readback = self.db.read_selection(evidence["receipt_id"], None)
        self.assertEqual(readback["candidate"], candidate)
        self.assertEqual(readback["selection"], docs["selection"][1])
        selected = readback["selection"]
        self.assertEqual(selected["receipt"], candidate["receipt"])
        self.assertEqual(selected["pending"], pending)
        self.assertEqual(selected["status"], "pending_review")
        self.assertIs(selected["completed"], False)
        source = dict(site=docs["project"][1]["layout_site"], brief=docs["brief"][1],
                      topology=docs["topology"][1])
        self.assertEqual(verify(source, docs["layout"][1]["candidates"][0]).output, selected["receipt"])

    def test_return_is_terminal_and_has_no_selected_receipt(self):
        _, _, candidate = self.solve()
        prior = self.session.snapshot(("layout",), ("selection",))
        args = dict(layout_version=1, candidate_id=candidate["id"], reason="需重新评议通行",
                    target="Topology", affected=["r"])
        result = self.call("Lead", "return_for_revision", args)
        self.assertEqual(result["output"]["terminal"], "returned")
        self.assertEqual(result["published"], {"selection": 1})
        selection = self.assert_sealed("returned", prior)["selection"][1]
        self.assertEqual(selection["status"], "returned")
        self.assertNotIn("receipt", selection)
        self.assertFalse(selection["completed"])

    def test_blocked_is_terminal_and_has_no_selected_receipt(self):
        prior = self.session.snapshot(("project",), ("selection",))
        result = self.call("Lead", "report_blocked", dict(reason="缺少诊疗依据"))
        self.assertEqual(result["output"]["terminal"], "blocked")
        self.assertTrue(result["output"]["blocked"])
        self.assertEqual(result["published"], {"selection": 1})
        selection = self.assert_sealed("blocked", prior)["selection"][1]
        self.assertEqual(selection["status"], "blocked")
        self.assertNotIn("receipt", selection)
        self.assertFalse(selection["completed"])

    def test_intermediate_revision_cannot_replace_candidate_return(self):
        self.solve()
        result = self.call("Lead", "request_revision", dict(target="Layout", source="layout",
                           source_version=1, reason="复核跨度", affected=["r"]))
        self.assertEqual(result["error"], "candidate_requires_return")
        self.assertFalse(result["published"])

    def test_submillimetre_site_is_preserved_through_solve_and_verification(self):
        self.session.close()
        self.source["project"]["layout_site"]["buildable"][0][0] = 5.0001
        original = deepcopy(parse(self.source)["layout_site"])
        self.session = self.db.begin("fine", "fine1", "run", 0, self.source, 1)
        solved, layout, candidate = self.solve()
        self.assertEqual(solved["output"]["status"], "feasible")
        self.assertFalse(solved["output"]["blocked"])
        data = self.session.snapshot(("project", "brief", "topology"), ()).data
        self.assertEqual(encode(data["project"]["layout_site"]), encode(original))
        # Moving only the lower left corner removes a triangle of 0.0001 m by 37 m.
        self.assertEqual(layout["measurements"]["buildable_area"], 49 * 37 - 0.0001 * 37 / 2)
        self.assertIs(candidate["receipt"]["checks"]["site_boundary"], True)
        problem = dict(site=original, brief=data["brief"], topology=data["topology"])
        self.assertEqual(verify(problem, candidate).output, candidate["receipt"])
        rounded = deepcopy(original)
        rounded["buildable"][0][0] = 5
        self.assertEqual(verify(problem | {"site": rounded}, candidate).error, "verification_failed")

    def test_unknown_cannot_be_selected(self):
        self.session.close()
        self.source["project"]["layout_site"]["column_grid"] = {"max_span": 1.0}
        parse(self.source)
        self.session = self.db.begin("span", "span1", "run", 0, self.source, 1)
        self.predict()
        self.save("Topology", "publish_topology", organization(), "topology")
        args = dict(brief_version=1, topology_version=1, rationale="检查柱跨与门洞冲突")
        result = self.call("Layout", "solve_layout", args)["output"]
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(result["blocked"])
        self.assertFalse(result["candidates"])
        self.assertEqual(result["conflicts"], [{"owner": "Layout", "code": "span_opening_conflict"}])
        documents = self.readback()[3]
        self.assertNotIn("selection", documents)
        conflict = documents["layout"][1]["conflicts"][0]
        self.assertEqual(conflict["max_span"], 1.0)
        self.assertLess(conflict["max_span"], conflict["prototype_door_width"] + conflict["column_size"])
        terminal = self.db.read_terminal(self.session.job)
        self.assertEqual(terminal["terminal"], "blocked")
        self.assertIsNone(terminal["slot"])
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.call("Lead", "select_candidate",
                      dict(layout_version=1, candidate_id="none", reason="核验", pending=[]))
        self.assertEqual(self.db.read_terminal(self.session.job), terminal)

    def test_infeasible_returns_the_actual_conflict(self):
        self.args["rooms"][0].update(min_area=2000, max_area=2100)
        self.predict()
        denied = self.call("Topology", "publish_topology", organization())
        self.assertFalse(denied["published"])
        proof = denied["output"]["precheck"]
        self.assertEqual(proof["measurements"], dict(minimum_area=2020, buildable_area=1813))
        seed_legacy_topology(self.session, organization())
        args = dict(brief_version=1, topology_version=1, rationale="核算可建范围")
        result = self.call("Layout", "solve_layout", args)["output"]
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["conflicts"][0]["owner"], "Analyst")
        conflict = self.readback()[3]["layout"][1]["conflicts"][0]
        self.assertEqual(conflict, proof["conflict"])
        self.assertIn("r", conflict["rooms"])
        self.assertEqual(set(result["conflicts"][0]), {"owner", "code"})
        with self.assertRaisesRegex(Denied, "task_finished"):
            self.call("Lead", "inspect_candidate", dict(layout_version=1, candidate_id="none"))

    def test_no_access_by_implication(self):
        self.predict()
        for change in (dict(kind="window"), dict(actors=["staff"]), dict(a="unknown")):
            args = organization()
            args["links"][0].update(change)
            self.assertFalse(self.call("Topology", "publish_topology", args)["published"])
        self.assertFalse(self.call("Layout", "solve_layout", dict(
            brief_version=1, topology_version=1, rationale="核对"))["published"])

    def test_failed_replacement_keeps_the_current_candidate_and_dependencies(self):
        _, _, candidate = self.solve()
        prior = self.readback()
        args = organization()
        args["links"].append(dict(args["links"][0], kind="indirect"))
        rejected = self.call("Topology", "publish_topology", args)
        self.assertEqual(rejected["error"], "invalid_organization")
        self.assertFalse(rejected["published"])
        self.assertEqual(self.readback(), prior)
        inspected = self.call("Lead", "inspect_candidate", dict(layout_version=1, candidate_id=candidate["id"]))
        self.assertIsNone(inspected["error"])
        self.assertEqual(inspected["output"]["checks"], candidate["receipt"]["checks"])
