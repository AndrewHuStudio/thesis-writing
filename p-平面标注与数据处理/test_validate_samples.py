import unittest
from pathlib import Path

import validate_samples as validator


class ValidationTests(unittest.TestCase):
    def test_complete_pool(self):
        self.assertEqual(validator.validate(), (110, 10523, 10355))

    def test_courtyard_records_match_review(self):
        rows = validator.read(validator.BASE / "样本索引.json")["samples"]
        archive = validator.BASE / "版本档案/courtyard-audit-v1-20261226"
        expected = {
            "review": validator.read(archive / "review-ledger.json"),
            "patch": validator.read(archive / "candidate-overlay.json")["patch"],
        }
        for row in rows:
            actual = validator.read(validator.BASE / row["data_dir"] / "庭院复核.json")
            for field, records in expected.items():
                selected = [r for r in records if r["sample_id"] == row["sample_id"]]
                self.assertEqual(actual[field], selected)

    def test_duplicate_group_assignment(self):
        with self.assertRaises(ValueError):
            validator.membership({"G001": ["01"], "G002": ["01"]})

    def test_duplicate_room(self):
        with self.assertRaises(ValueError):
            validator.ids([{"id": "S001"}, {"id": "S001"}], "id", "01")

    def test_wrong_split(self):
        sample = validator.read(validator.BASE / "样本索引.json")["samples"][0]
        changed = dict(sample, partition="wrong")
        with self.assertRaisesRegex(ValueError, "partition"):
            validator.check_layers(changed, validator.read(validator.BASE / sample["files"]["annotation"]))

    def test_hash_accepts_only_line_ending_variance(self):
        expected = validator.sha256(b"a\nb").hexdigest()
        validator.verify_hash(b"a\r\nb", expected, Path("a.md"))
        with self.assertRaises(ValueError):
            validator.verify_hash(b"a\r\nc", expected, Path("a.md"))


if __name__ == "__main__":
    unittest.main()
