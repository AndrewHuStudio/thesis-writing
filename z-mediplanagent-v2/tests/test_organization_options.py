"""Topology compares unpublished, versioned organizations. Publication still requires prediction review."""
from copy import deepcopy
from dataclasses import replace

from core.authority import design_review
from core.data import Denied
from core.disclosure import policies
from core.engine import catalog
from test_agents_commission import NativeTurns
from test_agents_integration import organization
from test_core_feedback import capacity, trip
from test_core_outbound import specimen
from test_tools_medigraph import semantics


class Options(NativeTurns):
    def prepare(self):
        self.start(specimen())
        self.access = design_review(catalog(self.roles))[1]
        self.wires = policies(self.roles, self.prompts, self.access, self.project, reads=self.session.reads)
        self.parent = self.current(self.parent)
        analyst = self.child("Analyst")
        program = capacity(2)
        rooms = program["rooms"]
        rooms[0].update(group="诊疗")
        rooms[1].update(group="候诊")
        rooms.append(dict(rooms[1], id="p", name="公共交通", function="公共交通", group="共享交通"))
        self.call(analyst, "audit_program", program)
        self.call(self.current(analyst), "publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        return self.child("Topology")

    def alternatives(self):
        base = organization()
        door = base["links"][0]
        branch = door | dict(a="l", b="p", reason="不应外发这个说明")
        one = dict(links=[branch, door], entrances=base["entrances"],
                   waiting_services=[dict(room="l", serves=["r"])])
        two = one | dict(links=[branch, door | dict(a="p")])
        broken = two | dict(journey_routes=[dict(journey="visit", avoid=["p"])])
        duplicate = one | dict(links=[door | dict(a="r", b="l"), branch | {"reason": "同图改名"}])
        return [one, two, broken, duplicate]

    def test_different_routes_compared_without_publishing_or_leaking_and_then_frozen(self):
        topo = self.prepare()
        tools = self.visible(topo)[1]
        self.assertIn("compare_organizations", tools)
        self.assertNotIn("publish_topology", tools)
        before = self.session.status()
        args = dict(brief_version=1, options=self.alternatives())
        record = self.call(topo, "compare_organizations", args)
        self.assertEqual(record["result"]["published"], {})
        self.assertEqual(before, self.session.status())
        current = self.current(topo, record)
        context, _ = self.visible(current)
        receipt, = context["receipts"]
        first, second, rejected, duplicate = receipt["comparison"]
        self.assertNotIn("不应外发", str(receipt))
        self.assertEqual(first["status"], "necessary_checks_passed")
        self.assertEqual((first["journey_doors"], second["journey_doors"]), (1, 2))
        self.assertEqual((first["waiting_doors"], second["waiting_doors"]), (1, 2))
        self.assertEqual(rejected, dict(status="rejected", code="journey_avoidance"))
        self.assertEqual(duplicate["same_as"], 0)
        self.assertNotIn("topology", context["data"])
        forged = deepcopy(record)
        forged["result"]["output"]["comparison"][0]["journey_doors"] = 99
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            self.raw(self.current(topo, forged))
        spaces = semantics()
        spaces.append(dict(spaces[1], id="p"))
        self.call(current, "predict_access", dict(brief_version=1, method="Frequency", spaces=spaces))
        current = self.current(current)
        self.assertIn("publish_topology", self.visible(current)[1])
        selected = organization() | args["options"][1]
        selected["reviews"][0]["decision"] = "reject"
        saved = self.call(current, "publish_topology", selected)
        self.assertEqual(saved["result"]["published"], {"topology": 1})
        self.parent = self.current(self.parent)
        layout = self.child("Layout")
        self.assertEqual(self.visible(layout)[0]["data"]["topology"]["links"], selected["links"])
        solved = self.call(layout, "solve_layout", dict(brief_version=1, topology_version=1, rationale="核验经公共空间到达"))
        self.assertEqual(solved["result"]["output"]["status"], "feasible")
        measure = self.session.snapshot(("layout",), ()).data["layout"]["measurements"]
        self.assertEqual(measure["journey_paths"]["visit"], ["l", "p", "r"])

    def test_old_brief_and_invalid_option_are_not_successes(self):
        topo = self.prepare()
        options = self.alternatives()
        options[0]["links"][0] = options[0]["links"][0] | {"b": "not_in_brief"}
        stale = self.call(topo, "compare_organizations", dict(brief_version=2, options=options))
        self.assertEqual(stale["result"]["error"], "stale_version")
        current = self.call(topo, "compare_organizations", dict(brief_version=1, options=options))
        results = current["result"]["output"]["comparison"]
        self.assertEqual(results[0], dict(status="rejected", code="geometry_input"))
        self.assertEqual(results[1]["status"], "necessary_checks_passed")

    def test_unsigned_comparison_not_callable(self):
        topo = self.prepare()
        grants = self.access.tools
        self.access = replace(self.access, tools=grants | {"Topology": tuple(
            name for name in grants["Topology"] if name != "compare_organizations")})
        with self.assertRaisesRegex(Denied, "tool_denied"):
            self.call(topo, "compare_organizations", dict(brief_version=1, options=self.alternatives()))
