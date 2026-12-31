"""Table boundaries are semantic. Narrative and advice cannot create or erase a room."""
import unittest
from copy import deepcopy

from agents.analyst.balance import audit
from services.documents.commission_review import uncovered_uses
from services.documents.commission_tables import daily_scope, table_functions
from services.documents.journeys import matches, room_uses, scenario_issues
from services.documents.requirements import bind, clauses
from services.documents.spatial_program import derive, planning_context
from services.geometry.inputs import read
from test_layout_engine import data

SCALE = """项目\t暂定规模\t设计说明
全院总建筑面积\t约 101,000 m²\t含地上和地下。
门诊部建筑面积\t约 13,000 m²\t已包含在总建筑面积内。
首层设计范围\t8,000 m²\t范围内统筹建筑和庭院。
首层建筑面积\t约 5,000 m²\t面积调整须说明原因。
日均就诊量\t门诊部约 2,000 人次
首层约 800 人次\t其中内科约 500 人次，儿科约 300 人次。急诊约 100 人次另计。
暂按最忙一小时接诊全天的 10% 估算，门诊部约 200 人次，其中首层约 80 人次。"""
USES = """功能分区\t主要房间和设施\t院方使用要求
服务组\t接诊、等候。\t排队不得占用主通道。"""
SCENES = """场景\t在首层平面中标明的路线\t评审要点
常规复诊\t从等候到接诊。\t避免交叉。"""
REFERENCES = """房间或服务点\t数量参考\t使用面积参考\t范围说明
接诊\t约 3～4 间\t12～16 m²/间\t以单人诊室为主。"""


def contract(*parts):
    return bind(dict(commission="\n".join(parts)), 3)


def clinic():
    rooms = [
        dict(id="r", department="诊疗", function="接诊", min_area=14, max_area=22, positions=2,
             access=["patient", "staff"]),
        dict(id="l", department="公共", function="等候", min_area=20, max_area=40, positions=0,
             access=["patient"]),
    ]
    clinic_load = dict(department="诊疗", source="工时假设", daily=64, first_peak=8, minutes=15, hours=8)
    return dict(rooms=rooms, basis=dict(first_peak=8, daily=64, departments=[clinic_load]), assumptions=[])


