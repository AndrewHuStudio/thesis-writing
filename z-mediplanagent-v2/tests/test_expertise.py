"""Role tools reject missing rooms, stale semantics and unexplained movement."""
from copy import deepcopy
import unittest

from agents.analyst.tools import publish_brief


def submit(tool, **args):
    return tool.func(**args)


class RoomContract(unittest.TestCase):
    def setUp(self):
        self.state = {
            "commission": "候诊与诊室，保留完整面积及短边要求。",
            "requirements": [
                dict(id="h", name="候诊", min_area=15, max_area=20, min_side=3),
                dict(id="r", name="诊室", min_area=12, max_area=16, min_side=3),
            ],
        }
        self.rooms = [dict(id=row["id"], department="门诊", function=row["name"],
                           access=["patient", "staff"]) for row in self.state["requirements"]]

    def test_locked_room_list(self):
        for bad in (self.rooms[:1], self.rooms * 2, self.rooms + [dict(self.rooms[1], id="q")],
                    [self.rooms[0], dict(self.rooms[1], min_area=10)],
                    [self.rooms[0], dict(self.rooms[1], name="办公室")],
                    [self.rooms[0], dict(self.rooms[1], min_side=2.9)]):
            with self.subTest(bad=bad):
                _, result = submit(publish_brief, state=self.state, rooms=bad, rationale="试算")
                self.assertIsNone(result)
        _, result = submit(publish_brief, state=self.state, rooms=self.rooms, rationale="两室共用入口")
        self.assertEqual(result["brief"]["rooms"],
                         [r | x for r, x in zip(self.rooms, self.state["requirements"])])

    def test_prose_alone_cannot_reset_professional_reviews(self):
        _, original = submit(publish_brief, state=self.state, rooms=self.rooms, rationale="两室共用入口")
        state = self.state | original
        before = deepcopy(state)
        note, change = submit(publish_brief, state=state, rooms=self.rooms, rationale="换个说法")
        self.assertIsNone(change)
        self.assertIn("未换版", note)
        self.assertEqual(before, state)
        for inputs in (dict(journeys=[dict(id="j", actor="patient", stops=["h", "r"])]),
                       dict(site_items=[dict(id="yard", name="院落", requirement="与门厅衔接")]),
                       dict(rooms=[self.rooms[0], self.rooms[1] | dict(access=["staff"])])):
            _, change = submit(publish_brief, state=state, rationale="业务变更", **({"rooms": self.rooms} | inputs))
            self.assertIn("brief", change)

    def test_real_prediction_is_tied_to_this_brief_and_is_advisory(self):
        from agents.topology.tools import predict_access, publish_topology

        _, brief = submit(publish_brief, state=self.state, rooms=self.rooms, rationale="门诊候诊兼到达")
        site = dict(units="m", redline=[[0, 0], [15, 0], [15, 12], [0, 12]],
                    buildable=[[1, 1], [14, 1], [14, 11], [1, 11]],
                    entrances=[dict(id="main", role="patient", point=[0, 3])])
        state = dict(brief, site=site)
        common = dict(known="confirmed", scope="outpatient")
        semantics = [dict(common, id="h", type="hall", level="open_space", functional_zone="Z01"),
                     dict(common, id="r", type="consultation", level="room", functional_zone="Z02")]
        _, missing = submit(predict_access, state=state, spaces=semantics[:1])
        self.assertIsNone(missing)
        _, prediction = submit(predict_access, state=state, spaces=semantics)
        self.assertEqual(prediction["prediction"]["method"], "MLP")
        self.assertEqual(prediction["prediction"]["score_meaning"], "ranking_logit")
        self.assertEqual(prediction["prediction"]["epoch"], 3)
        self.assertAlmostEqual(prediction["prediction"]["candidates"][0]["score"], 5.437906265258789, places=5)
        state.update(prediction)
        link = dict(a="h", b="r", kind="door", actors=["patient", "staff"], reason="直接进入诊室")
        proposal = dict(links=[link], entrances=[dict(id="main", room="h", actors=["patient", "staff"])],
                        strategy="利用候诊集散", reviews=[dict(a="r", b="h", decision="accept", reason="需直达")])
        _, accepted = submit(publish_topology, state=state, **proposal)
        self.assertEqual(accepted["topology"]["links"], [link])
        for bad in (dict(links=[dict(link, kind="window", actors=[])]),
                    dict(links=[dict(link, actors=["dirty"])]),
                    dict(reviews=[dict(proposal["reviews"][0], decision="reject")])):
            _, result = submit(publish_topology, state=state, **(proposal | bad))
            self.assertIsNone(result)
        stale = deepcopy(state)
        stale["brief"]["rooms"][0]["max_area"] += 1
        message, result = submit(publish_topology, state=stale, **proposal)
        self.assertIn("重新预测", message)
        self.assertIsNone(result)

    def test_design_description_never_becomes_a_room_name(self):
        from services.documents.requirements import bind

        result = bind(dict(commission="设计一座单层社区门诊。设候诊厅。设置内科诊室2间。"), 1)
        self.assertEqual(result["context"], [0])
        self.assertEqual([row["name"] for row in result["hard"]], ["候诊厅", "内科诊室"])
        self.assertEqual(result["hard"][1]["count"], 2)
        self.assertEqual(bind(dict(commission="设计一座门诊，须设候诊厅。"), 1)["unresolved"], [0])

    def test_noncontract_extraction_checks_trips_and_permissions(self):
        state = {"commission": self.state["commission"]}
        rooms = [a | b for a, b in zip(self.rooms, self.state["requirements"])]
        trip = dict(id="visit", actor="patient", stops=["h", "r"])
        _, result = submit(publish_brief, state=state, rooms=rooms, rationale="按委托估算", journeys=[trip])
        self.assertEqual(result["brief"]["journeys"], [trip])
        for bad in [dict(trip, actor="dirty"), dict(trip, stops=["r", "r"]), dict(trip, stops=["h", "x"])]:
            _, result = submit(publish_brief, state=state, rooms=rooms, rationale="试算", journeys=[bad])
            self.assertIsNone(result)

    def test_evidence_locators_do_not_include_source_or_excerpt(self):
        import json
        from agents.analyst.tools import search_knowledge
        from services.knowledge import ROOT, read_many

        if not (ROOT / "active.json").is_file():
            self.skipTest("local library unavailable")
        message, artifact = submit(search_knowledge, state=self.state, query="诊室")
        self.assertTrue(artifact["evidence"])
        visible = json.loads(message[message.index("["):])
        self.assertTrue(all(set(row) == {"id", "page"} for row in visible))
        rows = read_many([row["id"] for row in visible])
        for entry in artifact["evidence"]:
            self.assertEqual(set(entry), {"id", "page", "scope", "version"})
            actual = rows[entry["id"]]
            self.assertEqual(entry, {key: actual[key] for key in entry})
            self.assertIn(dict(id=entry["id"], page=entry["page"]), visible)


class SiteScope(unittest.TestCase):
    def test_exterior_program_survives_handoff_separately_from_net_room_area(self):
        inside = dict(id="C", name="治疗室", department="医技", function="治疗",
                      min_area=12, max_area=16, min_side=3, access=["patient", "staff"])
        outside = dict(id="E", name="室外交接处", requirement="室外受控交接，不计室内净面积")
        content, artifact = publish_brief.func(state={}, rooms=[inside], site_items=[outside], rationale="委托范围")
        self.assertEqual(artifact["brief"]["site_items"], [outside])
        self.assertEqual(artifact["brief"]["rooms"], [inside])
        self.assertIn("12 至 16", content)
        _, duplicate = publish_brief.func(state={}, rooms=[inside], site_items=[outside | {"id": "C"}],
                                          rationale="委托范围")
        self.assertIsNone(duplicate)
