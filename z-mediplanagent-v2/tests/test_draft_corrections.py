"""Versioned corrections through the Analyst tools, without a model request."""
from core.validation import InvalidArguments
from test_agents_batches import grouped, plan
from test_agents_commission import NativeTurns
from test_core_feedback import trip
from test_core_outbound import specimen


class DraftCorrections(NativeTurns):
    def setUp(self):
        self.start(specimen() | {"commission": "门诊应提供接诊、等候。"})
        self.frame = self.child("Analyst")

    def submit(self, args, name="audit_program"):
        record = self.call(self.frame, name, args)
        self.frame = self.current(self.frame, record)
        return record["result"], self.visible(self.frame)[0]

    def test_assumptions_only_replace_the_list_and_keep_the_rooms_for_publication(self):
        original = plan()
        self.submit(original)
        change = dict(project_version=1, draft_version=1, assumptions=["工时及服务效率按试算值，待核。"])
        saved, ctx = self.submit(change)
        self.assertEqual(saved["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"], original | {"assumptions": change["assumptions"]})
        stale, ctx = self.submit(change)
        self.assertEqual(stale["error"], "stale_version")
        self.assertEqual(ctx["versions"]["draft"], 2)
        repeated, _ = self.submit(change | {"draft_version": 2})
        self.assertEqual(repeated["published"], {})
        published, _ = self.submit(trip("l", "r") | {"draft_version": 2}, "publish_brief")
        self.assertEqual(published["published"], {"brief": 1})

    def test_assumptions_cannot_skip_version_or_evidence_checks(self):
        self.submit(plan())
        with self.assertRaises(InvalidArguments):
            self.call(self.frame, "audit_program", dict(project_version=1, assumptions=["待核"]))
        with self.assertRaises(InvalidArguments):
            self.call(self.frame, "audit_program", dict(project_version=1, draft_version=1))
        rejected, ctx = self.submit(dict(project_version=1, draft_version=1, assumptions=[]))
        self.assertEqual(rejected["error"], "unbalanced_program")
        self.assertEqual(ctx["data"]["draft"], plan())

    def test_change_service_rate_units_and_keep_omitted_values(self):
        original = plan()
        self.submit(original)
        row = original["basis"]["departments"][0].copy()
        del row["minutes"]
        row["hourly_per_position"] = 5
        saved, ctx = self.submit(dict(project_version=1, draft_version=1,
                                      basis=dict(source="试算", departments=[row])))
        self.assertEqual(saved["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"]["basis"]["departments"], [row])
        self.assertEqual(saved["output"]["audit"]["departments"][0]["minutes"], 12)
        del row["hourly_per_position"], row["daily"]
        row["minutes"] = 10
        saved, ctx = self.submit(dict(project_version=1, draft_version=2,
                                      basis=dict(source="试算", departments=[row])))
        self.assertEqual(saved["published"], {"draft": 3})
        self.assertEqual(ctx["data"]["draft"]["basis"]["departments"], [row | {"daily": 64}])

    def test_rate_change_requires_review_until_assumptions_are_updated(self):
        original = plan()
        self.submit(original)
        row = original["basis"]["departments"][0].copy()
        del row["minutes"]
        row["hourly_per_position"] = 5
        change = dict(project_version=1, draft_version=1, basis=dict(source="试算", departments=[row]))
        saved, ctx = self.submit(change)
        self.assertEqual(saved["published"], {"draft": 2})
        issue = dict(path="assumptions", code="missing_evidence")
        self.assertIn(issue, saved["output"]["audit"]["issues"])
        self.assertEqual(saved["output"]["stations"], {})
        self.assertIn(issue, ctx["receipts"][0]["details"])
        revised, _ = self.submit(change | dict(draft_version=2, basis=dict(source="修订说明", departments=[row]),
                                              assumptions=original["assumptions"]))
        self.assertEqual(revised["published"], {"draft": 3})
        self.assertIn(issue, revised["output"]["audit"]["issues"])
        for tool, args in (("journey_stations", {}), ("publish_brief", trip("l", "r"))):
            rejected, ctx = self.submit(args | dict(draft_version=3), tool)
            self.assertEqual(rejected["error"], "unbalanced_program")
            self.assertEqual(ctx["versions"]["brief"], 0)
        corrected, _ = self.submit(dict(project_version=1, draft_version=3,
                                        assumptions=["按单次十二分钟试算，每工位每小时接诊五人，待核。"]))
        self.assertEqual(corrected["output"]["audit"]["issues"], [])
        published, _ = self.submit(trip("l", "r") | dict(draft_version=4), "publish_brief")
        self.assertEqual(published["published"], {"brief": 1})

    def test_equal_rate_conversion_does_not_require_review_but_changed_hours_do(self):
        original = plan()
        self.submit(original)
        row = original["basis"]["departments"][0].copy()
        del row["minutes"]
        row["hourly_per_position"] = 4
        equivalent, _ = self.submit(dict(project_version=1, draft_version=1,
                                         basis=dict(source="试算", departments=[row])))
        self.assertEqual(equivalent["output"]["audit"]["issues"], [])
        longer, _ = self.submit(dict(project_version=1, draft_version=2,
                                     basis=dict(source="试算", departments=[row | dict(hours=9)])))
        self.assertEqual(longer["published"], {"draft": 3})
        self.assertIn(dict(path="assumptions", code="missing_evidence"), longer["output"]["audit"]["issues"])
        short, ctx = self.submit(dict(project_version=1, draft_version=3, assumptions=["按六小时开诊试算，待核。"],
                                      basis=dict(source="试算", departments=[row | dict(hours=6)])))
        self.assertIn("daily_shortage", {issue["code"] for issue in short["output"]["issues"]})
        self.assertEqual(ctx["versions"]["draft"], 3)

    def test_switch_between_daily_counts_and_shares_against_the_floor_total(self):
        original = grouped(2, 4)
        self.submit(original)
        rows = original["basis"]["departments"]
        shares = []
        for row, share in zip(rows, (.25, .75)):
            updated = row | {"daily_share": share}
            del updated["daily"]
            shares.append(updated)
        saved, ctx = self.submit(dict(project_version=1, draft_version=1,
                                      basis=dict(source="试算", departments=shares)))
        self.assertEqual(saved["published"], {"draft": 2})
        self.assertEqual(ctx["data"]["draft"]["basis"]["departments"], shares)
        self.assertEqual([x["daily"] for x in saved["output"]["audit"]["departments"]], [32, 96])
        saved, ctx = self.submit(dict(project_version=1, draft_version=2,
                                      basis=dict(source="试算", departments=rows)))
        self.assertEqual(saved["published"], {"draft": 3})
        self.assertEqual(ctx["data"]["draft"]["basis"]["departments"], rows)

    def test_explicitly_inconsistent_pairs_still_fail_without_changing_the_draft(self):
        original = plan()
        self.submit(original)
        row = original["basis"]["departments"][0]
        for update, issue in ((dict(hourly_per_position=5), "reciprocal_mismatch"),
                              (dict(daily_share=.5), "share_mismatch")):
            with self.subTest(issue=issue):
                result, ctx = self.submit(dict(project_version=1, draft_version=1,
                                               basis=dict(source="试算", departments=[row | update])))
                self.assertIn(issue, {i["code"] for i in result["output"]["issues"]})
                self.assertEqual(ctx["data"]["draft"], original)
                self.assertEqual(ctx["versions"]["draft"], 1)
