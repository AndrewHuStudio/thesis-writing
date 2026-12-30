"""Review a measured commission without changing its local identity or weakening old grants."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import unittest

from app.launch import assemble, launch
from core.authority import design_review
from core.data import Denied, decode, fingerprint
from core.disclosure import commissioning, policies
from core.host import MODEL
from core.provider import body
from core.runtime import first_messages


def survey(text="拟在海山市新城区新建一所医院。新城区统计局。参照建标 110-2021 及《海山市城市规划标准》。"):
    ring = [[0, 0], [27, 0], [27, 21], [0, 21], [0, 0]]
    site = dict(units="m", redline=ring, buildable=deepcopy(ring),
                entrances=[dict(id="ref_1", role="suggested", point=[8, 0])])
    return dict(commission=text, source_sha256=sha256(text.encode()).hexdigest(), layout_site=site)


class ReviewedSource(unittest.TestCase):
    def test_province_city_district_and_repeat_mentions_stay_local(self):
        project = survey("拟在东海省海山市新城区新建医院。海山是地级市。海山属于滨水城市。"
                         "据海山市统计局，海山市新城区有居民 20 万人。")
        view = launch("view", {"project": project})
        self.assertEqual(view["commission"], "拟在项目所在地新建医院。当地是地级市。当地属于滨水城市。"
                         "据当地统计局，项目所在地有居民 20 万人。")
        preview = launch("check", {"project": project}, design=True)
        self.assertEqual(preview["scope_preview"]["project_view"], fingerprint(view))
        self.assertIn("东海省", project["commission"])
        from core.project_view import verified_view
        revised = project | {"supplements": [dict(version=2, text="海山位于沿海，东海省海山市另有医院。")]}
        received = verified_view(revised, fingerprint(view))
        self.assertEqual(received["supplements"][0]["text"], "当地位于沿海，当地另有医院。")

    def test_province_does_not_allow_contacts_or_street_addresses(self):
        for text in ("联系人省海山市新城区", "东海省联系人市新城区",
                     "东海省海山市新城区青松街 １６ 号", "东海省海山市新城区。联系电话 12345678"):
            with self.subTest(text=text), self.assertRaisesRegex(Denied, "disclosure_denied"):
                launch("view", {"project": survey("拟在" + text)})

    def test_signed_view_hides_location_in_both_goal_and_documents_and_preserves_survey(self):
        project = survey()
        before = deepcopy(project)
        report = launch("check", {"project":project}, design=True)
        digest = report["scope_preview"]["project_view"]
        roles, catalog, prompts = assemble()
        _, grant = design_review(catalog, project_view=digest)
        self.assertFalse(report["authorized"])
        self.assertEqual(set(report["outbound"]), set(roles))
        for name, policy in policies(roles, prompts, grant, project).items():
            context = dict(task="a"*32, versions={"project":1}, goal=project["commission"],
                           data={"project":project})
            raw = body(MODEL, first_messages(prompts[name], context), policy.tools, policy=policy)
            visible = decode(decode(raw)["messages"][1]["content"])
            public = visible["data"]["project"]
            if name == "Lead":
                self.assertIn("data.project.commission", visible["goal"])
                self.assertNotIn(public["commission"], visible["goal"])
            else:
                self.assertEqual(visible["goal"], public["commission"])
            self.assertEqual(digest, fingerprint(public))
            self.assertEqual(public["layout_site"], project["layout_site"])
            for secret in ("海山", "新城", "110-2021"):
                self.assertNotIn(secret, raw.decode())
        self.assertEqual(before, project)
        wrong = replace(grant, project_view="0"*64)
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            policies(roles, prompts, wrong, project)["Lead"].document("project", project)
        with self.assertRaises(Denied):
            commissioning(project)

    def test_unsafe_content_and_open_survey_cannot_be_approved(self):
        for secret in ("联系人张某", "电话 13800000000", "http://private", "12345678", "坐标系", "key@example.com"):
            with self.subTest(secret=secret), self.assertRaisesRegex(Denied, "disclosure_denied"):
                launch("check", {"project":survey("在海山市新城区新建。"+secret)}, design=True)
        project = survey("门诊")
        project["layout_site"]["redline"].pop()
        with self.assertRaisesRegex(Denied, "closure_required"):
            launch("check", {"project":project}, design=True)
        with self.assertRaisesRegex(Denied, "seven_points_required"):
            commissioning(survey("门诊"))

    def test_change_in_survey_changes_review_even_when_text_is_identical(self):
        project = survey("门诊")
        first = launch("check", {"project":project}, design=True)
        project["layout_site"]["entrances"][0]["point"] = [9,0]
        second = launch("check", {"project":project}, design=True)
        self.assertNotEqual(first["scope_preview"]["project_view"], second["scope_preview"]["project_view"])

    def test_reviewed_design_can_use_attested_planning_and_source_goal_only(self):
        from test_agents_commission import NativeTurns
        from test_commission_tables import SCALE, USES, SCENES
        case = NativeTurns()
        self.addCleanup(case.doCleanups)
        project = survey("位于海山市新城区。\n" + "\n".join((SCALE, USES, SCENES)))
        case.start(project)
        _, catalog, _ = assemble()
        preview = launch("check", {"project": project}, design=True)
        digest = preview["scope_preview"]["project_view"]
        self.assertNotIn("plan_demand", design_review(catalog)[1].tools["Analyst"])
        _, case.access = design_review(catalog, project_view=digest)
        self.assertIn("plan_demand", case.access.tools["Analyst"])
        case.wires = policies(case.roles, case.prompts, case.access, project, reads=case.session.reads)
        case.parent = case.current(case.parent)
        frame = case.child("Analyst")
        record = case.call(frame, "plan_demand", {"proposals": []})
        packet = decode(case.raw(case.current(frame, record)))
        planning = decode(packet["messages"][1]["content"])["receipts"][0]["planning"]
        self.assertEqual(len(planning["demand"]), 7)
        self.assertEqual(planning["scenarios"][0]["actors"], ["patient"])
        lead = case.wires["Lead"]
        visible = lead.document("project", project)
        context = dict(task="a"*32, versions={"project": 1}, goal=visible["commission"],
                       data={"project": project})
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            body(MODEL, first_messages(case.prompts["Lead"], context), lead.tools, policy=lead)

    def test_contact_terms_must_not_be_masked_as_a_place_name(self):
        with self.assertRaisesRegex(Denied, "disclosure_denied"):
            launch("check", {"project":survey("联系人海山市中区新建医院。")}, design=True)

    def test_offline_view_matches_review_without_hiding_road_class(self):
        project = survey("在海山市新区新建医院。\n北侧\t城市支路\t院区入口")
        report = launch("check", {"project": project}, design=True)
        view = launch("view", {"project": project})
        self.assertEqual(fingerprint(view), report["scope_preview"]["project_view"])
        self.assertIn("支路", view["commission"])
        self.assertNotIn("海山市", view["commission"])
        self.assertEqual(set(launch("check", {"project": project})["outbound"]),
                         {"Lead", "Analyst", "Topology", "Layout"})

    def test_review_cannot_reintroduce_a_masked_name_in_derived_planning(self):
        from test_commission_tables import USES
        for name in ("新城区接诊", "海山市新城区接诊"):
            project = survey("位于海山市新城区。\n" + USES.replace("接诊", name))
            with self.subTest(name=name), self.assertRaisesRegex(Denied, "disclosure_denied"):
                launch("check", {"project": project}, design=True)

    def test_supplements_cannot_restore_the_district_or_an_address(self):
        from core.project_view import verified_view
        project = survey("拟在海山市新城区新建医院。")
        digest = fingerprint(launch("view", {"project": project}))
        extra = [dict(version=2, text="新城区规划建设。")]
        visible = verified_view(project | dict(supplements=extra), digest)
        self.assertNotIn("新城区", visible["supplements"][0]["text"])
        self.assertIn("新城区", extra[0]["text"])
        for address in ("青松大街66号", "青松路甲12号", "青松街 １６ 号"):
            with self.subTest(address=address), self.assertRaisesRegex(Denied, "disclosure_denied"):
                launch("check", {"project": survey("拟在海山市新城区"+address+"新建医院。")}, design=True)

    def test_proposal_correction_names_only_the_field_and_category(self):
        from test_agents_commission import NativeTurns
        from test_commission_tables import SCALE, USES
        case = NativeTurns()
        self.addCleanup(case.doCleanups)
        project = survey(SCALE + "\n" + USES)
        case.start(project)
        _, catalog, _ = assemble()
        digest = fingerprint(launch("view", {"project": project}))
        _, case.access = design_review(catalog, project_view=digest)
        case.wires = policies(case.roles, case.prompts, case.access, project, reads=case.session.reads)
        case.parent = case.current(case.parent)
        frame = case.child("Analyst")
        record = case.call(frame, "plan_demand", {"proposals": [dict(department="未经核准的科名", hours=8)]})
        raw = case.raw(case.current(frame, record))
        self.assertNotIn("未经核准的科名", raw.decode())
        feedback = decode(decode(raw)["messages"][1]["content"])["receipts"][0]
        self.assertEqual(feedback["category"], "invalid_proposal")
        self.assertEqual(feedback["details"], [{"path":"proposals[0].department", "code":"unknown_department"}])
