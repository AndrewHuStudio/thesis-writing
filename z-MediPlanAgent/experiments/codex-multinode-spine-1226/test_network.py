"""Public receipt invariants for the pre-layout handoff and exact expansion."""
import sys
from pathlib import Path
import unittest
import networkx as nx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "codex-group-joint-1226"))
from baseline import inputs
sys.path.insert(0, str(HERE))
from layout_engine.clinical_routes import clinical_witness


class Contract(unittest.TestCase):
    def test_registered_graph_survives_network_contraction(self):
        for n in (193, 46, 80):
            p, original = inputs(n)
            before = original["graph"]
            from network import propose, expand
            intent = propose(p, original)
            d = expand(original, intent)
            g = d["graph"]
            root, ids = intent["root"], set(intent["nodes"])
            self.assertGreater(len(ids), 1)
            self.assertTrue(set(p["rooms"]) <= g["nodes"].keys())
            self.assertEqual(g["nodes"].keys() - before["nodes"].keys(), ids - {root})
            transport = nx.Graph()
            recovered = []
            for e in g["relations"]:
                if {e["a"], e["b"]} <= ids:
                    self.assertEqual((e["type"],e["roles"],e["level"]), ("open",["staff"],"must"))
                    transport.add_edge(e["a"],e["b"])
                    continue
                if "clinical_route" in e:
                    self.assertTrue(clinical_witness(g,e))
                if e["type"] in ("interface", "window"):
                    self.assertIn(e, before["relations"])
                recovered.append(e | {k:root for k in ("a","b") if e[k] in ids})
            self.assertEqual(recovered, before["relations"])
            self.assertEqual(set(transport), ids)
            self.assertTrue(nx.is_connected(transport))
            self.assertTrue(all(intent["nodes"].values()))


if __name__ == "__main__":
    unittest.main()
