"""Isolated native Analyst and downstream projections. Never use a provider or a saved plan."""
from hashlib import sha256

from core.data import Denied, decode
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages
from shared.requirements import bind
from test_agents_commission import NativeTurns
from test_core_feedback import capacity, trip
from test_core_outbound import specimen


BASE = "应提供接诊、等候。"
SCALE = ("所属医院约300床。医院总建筑面积约25000m²。本次拟设计的单层面积策划目标为100至120m²。"
         "模拟设计委托，保留两处内庭和一处后院的采光与休憩功能。"
         "模拟设计委托，两处内庭及一处后院均作为室外留白，合计参考约67m²。")


class Planning(NativeTurns):
    def prepare(self, extra=""):
        text = BASE + extra
        self.start(specimen() | dict(commission=text, source_sha256=sha256(text.encode()).hexdigest()))
        self.frame = self.child("Analyst")
        self.proposal = capacity(2)

    def submit(self, name, args):
        record = self.call(self.frame, name, args)
        self.frame = self.current(self.frame, record)
        return record["result"]

    def test_unconfirmed_capacity_never_counts_as_supply_and_room_stays(self):
        self.prepare("设置医技预留功能房1间。模拟设计委托，预留功能房仅保留规模，未核实用途前不分配接诊能力。")
        rooms = self.proposal["rooms"]
        rooms.append(dict(rooms[0], id="u", name="未定", function="医技预留功能房"))
        rooms[0]["positions"] = 0
        failed = self.submit("audit_program", self.proposal)
        self.assertEqual((failed["error"], failed["published"]), ("unbalanced_program", {}))
        correction, = self.visible(self.frame)[0]["receipts"]
        self.assertIn(dict(path="rooms[2].positions", code="unconfirmed_capacity"), correction["details"])
        self.assertNotIn("draft", self.frame.turn.data)
        rooms[0]["positions"], rooms[2]["positions"] = 2, 0
        self.assertEqual(self.submit("audit_program", self.proposal)["published"], {"draft": 1})
        self.assertEqual(self.submit("publish_brief", trip("l", "r"))["published"], {"brief": 1})
        brief = self.session.snapshot(("brief",), ()).data["brief"]
        self.assertEqual(len(brief["rooms"]), 3)
        self.assertEqual(brief["audit"]["departments"][0]["room_ids"], ["r"])
        self.assertEqual(brief["audit"]["spatial_program"]["floor"]["capacity_exclusions"],
                         [dict(source=2, room_indices=[2])])

    def test_capacity_rule_is_source_bound_not_an_inferred_room_name(self):
        self.prepare("设置机动用房1间。模拟设计委托，机动用房仅保留规模，未核实用途前不分配接诊能力。")
        room = self.proposal["rooms"][0] | dict(id="x", function="机动用房")
        self.proposal["rooms"].append(room)
        self.assertEqual(self.submit("audit_program", self.proposal)["error"], "unbalanced_program")
        room["function"] = "预留功能房"
        self.assertEqual(self.submit("audit_program", self.proposal)["published"], {"draft": 1})

    def test_hospital_floor_and_shared_outdoor_reference_are_distinct(self):
        self.prepare(SCALE)
        self.assertEqual(self.submit("audit_program", self.proposal)["published"], {"draft": 1})
        program = self.visible(self.frame)[0]["data"]["draft"]["spatial_program"]
        self.assertEqual(program["hospital"]["beds"][0]["value"], 300)
        self.assertEqual(program["hospital"]["area_targets"][0]["upper"], 25000)
        self.assertEqual(program["floor"]["gross_targets"][0]["upper"], 120)
        self.assertEqual(program["floor"]["use_area_m2"], [34, 62])
        self.assertEqual(program["floor"]["gross_status"], "unverified")
        outdoor = program["outdoor"]
        self.assertEqual([(s["kind"], s["count"]) for s in outdoor["spaces"]],
                         [("courtyard", 2), ("rear_yard", 1)])
        self.assertEqual(outdoor["spaces"][0]["sources"], [4, 5])
        self.assertEqual(outdoor["area_references"], [dict(source=5, kinds=["courtyard", "rear_yard"], area_m2=67)])
        self.assertEqual(self.submit("publish_brief", trip("l", "r"))["published"], {"brief": 1})
        self.parent = self.current(self.parent)
        context = self.visible(self.child("Topology"))[0]
        self.assertEqual(context["data"]["brief"]["spatial_program"], program)
        self.assertNotIn("audit", context["data"]["brief"])

    def test_advice_is_not_a_required_courtyard_and_observation_is_not_beds(self):
        self.prepare("模拟设计委托，按约800床综合医院组织，合计十二个短时观察位。模拟设计委托，建议保留三处内庭。")
        self.submit("audit_program", self.proposal)
        program = self.visible(self.frame)[0]["data"]["draft"]["spatial_program"]
        self.assertEqual(program["hospital"]["beds"][0]["value"], 800)
        self.assertEqual(program["floor"]["observation_targets"], [dict(source=1, count=12)])
        self.assertFalse(program["outdoor"]["spaces"])

    def test_official_group_totals_recompute_on_patch_and_hide_stale_brief(self):
        self.prepare(SCALE)
        rooms = self.proposal["rooms"]
        rooms[0].update(group="门诊组", min_area=14.1)
        rooms.append(dict(rooms[0], id="s", min_area=12.2, max_area=15, positions=0))
        self.proposal["basis"]["area_targets"] = [
            dict(department="诊疗", group="门诊组", min_area=40, max_area=46, source="设备规划假设")]
        self.assertEqual(self.submit("audit_program", self.proposal)["published"], {"draft": 1})
        self.submit("publish_brief", trip("l", "r"))
        self.parent = self.current(self.parent)
        before = self.visible(self.child("Topology"))[0]["data"]["brief"]["spatial_program"]
        dept = before["departments"][0]
        self.assertEqual(dept["use_area_m2"], [26.3, 37])
        self.assertEqual(dept["positions"], 2)
        group, = dept["groups"]
        self.assertEqual(group["room_indices"], [0, 2])
        self.assertEqual(group["area_review"], dict(target=0, status="below", gap_m2=3))
        changed = dict(project_version=1, draft_version=1, replace_ids=["s"], rooms=[rooms[2] | {"max_area": 20}])
        self.assertEqual(self.submit("audit_program", changed)["published"], {"draft": 2})
        after = self.visible(self.frame)[0]["data"]["draft"]["spatial_program"]
        self.assertEqual(after["floor"]["use_area_m2"], [46.3, 82])
        self.assertEqual(after["departments"][0]["groups"][0]["area_review"]["status"], "overlap")
        self.assertNotIn("brief", self.current(self.parent).turn.data)
        self.assertEqual(self.submit("publish_brief", trip("l", "r") | {"draft_version": 2})["published"], {"brief": 2})
        self.parent = self.current(self.parent)
        self.assertEqual(self.visible(self.child("Topology"))[0]["data"]["brief"]["spatial_program"], after)

    def test_outbound_rebuild_rejects_tampered_program(self):
        self.prepare(SCALE)
        self.submit("audit_program", self.proposal)
        context = decode(self.frame.messages[1]["content"])
        draft = context["data"]["draft"]
        draft["audit"]["spatial_program"]["floor"]["use_area_m2"] = [10, 99]
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body(MODEL, first_messages(self.prompts["Analyst"], context), self.frame.definitions,
                 policy=self.wires["Analyst"])

    def test_total_observation_places_cannot_be_met_with_work_positions(self):
        self.prepare("模拟设计委托，本层共安排两个短时观察位。")
        self.submit("audit_program", self.proposal)
        first = self.submit("publish_brief", trip("l", "r"))
        self.assertEqual(first["published"], {})
        receipt, = self.visible(self.frame)[0]["receipts"]
        self.assertIn(dict(code="observation_mismatch", path="rooms", difference=-2), receipt["details"])
        row = self.proposal["rooms"][0] | {"observation_places": 2}
        self.submit("audit_program", dict(project_version=1, draft_version=1, rooms=[row], replace_ids=["r"]))
        self.assertEqual(self.submit("publish_brief", trip("l", "r") | {"draft_version": 2})["published"],
                         {"brief": 1})

    def test_unmatched_or_repeated_area_target_does_not_freeze(self):
        self.prepare()
        target = dict(department="诊疗", group="另一个组", min_area=10, max_area=18, source="规划假设")
        self.proposal["basis"]["area_targets"] = [target, target]
        self.assertEqual(self.submit("audit_program", self.proposal)["error"], "unbalanced_program")
        self.proposal["basis"]["area_targets"] = [target]
        self.assertEqual(self.submit("audit_program", self.proposal)["published"], {"draft": 1})
        self.assertEqual(self.submit("publish_brief", trip("l", "r"))["published"], {})

    def test_soft_and_mixed_scope_references_do_not_replace_floor_area(self):
        self.prepare("模拟设计委托，保留一处康复景观，本层建筑面积目标为150至180平方米。"
                     "模拟设计委托，建议设置两个观察位。")
        contract = bind(self.project, 1)
        self.assertEqual(contract.get("spatial", {}).get("observations", []), [])
        self.assertEqual(contract["spatial"]["outdoor"][0]["kind"], "landscape")
        self.assertFalse(contract["spatial"].get("outdoor_areas"))
        self.assertEqual([(r["scope"], r["upper"]) for r in contract["measures"]], [("single_storey", 180)])

    def test_explicit_indoor_total_protects_against_extra_rooms(self):
        self.prepare("模拟设计委托，本层共2个室内单元。")
        rooms = self.proposal["rooms"]
        rooms.append(dict(rooms[0], id="s"))
        self.submit("audit_program", self.proposal)
        result = self.submit("publish_brief", trip("l", "r"))
        self.assertEqual(result["published"], {})
        self.assertIn(dict(path="rooms", code="total_mismatch", difference=1),
                      self.visible(self.frame)[0]["receipts"][0]["details"])

    def test_local_counts_are_not_whole_floor_requirements(self):
        self.prepare("模拟设计委托，急诊设置四个观察位。模拟设计委托，儿科设置一个观察位。")
        contract = bind(self.project, 1)
        self.assertFalse(contract.get("spatial", {}).get("observations"))
        self.assertFalse(contract.get("conflicts"))

    def test_observation_distribution_cannot_be_satisfied_by_correct_total_alone(self):
        self.prepare("模拟设计委托，本层共安排三个短时观察位，其中诊疗两个、公共一个。")
        rooms = self.proposal["rooms"]
        rooms[0]["observation_places"] = 3
        self.submit("audit_program", self.proposal)
        result = self.submit("publish_brief", trip("l", "r"))
        self.assertFalse(result["published"])
        details = self.visible(self.frame)[0]["receipts"][0]["details"]
        self.assertIn(dict(path="rooms[0].observation_places", code="observation_mismatch", difference=1), details)
        rooms[0]["observation_places"], rooms[1]["observation_places"] = 2, 1
        self.submit("audit_program", dict(project_version=1, draft_version=1, replace_ids=["r", "l"], rooms=rooms))
        self.assertEqual(self.submit("publish_brief", trip("l", "r") | {"draft_version": 2})["published"], {"brief": 1})

    def test_observation_per_room_requirement_survives_shared_total(self):
        self.prepare("设置护理观察室2间。模拟设计委托，护理观察室各设一个短时观察位，合计两个。")
        rooms = self.proposal["rooms"]
        rooms.extend([rooms[0] | dict(function="护理观察室", id=key, positions=0, observation_places=n)
                      for key, n in [("a", 2), ("b", 0)]])
        self.submit("audit_program", self.proposal)
        self.assertEqual(self.submit("publish_brief", trip("l", "r"))["published"], {})
        details = self.visible(self.frame)[0]["receipts"][0]["details"]
        self.assertEqual({r["path"] for r in details}, {"rooms[2].observation_places", "rooms[3].observation_places"})

    def test_literal_requirements_without_simulation_prefix_and_conflicting_counts(self):
        self.prepare("本层建筑面积目标为120至150平方米。保留两个内庭和一处后院，合计参考约60平方米。")
        contract = bind(self.project, 1)
        self.assertFalse(contract["unresolved"])
        self.assertEqual([r["count"] for r in contract["spatial"]["outdoor"]], [2, 1])
        self.assertEqual(contract["spatial"]["outdoor_areas"][0]["area_m2"], 60)
        conflict = bind(dict(commission="保留两处内庭。保留一处内庭。"), 1)
        self.assertIn("outdoor_count", conflict["conflicts"])
