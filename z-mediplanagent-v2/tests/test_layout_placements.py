"""Use one organization to try, revise and realize local interface decisions."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agents.layout import role
from core.authority import Permissions
from core.contracts import Work
from core.data import Denied
from core.engine import terminal_state, turn_tools, use_tool
from core.store import Journal
from core.validation import InvalidArguments, validate_call
from shared.spatial.verification import verify
from test_layout_engine import data
from test_layout_frontier import two_routes


def request(side, *, anchor=0, room=1):
    return dict(brief_version=1, topology_version=1,
                placements=[dict(anchor=anchor, room=room, side=side)])


class LocalDecisions(unittest.TestCase):
    def prepare(self, inputs):
        inputs["brief"]["project_version"] = inputs["topology"]["brief_version"] = 1
        self.inputs = inputs
        documents = dict(project=dict(layout_site=inputs["site"]), brief=inputs["brief"], topology=inputs["topology"])
        self.work = Work("Layout", "local", "核对入口及公共接面", role.reads, role.writes, documents,
                         dict(project=1, brief=1, topology=1, layout=0))

    def setUp(self):
        self.prepare(data())

    def call(self, args, *, publish=False):
        name = "solve_layout" if publish else "trial_layout"
        tools = {tool.name: tool for tool in role.tools}
        self.assertIn(name, tools)
        if publish:
            args = args | dict(rationale="结合到达方向调整共墙")
        validate_call(tools[name].schema, args)
        return tools[name].run(args, self.work)

    def test_same_approved_organization_realizes_opposite_contact_faces(self):
        before = deepcopy(self.inputs)
        ids = set()
        for side in ("x_min", "x_max"):
            args = request(side)
            trial = self.call(args)
            self.assertEqual(trial.publish, {})
            self.assertIsNone(trial.error)
            self.assertEqual(trial.output["status"], "feasible")
            self.assertEqual(trial.output["placements"], args["placements"])
            self.assertNotIn("candidates", trial.output)
            self.assertEqual(trial.output["deepest_placed"], 2)
            solved = self.call(args, publish=True)
            self.assertEqual(set(solved.publish), {"layout"})
            layout = solved.publish["layout"]
            self.assertEqual(layout["measurements"]["placements"], args["placements"])
            candidate, = layout["candidates"]
            self.assertEqual(verify(**self.inputs, candidate=candidate), candidate["receipt"])
            ids.add(candidate["id"])
            bounds = {r["id"]: r["bounds"] for r in candidate["geometry"]["rooms"]}
            a, b = bounds["a"], bounds["b"]
            self.assertEqual(a[0] if side == "x_min" else a[2], b[2] if side == "x_min" else b[0])
            length = round(1000 * (min(a[3], b[3]) - max(a[1], b[1])))
            self.assertGreater(length, 0)
            self.assertEqual(trial.output["contact_mm"], [length])
        self.assertEqual(len(ids), 2)
        self.assertEqual(self.inputs, before)

    def test_relocating_the_staff_interface_changes_real_walls_but_not_patient_access(self):
        inputs = two_routes(1)
        for room, length in zip(inputs["brief"]["rooms"], (5, 4, 3)):
            room.update(min_area=length**2, max_area=length**2, min_side=length)
        self.prepare(inputs)
        observations = []
        for side in ("x_min", "y_max"):
            args = request(side, anchor=1, room=2)
            args["placements"].extend(request("x_max")["placements"])
            trial = self.call(args)
            lengths = trial.output["contact_mm"]
            self.assertEqual(len(lengths), 2)
            layout = self.call(args, publish=True).publish["layout"]
            candidate, = layout["candidates"]
            self.assertEqual(verify(**inputs, candidate=candidate), candidate["receipt"])
            self.assertEqual(layout["measurements"]["journey_paths"],
                             {"visit0": ["p00", "c00"], "staff0": ["s00", "c00"]})
            openings = {r["kind"]: r for r in candidate["geometry"]["openings"]}
            self.assertEqual(openings["door"]["actors"], ["patient"])
            self.assertEqual(openings["controlled_door"]["actors"], ["staff"])
            bounds = {r["id"]: r["bounds"] for r in candidate["geometry"]["rooms"]}
            staff, clinic, waiting = (bounds[k] for k in ("s00", "c00", "p00"))
            self.assertEqual(waiting[2], clinic[0])
            dimension = 1 if side == "x_min" else 0
            self.assertEqual(staff[2] if side == "x_min" else staff[1], clinic[0] if side == "x_min" else clinic[3])
            staff_length = min(staff[dimension+2], clinic[dimension+2]) - max(staff[dimension], clinic[dimension])
            patient_length = min(waiting[3], clinic[3]) - max(waiting[1], clinic[1])
            self.assertEqual(lengths, [round(staff_length * 1000), round(patient_length * 1000)])
            observations.append((lengths, openings["controlled_door"]["segment"]))
        self.assertNotEqual(observations[0][0], observations[1][0])
        self.assertNotEqual(observations[0][1], observations[1][1])

    def test_bounded_trial_can_be_changed_without_rejecting_the_organization(self):
        for room in self.inputs["brief"]["rooms"]:
            room.update(min_side=4, min_area=16, max_area=16)
        self.inputs["site"]["buildable"] = [[15, 7], [20, 7], [20, 40], [15, 40], [15, 7]]
        failed = self.call(request("x_max"))
        self.assertEqual(failed.output["status"], "unknown")
        self.assertEqual(failed.output["deepest_placed"], 1)
        self.assertEqual(failed.output["contact_mm"], [])
        self.assertEqual(failed.publish, {})
        self.assertIsNone(terminal_state("Layout", "trial_layout", failed))
        attempted = self.call(request("x_max"), publish=True)
        self.assertEqual(attempted.error, "invalid_input")
        self.assertEqual(attempted.output["issues"], [dict(path="placements", code="geometry_input")])
        self.assertEqual(attempted.publish, {})
        self.assertIsNone(terminal_state("Layout", "solve_layout", attempted))
        changed = self.call(request("y_max"))
        self.assertEqual(changed.output["contact_mm"], [4000])
        adopted = self.call(request("y_max"), publish=True)
        self.assertEqual(adopted.output["status"], "feasible")
        plain = self.call(dict(brief_version=1, topology_version=1), publish=True)
        self.assertEqual(plain.output["status"], "feasible")
        self.assertNotIn("placements", plain.publish["layout"]["measurements"])

    def test_upstream_valid_witness_on_the_wrong_side_cannot_be_adopted(self):
        from unittest.mock import patch
        from core.contracts import Result

        layout = self.call(request("x_min"), publish=True).publish["layout"]
        solution = {k: layout[k] for k in ("status", "candidates", "conflicts", "measurements")}
        candidate, = solution["candidates"]
        self.assertEqual(verify(**self.inputs, candidate=candidate), candidate["receipt"])
        with patch("agents.layout.solve", return_value=Result(solution)):
            for publish in (False, True):
                wrong = self.call(request("x_max"), publish=publish)
                self.assertEqual(wrong.error, "verification_failed")
                self.assertEqual(wrong.publish, {})

    def test_constraints_and_current_versions_survive_trials(self):
        for key in ("brief", "topology"):
            stale = request("x_min") | {key + "_version": 2}
            result = self.call(stale)
            self.assertEqual(result.error, "stale_version")
            self.assertEqual(result.publish, {})
        link, = self.inputs["topology"]["links"]
        link.update(kind="window", actors=[])
        result = self.call(request("x_min"))
        self.assertEqual(result.output["status"], "infeasible")
        self.assertEqual(result.output["contact_mm"], [])
        self.assertEqual(result.publish, {})
        self.assertIsNone(terminal_state("Layout", "trial_layout", result))
        link.update(kind="indirect")
        for publish in (True, False):
            result = self.call(request("x_max"), publish=publish)
            self.assertEqual(result.error, "invalid_input")
            self.assertEqual(result.output["issues"], [dict(path="placements[0]", code="invalid_pair")])
            self.assertEqual(result.publish, {})

    def test_only_existing_distinct_pairs_and_enumerated_sides_are_accepted(self):
        repeated = request("x_min")
        repeated["placements"].extend(request("x_max", anchor=1, room=0)["placements"])
        for args, code in [(request("x_min", room=2), "invalid_pair"), (request("x_min", room=0), "invalid_pair"),
                           (repeated, "duplicate")]:
            for publish in (True, False):
                result = self.call(args, publish=publish)
                self.assertEqual(result.error, "invalid_input")
                self.assertEqual(result.output["issues"][0]["code"], code)
                self.assertEqual(result.publish, {})
        for args in [request("east"), request("x_max", room=True), request("x_min", anchor=-1),
                     request("x_min") | dict(links=[]), request("x_min") | dict(placements=[]),
                     request("x_min") | dict(method="auto")]:
            with self.assertRaises(InvalidArguments):
                self.call(args)

    def test_native_trial_needs_a_grant_and_live_topology_and_cannot_replace_a_layout(self):
        temp = TemporaryDirectory(dir=Path(__file__).resolve().parent, prefix="test_agents_")
        self.addCleanup(temp.cleanup)
        journal = Journal(Path(temp.name) / "local.sqlite")
        session = journal.begin("isolated", "unit", "run", 0, {"project": self.work.data["project"]}, 1)
        self.addCleanup(session.close)
        grant = Permissions({"Layout": ("trial_layout", "solve_layout")}, False)
        old = Permissions({"Layout": ("solve_layout",)}, False)

        def offered():
            snapshot = session.snapshot(role.reads, role.writes)
            context = dict(data=snapshot.data, versions=snapshot.versions)
            return {item["function"]["name"] for item in turn_tools(role, grant, context=context)}

        def execute(tool, args, permissions=grant):
            turn = session.snapshot(role.reads, role.writes)
            return use_tool(session, permissions, role, tool, args, turn, "geometry", "核对接面", session.status)

        session.publish(session.snapshot(("project",), ("brief",)), {"brief": self.inputs["brief"]})
        self.assertEqual(offered(), set())
        session.publish(session.snapshot(("project", "brief"), ("topology",)), {"topology": self.inputs["topology"]})
        self.assertEqual(offered(), {"trial_layout", "solve_layout"})
        with self.assertRaisesRegex(Denied, "tool_denied"):
            execute("trial_layout", request("x_max"), old)
        trial = execute("trial_layout", request("x_max"))
        self.assertEqual(trial["published"], {})
        self.assertNotIn("layout", session.status()["versions"])
        approved = execute("solve_layout", request("x_max") | dict(rationale="既定接面"))
        self.assertEqual(approved["published"], {"layout": 1})
        initial = session.snapshot(("layout",), ()).data
        alternate = execute("trial_layout", request("x_min"))
        self.assertEqual(alternate["published"], {})
        self.assertEqual(session.snapshot(("layout",), ()).data, initial)
        self.assertEqual(session.status()["attempts"], 0)
