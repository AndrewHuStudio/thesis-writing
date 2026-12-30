"""Offline protocol, real tools. Track a proposal through the selected geometry."""
from dataclasses import replace

from core.authority import design_review
from core.budget import PauseRequested
from core.dialogue import REPLY_GOALS
from core.store import Journal
from shared.spatial.verification import verify
from test_core_feedback import capacity
from test_core_resume import ProtocolCase, call
from test_layout_frontier import two_routes
from test_tools_medigraph import semantics


class SelectedContacts(ProtocolCase):
    def test_negotiated_access_survives_precheck_search_and_selection(self):
        task = two_routes(2)
        site = task["site"]
        site["redline"] = [[0, 0], [175, 0], [180, 5], [180, 60], [5, 60], [0, 55], [0, 0]]
        site["buildable"] = [[3, 3], [173, 3], [177, 7], [177, 57], [7, 57], [3, 53], [3, 3]]
        self.goal = "门诊应提供接诊、等候。"
        self.project = dict(commission=self.goal, layout_site=site)
        self.grant = replace(design_review(self.catalog)[1], autonomous=True)
        program = capacity(2)
        program["rooms"] = task["brief"]["rooms"]
        spec = []
        clinician, public = semantics()
        office = dict(clinician, type="office")
        for row in program["rooms"]:
            use, semantic = {"consult": ("接诊", clinician), "waiting": ("等候", public),
                             "work": ("医护", office)}[row["function"]]
            row.update(name=use, function=use, department="诊疗", positions=int(use == "接诊"))
            spec.append(dict(semantic, id=row["id"]))
        proposal = dict(project_version=1, brief_version=1, topic="door", room_indices=[1, 2])
        org = dict(task["topology"], brief_version=1, predictions_version=1, strategy="分主体复核",
                   reviews=[dict(a="c00", b="s00", decision="accept", reason="授权医护通行")])
        with self.assertRaisesRegex(PauseRequested, "limit_reached"):
            self.run_round(12, [self.delegate()], [call("audit_program", **program)],
                           [call("publish_brief", draft_version=1, journeys=task["brief"]["journeys"])],
                           [self.delegate("Topology")],
                           [call("discuss", to="Layout", kind="propose", option="controlled_door",
                                 basis="access", **proposal)],
                           [call("delegate", role="Layout", goal=REPLY_GOALS["Layout"])],
                           [call("discuss", to="Topology", kind="agree", reply_to=5, **proposal)],
                           [self.delegate("Topology")],
                           [call("predict_access", brief_version=1, method="Frequency", spaces=spec)],
                           [call("publish_topology", **org)], [self.delegate("Layout")],
                           [call("solve_layout", brief_version=1, topology_version=1, rationale="核对两类行程")])
        self.assertNotIn("select_candidate", self.inputs[7][2])
        for index in (0, 3, 7, 10):
            self.assertFalse({"inspect_candidate", "select_candidate", "return_for_revision"}
                             & set(self.inputs[index][2]))
        self.assertEqual(self.inputs[8][1]["discussion"][-1]["reply_to"], 5)
        self.assertEqual(self.inputs[11][1]["data"]["topology"]["links"], org["links"])
        db = Journal(self.path)
        usage = db.usage("job")
        self.assertFalse(usage["coordination"]["awaiting_implementation"])
        self.assertFalse(usage["monitor"]["interruptions"])
        session = db.begin("job", "inspect", "resume", self.revision, {"project": self.project}, None,
                           permissions=self.grant)
        try:
            layout = session.snapshot(("layout",), ()).data["layout"]
            candidate, = layout["summary"]["candidates"]
        finally:
            session.close()
        choice = dict(layout_version=1, candidate_id=candidate["candidate_id"])
        self.run_round(None, [call("inspect_candidate", **choice)],
                       [call("select_candidate", **choice, pending=candidate["pending"], reason="按权限复核")])
        self.assertEqual(self.inputs[12][1]["data"]["layout"]["candidates"], [candidate])
        self.assertTrue({"inspect_candidate", "select_candidate", "return_for_revision"}
                        <= set(self.inputs[12][2]))
        self.assertNotIn("geometry", self.inputs[12][1]["data"]["layout"])
        selected = db.read_selection(db.read_terminal("job")["receipt_id"], None)
        proof = verify(candidate=selected["candidate"], site=site, brief=selected["brief"],
                       topology=selected["topology"])
        self.assertEqual(proof, selected["selection"]["receipt"])
        opening, = [o for o in selected["candidate"]["geometry"]["openings"]
                    if {o["a"], o["b"]} == {"c00", "s00"}]
        self.assertEqual((opening["kind"], opening["actors"]), ("controlled_door", ["staff"]))
        self.assertEqual(len(layout["measurements"]["journey_paths"]), 4)
        self.assertFalse(selected["selection"]["completed"])
