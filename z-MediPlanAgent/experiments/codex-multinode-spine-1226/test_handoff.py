"""Check the actual registered provisional witness, without upgrading its scope."""
import json
import os
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]/"workspace"/"acceptance"/HERE.name


class Handoff(unittest.TestCase):
    def test_assigned_hosts_with_actual_clinical_members(self):
        base = json.loads((ROOT/"first-control-193/study.json").read_bytes())
        current = json.loads((ROOT/os.getenv("SPINE_TRIAL","projected-distribute-193")/"study.json").read_bytes())
        trial = current["geometry_trial"]
        self.assertEqual(trial["control"],base["geometry_trial"]["control"])
        part = trial["search"]["events"][0]["position"]["partition"]
        network = current["compiled"]["staff_network"]
        cap = part["joint_macro"]["capacity_refinement"]
        proof = cap["joint_receivers"]["witness"]
        self.assertIn("state",proof)
        self.assertTrue(set(network["nodes"]) <= set(proof["boxes"]))
        self.assertTrue(set(network["skeleton"]) <= set(proof["boxes"]))
        self.assertEqual(set(proof["gates"]),{"gate/"+k for k in network["anchors"]})
        specs = current["compiled"]["problem"]["rooms"]
        seen = {specs[k]["service"] for k in proof["boxes"] if k in specs and specs[k]["kind"]=="consultation"}
        self.assertGreaterEqual(len(seen),2)
        self.assertLessEqual(proof["deterministic"] + sum(e["witness"]["deterministic"] for e in cap["events"])
            + part["deterministic_local"],5.61)
        for gate, row in proof["gates"].items():
            self.assertLessEqual(abs(row[0]-network["anchors"][gate[5:]][1-row[1]%2]),network["pitch"]+1e-6)


if __name__=="__main__":
    unittest.main()
