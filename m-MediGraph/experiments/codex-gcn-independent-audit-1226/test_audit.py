"""Small deterministic tests for propagation, ties, sampling and candidate export semantics."""
import unittest

import numpy as np
import torch

from evaluate import paired, record
from pair_model import build_field, convolve
from topology import build_graph, validate_graph, STATUS


class PairPropagationTest(unittest.TestCase):
    def setUp(self):
        self.types = ["consultation", "hall", "corridor", "triage", "treatment"]
        self.logit = torch.tensor([[0., 1., .4, -2., .2], [1., 0., .8, -.4, .2],
                                   [.4, .8, 0., .8, .5], [-2., -.4, .8, 0., -.6],
                                   [.2, .2, .5, -.6, 0.]])
        self.dep = torch.zeros_like(self.logit)
        self.dep[0, 2] = self.dep[2, 0] = 1
        self.coop = torch.zeros_like(self.logit)
        self.coop[1, 4] = self.coop[4, 1] = .75
        self.q = torch.arange(25).view(5, 5).float()/25
        self.field = build_field(self.logit, self.dep, self.coop, self.types)

    def test_excludes_query_and_uses_third_room(self):
        full = convolve(self.field, self.q, "PairGCN")
        s = self.logit.clone()
        s[0, 1] = s[1, 0] = -8.
        field = build_field(s, self.dep, self.coop, self.types)
        q = self.q.clone()
        q[:2] = -1
        actual = convolve(field, q, "PairGCN")
        torch.testing.assert_close(full[:, 0, 1], actual[:, 0, 1])
        torch.testing.assert_close(full[:, 1, 0], actual[:, 1, 0])
        self.assertAlmostEqual(float(full[0, 0, 1]), float(self.q[2, 0]*s[2, 1].sigmoid()))
        self.assertEqual(float(full[1, 0, 1]), 0)
        self.assertEqual(float(full[0, 0, 2]), 0)

    def test_off_identity_and_traffic_only(self):
        off = convolve(self.field, self.q, "Off")
        self.assertTrue(torch.equal(off, convolve(self.field, self.q, "ContextMLP")))
        full = convolve(self.field, self.q, "PairGCN")
        no_traffic = convolve(self.field, self.q, "NoTraffic")
        self.assertTrue(torch.equal(off[2], no_traffic[2]))
        self.assertFalse(torch.equal(full[2], no_traffic[2]))
        self.assertTrue(torch.equal(full[[0, 1, 3, 4]], no_traffic[[0, 1, 3, 4]]))
        unit = torch.ones_like(self.q)
        torch.testing.assert_close(convolve(self.field, unit, "PairGCN"), self.field.path)

    def test_order_equivariance_with_ties(self):
        order = torch.tensor([3, 4, 2, 0, 1])
        x = [a[order][:, order] for a in (self.logit, self.dep, self.coop)]
        changed = build_field(*x, [self.types[j] for j in order])
        original = convolve(self.field, self.q, "PairGCN")
        torch.testing.assert_close(original[:, order][:, :, order], convolve(changed, self.q[order], "PairGCN"))

    def test_two_rooms_no_possible_third(self):
        f = build_field(self.logit[:2, :2], self.dep[:2, :2], self.coop[:2, :2], self.types[:2])
        for mode in ("PairGCN", "ContextMLP"):
            self.assertTrue((convolve(f, self.q[:2], mode)[:, 0, 1] == 0).all())


class AuditTest(unittest.TestCase):
    def test_unknown_and_fractional_ties(self):
        pairs = np.stack(np.triu_indices(4, 1), axis=1)
        r = record(np.array([1, -1, 0, 0, -1, 1]), np.ones(6), pairs, 4, 1)
        for key in ("tp", "fp", "unknown"):
            self.assertAlmostEqual(r[key], 4/3)
        self.assertEqual(r["covered"], 4.)

    def test_resample_sources_not_plans_or_seeds(self):
        def rows(x):
            return [dict(source=source, seed=k, pos=1, n=5, **{"4": {"tp": x, "covered": 4}})
                    for source in ("a", "a", "b") for k in range(3)]
        r = paired(rows(1), rows(0), 4, False)
        self.assertEqual(r["n_sources"], 2)
        self.assertEqual(r["recall"]["ci95"], [1., 1.])

    def test_suggestion_not_a_door(self):
        doc = dict(sample_id="30", rooms={"a": {}, "b": {}}, semantic_completion={},
                   room_edges=[], virtual_nodes=[dict(id="dept")],
                   hierarchy_edges=[dict(source="a", target="dept")])
        ids = np.array(["a", "b"])
        ij, s, idx = np.array([[0, 1]]), np.array([1.]), np.array([0])
        g = build_graph(doc, ids, ij, s, idx, idx, idx, ["global_core"], {})
        validate_graph(g, ids, ij, s, idx, idx)
        self.assertEqual(g["rooms"][0]["prior_group_ids"], ["dept"])
        self.assertFalse(g["hard_constraints"]["provided"])
        self.assertEqual(g["candidates"][0]["status"], STATUS)
        g["candidates"][0]["status"] = "required"
        with self.assertRaises(ValueError):
            validate_graph(g, ids, ij, s, idx, idx)


if __name__ == "__main__":
    unittest.main()
