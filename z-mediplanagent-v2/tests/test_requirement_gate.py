"""Exercise the application-registered publication tool, without transport or model output."""
from copy import deepcopy

from app.commission import parse
from app.launch import launch
from core.contracts import Work
from core.data import decode, encode, fingerprint
from test_agents_batches import staged
from test_agents_commission import NativeTurns
from test_app_original import EXAMPLE, PROJECT
from test_core_outbound import specimen


BASE = "接诊、等候。诊疗每日64，首诊峰时8，其他峰时0。患者从等候到接诊。"


class PublishGate(NativeTurns):
    def prepare(self, text=BASE, *, whole=False, project=None):
        self.start(parse({"project": specimen() | {"commission": text}}) if project is None else project)
        self.frame = self.child("Analyst")
        args, rooms = staged()
        self.proposal = args | dict(rooms=rooms)
        if whole:
            del self.proposal["basis"]["scope"]
        self.trip = dict(draft_version=1, journeys=[dict(id="visit", actor="patient", stops=["l", "r"])])

    def submit(self, name, args):
        record = self.call(self.frame, name, args)
        self.frame = self.current(self.frame, record)
        return record["result"]

    def save(self, args=None, version=1):
        result = self.submit("audit_program", args if args is not None else self.proposal)
        self.assertEqual(result["published"], {"draft": version}, result)
        self.trip["draft_version"] = version

    def reject(self, error="unbalanced_program"):
        before = self.session.status()
        result = self.submit("publish_brief", self.trip)
        self.assertEqual(result["published"], {}, result)
        self.assertEqual(result["error"], error)
        self.assertEqual(self.session.status(), before)
        receipt = self.visible(self.frame)[0]["receipts"][0]
        self.assertEqual(receipt["category"], error)
        return receipt

    def test_counted_room_quote_cannot_seed_a_second_function_under_a_different_label(self):
        self.prepare("设置接诊1间。设置等候1间。诊疗每日64，首诊峰时8，其他峰时0。患者从等候到接诊。")
        scope = self.proposal["basis"]["scope"]
        scope[1].update(function="短时休息", source="设置等候1间。")
        self.proposal["rooms"][1]["function"] = "短时休息"
        result = self.submit("audit_program", self.proposal)
        self.assertEqual(result["published"], {})
        self.assertNotIn("draft", self.session.status()["versions"])
        receipt = self.visible(self.frame)[0]["receipts"][0]
        self.assertEqual(receipt["details"], [{"path": "basis.scope[1].function",
                                               "code": "source_function_mismatch"}])
        scope[1]["function"] = self.proposal["rooms"][1]["function"] = "等候"
        self.save()
        self.assertEqual(self.submit("publish_brief", self.trip)["published"], {"brief": 1})
        self.parent = self.current(self.parent)
        downstream = self.visible(self.child("Topology"))[0]["data"]["brief"]
        self.assertEqual([r["function"] for r in downstream["basis"]["scope"]], ["接诊", "等候"])
        self.assertEqual(len(downstream["rooms"]), 2)

    def test_missing_use_not_declared_in_either_scope_or_rooms(self):
        self.prepare(BASE + "另设储藏。")
        self.save()
        receipt = self.reject()
        self.assertIn("missing", receipt["issues"])

    def test_operating_facts_constrain_final_publication(self):
        self.prepare(BASE + "诊疗开诊9小时，每工位每小时4人次。")
        self.save()
        self.assertIn("total_mismatch", self.reject()["issues"])
        basis = deepcopy(self.proposal["basis"])
        basis["departments"][0]["hours"] = 9
        self.save(dict(project_version=1, draft_version=1, basis=basis), 2)
        self.release()

    def test_a_use_containing_an_estimate_character_is_still_mandatory(self):
        self.prepare(BASE + "必设预约。")
        self.save()
        self.assertEqual(self.reject()["details"], [dict(path="basis.scope[2].function", code="missing")])

    def test_original_minimum_applies_to_saved_rooms_even_without_scope(self):
        self.prepare(BASE + "等候至少两室。", whole=True)
        self.save()
        self.assertEqual(self.reject()["details"], [
            dict(path="basis.scope[2].count", code="total_mismatch", difference=-1)])
        self.save(dict(project_version=1, draft_version=1, rooms=[self.proposal["rooms"][1] | dict(id="w")]), 2)
        self.release()

    def test_explicitly_paired_uses_can_share_a_room_without_title_matching(self):
        self.prepare("应提供接诊与问询、等候。患者从等候到问询。", whole=True)
        self.proposal["rooms"][0]["name"] = "接诊与问询"
        self.save()
        self.assertEqual(self.reject()["details"], [dict(path="basis.scope[1].function", code="missing")])
        combined = self.proposal["rooms"][0] | dict(function="接诊与问询")
        self.save(dict(project_version=1, draft_version=1, replace_ids=["r"], rooms=[combined]), 2)
        self.release()

    def test_changed_load_with_old_rows_bound_to_current_project(self):
        self.prepare(BASE.replace("64", "72").replace("峰时8", "峰时9").replace("峰时0", "峰时1"))
        self.save()
        receipt = self.reject()
        self.assertEqual({i["path"]: i["difference"] for i in receipt["details"]},
                         {"basis.departments[0].daily": -8, "basis.departments[0].first_peak": -1,
                          "basis.departments[0].other_peak": -1})

    def test_route_direction_is_not_station_permission(self):
        self.prepare()
        self.save()
        self.trip["journeys"][0]["stops"].reverse()
        self.assertIn("unavailable_station", self.reject("invalid_journey")["issues"])

    def binding(self):
        return self.session.snapshot(("draft",), ()).data["draft"]["audit"]["requirements"]

    def release(self):
        result = self.submit("publish_brief", self.trip)
        self.assertEqual(result["published"], {"brief": 1}, result)
        self.assertIsNone(result["error"])
        self.parent = self.current(self.parent)
        stored = self.session.snapshot(("brief",), ()).data["brief"]
        self.assertEqual(stored["audit"]["requirements"], self.binding())
        for frame in (self.parent, self.child("Topology")):
            data = self.visible(frame)[0]
            self.assertEqual(data["versions"]["brief"], 1)
            self.assertEqual(data["data"]["brief"], {k: v for k, v in stored.items() if k != "audit"})
            self.assertNotIn(b'"requirements"', encode(data))
        self.assertEqual(self.session.status()["attempts"], 0)
        return stored

    def test_repair_only_after_scope_and_real_room_then_same_version_handoff(self):
        self.prepare(BASE + "必设储藏。")
        self.save()
        self.assertEqual(self.reject()["details"], [dict(path="basis.scope[2].function", code="missing")])
        self.save(dict(project_version=1, draft_version=1, basis=self.proposal["basis"] | dict(
            scope=[dict(department="辅助", function="储藏", count=1, source="储藏")])), 2)
        self.assertIn("total_mismatch", self.reject()["issues"])
        self.save(dict(project_version=1, draft_version=2, rooms=[dict(
            id="w", department="辅助", function="储藏", name="物资间", access=["staff"],
            positions=0, min_area=5, max_area=9)]), 3)
        self.assertEqual(self.release()["draft_version"], 3)

    def test_wrong_order_does_not_replace_valid_brief(self):
        self.prepare()
        self.save()
        before = self.release()
        self.trip["journeys"][0]["stops"].reverse()
        self.reject("invalid_journey")
        self.assertEqual(self.session.snapshot(("brief",), ()).data["brief"], before)
        self.trip["draft_version"] += 1
        self.assertEqual(self.reject("stale_version")["key"], "draft")

    def test_swapped_daily_shares_and_peaks_are_located_by_department(self):
        self.prepare("接诊、等候、复查。诊疗日量48首诊6。复查日量16首诊2。", whole=True)
        basis = self.proposal["basis"]
        basis.update(daily=64, first_peak=8)
        first = basis["departments"][0]
        del first["daily"]
        first.update(daily_share=.25, first_peak=2)
        basis["departments"].append(first | dict(department="复查", daily_share=.75, first_peak=6))
        self.proposal["rooms"].append(self.proposal["rooms"][0] | dict(
            id="x", name="复查室", department="复查", function="复查"))
        self.save()
        receipt = self.reject()
        self.assertEqual({i["path"]: i["difference"] for i in receipt["details"]},
                         {"basis.departments[0].daily": -32, "basis.departments[1].daily": 32,
                          "basis.departments[0].first_peak": -4, "basis.departments[1].first_peak": 4})
        first.update(daily_share=.75, first_peak=6)
        basis["departments"][1].update(daily_share=.25, first_peak=2)
        self.save(dict(project_version=1, draft_version=1, basis=basis), 2)
        self.release()

    def test_suggestions_estimates_and_unknowns_do_not_become_hard_loads(self):
        self.prepare("接诊、等候。建议诊疗每日72，首诊峰时9，其他峰时1。诊疗日量待核。假设另设观察。")
        self.save()
        binding = self.binding()
        self.assertEqual([item["name"] for item in binding["hard"]], ["接诊", "等候"])
        self.assertEqual((binding["advice"], binding["pending"], binding["assumptions"]),
                         ([1], [2], [3]))
        self.release()

    def test_no_empty_or_partly_uninterpretable_contract(self):
        for text in ("建议每日64。", BASE + "须满足未解析的数量上限。", BASE + "必须提供待定数量。",
                     BASE + "诊疗每日80。", BASE + "诊疗每日72首诊峰时待核。",
                     BASE + "本层面积约200平方米，患者从接诊到等候。", BASE + "建议观察并另设储藏。"):
            with self.subTest(text=text):
                self.prepare(text, whole=True)
                self.save()
                self.assertEqual(self.reject()["details"], [dict(path="basis.source", code="missing_evidence")])

    def test_whole_table_cannot_hide_a_missing_use_in_notes_or_title(self):
        self.prepare(BASE + "另设储藏。", whole=True)
        self.proposal["assumptions"].append("另设储藏")
        self.proposal["rooms"][0]["name"] = "储藏"
        self.save()
        self.assertIn("missing", self.reject()["issues"])

    def test_no_missing_stale_or_relabelled_contract_at_native_boundary(self):
        self.prepare()
        self.save()
        role = self.roles["Analyst"]
        tool = next(t for t in role.tools if t.name == "publish_brief")
        original = self.session.snapshot(role.reads, role.writes)
        for kind in ("absent", "no_audit", "empty", "stale", "retag", "change_site"):
            with self.subTest(kind=kind):
                data = deepcopy(original.data)
                audit = data["draft"]["audit"]
                if kind == "absent":
                    del audit["requirements"]
                elif kind == "no_audit":
                    del data["draft"]["audit"]
                elif kind == "empty":
                    audit["requirements"]["hard"] = []
                elif kind == "stale":
                    audit["requirements"]["version"] += 1
                elif kind == "change_site":
                    data["project"]["layout_site"]["entrances"][0]["id"] = "other"
                else:
                    data["project"]["commission"] += "必设储藏。"
                    audit["requirements"]["project"] = fingerprint({"project": data["project"]})
                work = Work(role.name, "local", "核验", role.reads, role.writes, data, original.versions)
                result = tool.run(self.trip, work)
                self.assertEqual((result.error, result.publish), ("stale_version", {}))
        self.release()

    def test_original_sources_and_unknowns_without_inventing_a_delivery(self):
        payload = decode(EXAMPLE.read_bytes())
        self.prepare(whole=True, project=parse(payload))
        self.save()
        rules = self.binding()
        self.assertEqual((rules["project"], rules["version"]), (PROJECT, 1))
        self.assertFalse(rules["unresolved"])
        self.assertEqual([item["source"] for item in rules["hard"]], [2] * 5 + [3] * 6 + [4] * 16)
        self.assertEqual([row["name"] for row in rules["hard"] if row["kind"] == "department"],
                         ["内科", "外科", "骨科", "眼科", "耳鼻喉科"])
        self.assertEqual([row["name"] for row in rules["hard"] if row["kind"] == "function"],
                         ["分诊", "挂号收费", "问询", "便民服务", "候诊", "公共卫生间", "CT", "DR",
                          "超声", "心电", "采血", "检验", "治疗", "护理观察", "门诊药房", "医护工作",
                          "休息", "医疗物资", "清洁", "污物处理", "设备保障", "垂直交通"])
        self.assertEqual(len(rules["unprovided"]), 5)
        self.assertFalse(any(item["kind"] == "load" for item in rules["hard"]))
        self.assertTrue(all("daily" in gaps and "first_peak" in gaps and "service_rate" in gaps
                            for gaps in rules["unprovided"].values()))
        feedback = self.reject()
        self.assertEqual((feedback["remaining"], len(feedback["details"])), (27, 8))
        self.assertTrue(all(set(i) == {"path", "code"} for i in feedback["details"]))
        self.assertEqual(self.session.status()["versions"], {"project": 1, "draft": 1})
        check = launch("check", payload)
        self.assertEqual(check["requirements"]["digest"], fingerprint(rules))
        self.assertEqual((check["attempts"], check["authorized"]), (0, False))