class StructuredIntake(unittest.TestCase):
    def test_floor_split_keeps_all_estimated_pools_and_their_compound_names(self):
        for floor in ("首层", "本层"):
            scale = ("项目\t暂定规模\t设计说明\n日均就诊量\t门诊部约 1,200 人次"
                     f"{floor}约 600 人次\t{floor}按内科及慢病 320 人次、普外及骨科 180 人次、"
                     "儿科 100 人次估算。急诊约 70 人次另计。")
            source = contract(scale, USES)
            rows = planning_context(source)["demand"]
            self.assertEqual([(r.get("name"), r["value"]) for r in rows],
                             [(None, 1200), (None, 600), ("内科及慢病", 320), ("普外及骨科", 180),
                              ("儿科", 100), (None, 70)])
            self.assertTrue(all(r["estimated"] and r["source"] == 1 for r in rows[2:5]))
            self.assertEqual(rows[-1]["scope"], "external")
            total, estimates, balanced = daily_scope(source)
            self.assertTrue(balanced)
            self.assertEqual(total, 600)
            self.assertEqual(set(estimates), {"内科及慢病", "普外及骨科", "儿科"})

    def test_coordinated_specialties_share_room_noun_and_keep_original_quote(self):
        uses = USES.replace("接诊、等候", "内分泌科和肾科诊室、治疗室及隔离诊室")
        rows = list(table_functions(contract(uses)))
        self.assertEqual([r["name"] for r in rows], ["内分泌科诊室", "肾科诊室", "治疗室", "隔离诊室"])
        self.assertEqual(rows[0]["quote"], "内分泌科和肾科诊室")

    def test_only_uses_column_creates_functions_and_references_stay_advisory(self):
        c = contract("综合医院设计任务书", "一、功能与用房规模", USES, REFERENCES)
        self.assertEqual(c["unresolved"], [])
        self.assertEqual({r["name"] for r in c["hard"]}, {"接诊", "等候"})
        self.assertTrue(all("count" not in row for row in c["hard"]))
        self.assertIn(len(clauses("\n".join([USES, REFERENCES]))) + 1, c["advice"])
        self.assertTrue(c["spatial"]["circulation_review"])

    def test_unsupported_instructions_do_not_disappear_inside_a_document(self):
        for line in ("必须提供至少一间或三间诊室", "不允许合并另设的隔离室", "禁止不明操作"):
            with self.subTest(line=line):
                self.assertTrue(contract(USES, line)["unresolved"])
                self.assertTrue(contract(USES.replace("排队不得占用主通道", line))["unresolved"])
        hard = contract(USES, "必须设消毒室2间。患者从等候到接诊。")["hard"]
        self.assertTrue(any(r.get("count") == 2 for r in hard))
        self.assertTrue(any(r["kind"] == "route" for r in hard))

    def test_distinct_visit_scopes_and_no_inferred_per_department_peak(self):
        c = contract(SCALE, USES)
        self.assertEqual(c["unresolved"], [])
        rows = c["spatial"]["demand"]
        self.assertEqual([(r["scope"], r["metric"], r["value"]) for r in rows], [
            ("outpatient", "daily", 2000), ("single_storey", "daily", 800),
            ("department", "daily", 500), ("department", "daily", 300),
            ("external", "daily", 100), ("outpatient", "peak", 200), ("single_storey", "peak", 80)])
        self.assertTrue(all(r["estimated"] for r in rows))
        self.assertFalse(any(r["kind"] == "load" for r in c["hard"]))
        self.assertEqual([(r["scope"], r["lower"]) for r in c["measures"]],
                         [("hospital", 101000), ("outpatient", 13000), ("single_storey", 5000)])

    def test_service_has_its_own_capacity_but_visits_are_not_counted_twice(self):
        p = clinic()
        basis, rooms = p["basis"], p["rooms"]
        basis["departments"].append(dict(department="采血", daily=160, first_peak=0, other_peak=16,
                                         minutes=3, hours=8, source="另计", service=True))
        rooms.append(dict(id="s", department="采血", positions=1))
        report = audit(basis, rooms)
        self.assertEqual(report["issues"], [])
        self.assertEqual((report["daily"], report["first_peak"]), (64, 8))
        rooms[-1]["positions"] = 0
        self.assertIn("hourly_shortage", {x["code"] for x in audit(basis, rooms)["issues"]})

    def test_missing_room_and_unlinked_scenario_are_reported(self):
        p = clinic()
        source = contract(USES, REFERENCES, SCENES)
        scenarios = derive(source, p["basis"], p["rooms"])["scenarios"]
        index = len(clauses("\n".join([USES, REFERENCES, SCENES]))) - 2
        self.assertEqual(scenarios[0]["source"], index)
        journey = dict(id="j", actor="patient", stops=["l", "r"])
        self.assertTrue(list(scenario_issues(scenarios, [journey])))
        journey["scenario_source"] = index + 1
        self.assertTrue(list(scenario_issues(scenarios, [journey])))
        journey["scenario_source"] = index
        self.assertEqual(list(scenario_issues(scenarios, [journey])), [])
        self.assertEqual(list(uncovered_uses(source, p)), [])
        p["rooms"][1]["function"] = "未说明用途"
        self.assertEqual([r["name"] for _, r in uncovered_uses(source, p)], ["等候"])

    def test_joint_supply_scenario_needs_two_distinct_actors(self):
        c = contract(USES, SCENES.replace("常规复诊", "补给与回收").replace("从等候到接诊", "洁物入库，污物运出"))
        row, = c["spatial"]["scenarios"]
        self.assertEqual(set(row["actors"]), {"clean", "dirty"})
        self.assertEqual(row["count"], 2)

    def test_scenario_reference_without_a_verified_source_is_rejected_at_geometry_boundary(self):
        p = deepcopy(data())
        p["brief"]["journeys"][0]["scenario_source"] = 1
        with self.assertRaisesRegex(ValueError, "scenario_source"):
            read(**p)

    def test_rows_without_an_inner_period_cannot_hide_an_extra_requirement(self):
        c = contract(USES.replace("等候。", "等候").replace("排队不得占用主通道", "必须提供至少一间或三间诊室"))
        self.assertTrue(c["unresolved"])
        c = contract(USES, "候诊、清洁库。")
        self.assertIn("清洁库", {r["name"] for r in c["hard"]})
        c = contract(USES, "另设候诊区2间。")
        self.assertEqual([r["count"] for r in c["hard"] if "count" in r], [2])

    def test_planning_context_binds_department_names_only_to_their_current_numeric_rows(self):
        result = planning_context(contract(SCALE, USES, SCENES))
        self.assertEqual(result["demand"][0]["value"], 2000)
        self.assertEqual(result["scenarios"][0]["actors"], ["patient"])
        self.assertEqual([(r.get("name"), r["value"]) for r in result["demand"]],
                         [(None, 2000), (None, 800), ("内科", 500), ("儿科", 300),
                          (None, 100), (None, 200), (None, 80)])
        self.assertNotIn("复诊", str(result["scenarios"]))

    def test_a_branch_cannot_be_supplied_by_renaming_a_path(self):
        text = SCENES.replace("从等候到接诊", "分别说明常规就诊、隔离候诊及独立转运")
        p = clinic()
        row, = derive(contract(USES, text), p["basis"], p["rooms"])["scenarios"]
        self.assertEqual(row["count"], 3)
        trips = [dict(id=str(i), actor="patient", scenario_source=row["source"], stops=["l", "r"]) for i in range(3)]
        self.assertEqual([issue["code"] for issue in scenario_issues([row], trips)], ["missing"])

    def test_estimates_do_not_hide_hard_instructions_or_unsupported_scenario_roles(self):
        c = contract(USES, SCENES.replace("常规复诊", "特殊情况"))
        self.assertTrue(c["unresolved"])
        c = contract(USES, REFERENCES.replace("以单人诊室为主", "必须另设一间诊室"))
        self.assertTrue(c["unresolved"])

    def test_plural_shared_labels_do_not_create_fragmentary_room_names(self):
        c = contract(USES.replace("接诊、等候", "公共及无障碍卫生间、治疗与观察用房"))
        self.assertEqual({r["name"] for r in c["hard"]}, {"公共卫生间", "无障碍卫生间", "治疗用房", "观察用房"})

    def test_explicit_route_in_a_table_cannot_be_reversed_or_filled_by_another_scenario(self):
        text = SCENES.replace("从等候到接诊", "患者从等候到接诊")
        p = clinic()
        source = contract(USES, text)
        rule, = [item for item in source["hard"] if item["kind"] == "route"]
        uses = room_uses(source["hard"], p["rooms"])
        row, = source["spatial"]["scenarios"]
        trip = dict(id="j", actor="patient", scenario_source=row["source"], stops=["r", "l"])
        journeys = [trip, dict(id="other", actor="patient", stops=["l", "r"])]
        self.assertFalse(any(matches(rule, item, uses) for item in journeys))
        trip["stops"].reverse()
        self.assertTrue(matches(rule, trip, uses))

    def test_a_stale_source_or_non_integer_version_cannot_cross_the_geometry_boundary(self):
        p = data()
        brief = p["brief"]
        c = contract(USES, SCENES)
        source = c["spatial"]["scenarios"][0]["source"]
        for room, use in zip(brief["rooms"], ("等候", "接诊"), strict=True):
            room["positions"] = 0
            room["function"] = use
        brief.update(basis={"departments": []}, project_version=3)
        brief["journeys"][0]["scenario_source"] = source
        brief["audit"] = {"requirements": c, "spatial_program": derive(c, brief["basis"], brief["rooms"])}
        self.assertTrue(read(**p).journeys)
        brief["journeys"][0]["stops"].reverse()
        with self.assertRaisesRegex(ValueError, "scenario_source"):
            read(**p)
        brief["journeys"][0]["stops"].reverse()
        for invalid in (1, 3.0, True):
            brief["project_version"] = invalid
            with self.assertRaisesRegex(ValueError, "scenario_source.version"):
                read(**p)

    def test_unbalanced_department_estimates_do_not_change_the_floor_total(self):
        for value, expected in [(500, True), (450, False)]:
            scale = SCALE.replace("500 人次", f"{value} 人次")
            total, estimates, balanced = daily_scope(contract(scale, USES, SCENES))
            self.assertEqual(total, 800)
            self.assertEqual(estimates["内科"]["value"], value)
            self.assertNotIn("急诊", estimates)
            self.assertEqual(balanced, expected)

    def test_plan_lists_only_named_table_uses_in_source_order(self):
        def plan(text):
            return planning_context(contract(text))

        uses = USES.replace("接诊、等候", "等候、公共及无障碍卫生间")
        text = "\n".join([uses, REFERENCES, "另设储藏室。"])
        result = plan(text)
        self.assertEqual(result["functions"], [
            {"source": 1, "zone": "服务组", "name": "等候", "quote": "等候"},
            {"source": 1, "zone": "服务组", "name": "公共卫生间", "quote": "公共及无障碍卫生间"},
            {"source": 1, "zone": "服务组", "name": "无障碍卫生间", "quote": "公共及无障碍卫生间"}])
        self.assertNotIn("functions", plan("另设储藏室。"))
        self.assertNotIn("functions", plan(REFERENCES))
        self.assertNotIn("functions", plan(USES.replace("接诊、等候", "建议接诊、可选等候")))

    def test_table_sources_keep_exact_shared_phrase(self):
        text = USES.replace("接诊、等候", "接诊、治疗与观察用房、医护办公更衣和休息室")
        source = contract(text)
        uses = planning_context(source)["functions"]
        for item in uses:
            self.assertIn(item["quote"], text)
        self.assertEqual(uses[1]["quote"], "治疗与观察用房")
        self.assertEqual(uses[3]["quote"], "医护办公更衣和休息室")
        self.assertNotIn("functions", derive(source, {"departments": []}, []))

    def test_supplement_authorizing_workload_estimates_keeps_the_numeric_gaps(self):
        base = {"commission": "接诊、等候。内科日量64。"}
        before = bind(base, 1)
        for text in (
            "委托方授权设计团队自主试算开诊时长和各项服务效率，提出可复核的规划假设，说明依据并标注待核，继续完成本次设计交接。",
            "授权设计方估算开诊时长及各项服务效率并以可复核的规划假设注明依据和待核状态后继续设计交接。",
            "院方允许设计单位自行估算服务效率、开诊时间，注明依据，标明待确认。",
            "同意由设计方试算每人次服务时长，列明假设和依据。",
        ):
            with self.subTest(text=text):
                project = base | {"supplements": [{"version": 2, "text": text}]}
                result = bind(project, 2)
                self.assertEqual(result["unresolved"], [])
                self.assertEqual(result["assumptions"], [2])
                self.assertEqual(result["source_versions"], [1, 1, 2])
                self.assertEqual(result["hard"], before["hard"])
                self.assertEqual(result["unprovided"], before["unprovided"])
        self.assertTrue(contract(base["commission"], text)["unresolved"])

    def test_authorization_cannot_swallow_hard_conditions_or_unrelated_estimates(self):
        base = {"commission": "接诊、等候。"}
        for suffix in ("，必须设置处置室", "，不得穿越候诊", "开诊8小时", "按八小时执行", "，另设观察室",
                       "，新增一间药房", "，并取消污物通道", "，诊疗每人次15分钟", "，同时调整设计面积"):
            with self.subTest(suffix=suffix):
                text = "授权设计单位自主估算开诊时长" + suffix
                result = bind(base | {"supplements": [{"version": 2, "text": text}]}, 2)
                self.assertEqual(result["unresolved"], [1])
                self.assertNotIn(1, result["assumptions"])
        text = "授权设计单位自主试算服务效率，说明依据并标注待核。另设处置室。"
        result = bind(base | {"supplements": [{"version": 2, "text": text}]}, 2)
        self.assertEqual(result["assumptions"], [1])
        self.assertEqual(result["hard"][-1], dict(kind="function", name="处置室", source=2))
