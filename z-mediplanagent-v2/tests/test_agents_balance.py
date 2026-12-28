from copy import deepcopy
import unittest

from agents.analyst.balance import audit


def load_row(dept, first, daily, minutes):
    return dict(department=dept, first_peak=first, daily=daily, minutes=minutes, source="工时记录")


def room(key, dept, positions):
    return dict(id=key, department=dept, positions=positions)


class Balance(unittest.TestCase):
    def setUp(self):
        self.basis = dict(first_peak=15, daily=120,
                          departments=[load_row("甲", 5, 60, 12), load_row("乙", 10, 60, 6)])
        self.rooms = [room("A", "甲", 1), room("B", "乙", 1)]

    def test_per_department_without_pooling_or_input_changes(self):
        self.rooms[0]["positions"] = 4
        self.rooms[1]["positions"] = 0
        original = deepcopy((self.basis, self.rooms))
        report = audit(self.basis, self.rooms)
        self.assertEqual(original, (self.basis, self.rooms))
        self.assertEqual(report["issues"][0]["department"], "乙")
        self.assertEqual(report["issues"][0]["shortfall"], 10)
        self.assertEqual(report["departments"][0]["hourly_per_position"], 5)

    def test_other_peak_counts_for_load_not_first_arrivals(self):
        self.basis["departments"][0]["other_peak"] = 2
        self.rooms[0]["positions"] = 2
        result = audit(self.basis, self.rooms)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["departments"][0]["required_positions"], 2)
        self.assertEqual(result["first_peak"], 15)

    def test_report_all_disagreements_and_missing_values(self):
        first, second = self.basis["departments"]
        first.update(hourly_per_position=6, daily=61)
        second.pop("minutes")
        second["first_peak"] = 9
        result = audit(self.basis, self.rooms)
        paths = {issue["path"] for issue in result["issues"]}
        self.assertTrue({"departments[0].hourly_per_position", "departments[1].minutes",
                         "daily", "first_peak"} <= paths)

    def test_rate_alone_and_exact_daily_shares(self):
        for row in self.basis["departments"]:
            del row["daily"]
            row["daily_share"] = .5
        row = self.basis["departments"][0]
        row.pop("minutes")
        row["hourly_per_position"] = 5
        report = audit(self.basis, self.rooms)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["departments"][0]["minutes"], 12)
        self.assertEqual(report["departments"][0]["daily"], 60)
        row["daily_share"] = .49
        self.assertTrue(audit(self.basis, self.rooms)["issues"])

    def test_sufficient_peak_does_not_hide_daily_shortage(self):
        self.basis["departments"][0]["hours"] = 8
        result = audit(self.basis, self.rooms)
        self.assertEqual(result["issues"], [
            dict(path="departments[0].daily", code="daily_shortage", owner="Analyst",
                 department="甲", shortfall=20)])
        self.assertEqual(result["departments"][0]["required_positions"], 2)
        self.basis["departments"][0].update(hours=12, daily_share=.4)
        mismatch = audit(self.basis, self.rooms)["issues"][0]
        self.assertEqual((mismatch["actual"], mismatch["expected"]), (60, 48))

    def test_invalid_numbers_not_zero_or_true(self):
        for value in [None, 0, True, float("inf"), -1, "2"]:
            with self.subTest(value=value):
                self.basis["departments"][0]["minutes"] = value
                self.assertTrue(audit(self.basis, self.rooms)["issues"])
