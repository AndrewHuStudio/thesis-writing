"""A declared room count can be compared with a reference without changing the brief."""
from copy import deepcopy
import unittest

from services.documents.room_reference import room_rate_reference, room_rate_reviews


class RoomReference(unittest.TestCase):
    def setUp(self):
        self.row = dict(scope="commentary", text="单间诊室日均诊疗人次可按 50人次/(d·间) ～ 70人次/(d·间)")
        self.rooms = [
            dict(id="a", department="内科", positions=1),
            dict(id="b", department="内科", positions=1),
            dict(id="w", department="内科", positions=0),
            dict(id="s", department="外科", positions=1),
        ]
        self.decision = dict(decision="apply", field="count", evidence_id="ref",
                             room_ids=["b", "a"], value=2, unit="间")
        self.basis = dict(departments=[dict(department="内科", daily=120),
                                       dict(department="外科", daily=60)], decisions=[self.decision])

    def review(self):
        return room_rate_reviews(self.basis, self.rooms, {"ref": self.row})

    def test_review_only_reports_advisory_comparison_for_the_cited_department(self):
        original = deepcopy((self.basis, self.rooms, self.row))
        self.assertEqual(self.review(), [
            dict(decision_index=0, planned_rooms=2, positions=2, daily_rooms=[2, 3], comparison="within")])
        self.assertEqual((self.basis, self.rooms, self.row), original)

    def test_daily_room_count_does_not_replace_positions_or_select_a_design(self):
        self.rooms[0]["positions"] = 4
        self.basis["departments"][0]["daily"] = 140.01
        self.basis["decisions"] = [
            dict(self.decision, decision="reject"), self.decision,
            dict(self.decision, decision="pending"), dict(self.decision, field="assumption"),
            dict(self.decision, room_ids=["s"], value=1)]
        self.assertEqual(self.review(), [
            dict(decision_index=1, planned_rooms=2, positions=5, daily_rooms=[3, 3], comparison="below"),
            dict(decision_index=4, planned_rooms=1, positions=1, daily_rooms=[1, 2], comparison="within")])
        self.basis["departments"][0]["daily"] = 49
        self.assertEqual(self.review()[0]["comparison"], "above")
        self.basis["departments"][0]["daily"] = 100
        self.assertEqual(self.review()[0]["comparison"], "within")

    def test_partial_cross_department_or_repeated_room_sets_do_not_identify_a_pool(self):
        for ids in ([], ["a"], ["a", "s"], ["a", "b", "w"], ["a", "b", "b"], ["a", "unknown"]):
            with self.subTest(ids=ids):
                self.decision.update(room_ids=ids, value=len(ids))
                self.assertEqual(self.review(), [])

    def test_ambiguous_demand_does_not_fall_back_to_the_floor_total(self):
        self.basis["daily"] = 180
        self.basis["departments"][0] = dict(department="内科", daily_share=0.5)
        self.assertEqual(self.review(), [])
        self.basis["departments"].extend([dict(department="内科", daily=80), dict(department="内科", daily=90)])
        self.assertEqual(self.review(), [])

    def test_only_one_applicable_range_may_supply_the_comparison(self):
        self.assertEqual(room_rate_reference(self.row, None), {"visits_per_room_day": [50, 70]})
        self.assertEqual(room_rate_reviews(self.basis, self.rooms, {}), [])
        original = self.row
        for row in (dict(original, scope="caption"), dict(original, text="缺少日均率"),
                    dict(original, text=original["text"] * 2), dict(original, text=original["text"].replace("50", "80")),
                    dict(original, text=original["text"].replace("50", "0"))):
            with self.subTest(row=row):
                self.row = row
                self.assertEqual(self.review(), [])
