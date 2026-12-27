import unittest
import numpy as np
import torch

import design_graph as dg


class RelationsTest(unittest.TestCase):
    def test_no_layout_recovery(self):
        a, b = dg.anonymous([dict(space_id="1", type="corridor", name="药房东侧走廊11",
                                  scope="emergency", functional_zone="Z01", door=True,
                                  group="G2", centroid=[8, 11]),
                             dict(space_id="9", type="corridor", name="儿科医护通道3")])
        self.assertEqual(a, dict(b, space_id="1"))
        self.assertEqual(a['scope'], 'unknown')
        self.assertNotIn('door', a)
        self.assertFalse(dg.org.roles(a) & {'pharmacy', 'staff', 'child'})

    def test_evidence_is_not_an_access_graph(self):
        # Three actual co-membership sources, no access labels at all.
        types = ["consultation", "nurse_station", "consultation", "unknown"]
        obs = [["a"], ["a"], ["b"], []]
        sources = {str(i): str(i) for i in range(4)}
        donors = {str(i): dg.regions(types, obs) for i in range(3)}
        with self.assertRaises(ValueError):
            dg.fit_links(donors, sources, list(donors), ["0"])
        prior = dg.fit_links(donors, sources, list(donors), ["3"])
        a = dg.propose(types, prior)
        self.assertGreater(a[0, 0, 1], 0)
        self.assertTrue(np.array_equal(a[:, 0, 1], a[:, 2, 1]))
        self.assertFalse(a[:, 3].any())
        self.assertFalse(np.diagonal(a, axis1=1, axis2=2).any())
        self.assertTrue(np.array_equal(a, dg.propose(types[::-1], prior)[:, ::-1, ::-1]))
        # Duplicate floors of one source must not pass the support threshold.
        sources["2"] = "0"
        p = dg.fit_links(donors, sources, list(donors), ["3"])
        self.assertFalse(dg.propose(types, p).any())

    def test_gate_only_changes_active_rooms_and_off_is_matched(self):
        from local_model import TypedGCN
        w = np.zeros((5, 3, 3), np.float32)
        w[0, 0, 1] = w[0, 1, 0] = .5
        w[2, 0, 1] = w[2, 1, 0] = .25
        ctx = dg.C.OLD.Context(np.zeros((3, 3, 47)))
        dg.attach_edges(ctx, w)
        m = TypedGCN()
        x = torch.arange(3.).view(-1, 1).repeat(1, 64)
        y = m.prop(x, ctx)
        self.assertTrue(torch.equal(y[2], x[2]))
        self.assertTrue(0 < y[0, 0] < .3)
        m.arm = "Off"
        self.assertTrue(torch.equal(m.prop(x, ctx), x))
        ref = dg.S.mk("SoftMLP")
        ref.load_state_dict({k: v for k, v in m.state_dict().items() if k in ref.state_dict()})
        ctx.softbits = torch.zeros((3, 3, 8))
        ids = torch.tensor([[0, 1], [1, 2]])
        f = torch.rand(3, 165)
        self.assertTrue(torch.equal(m(f, (None, ctx), ids), ref(f, (None, ctx), ids.flip(1))))

    def test_whole_floor_region_is_not_special_affinity(self):
        types = ["consultation", "hall", "triage"]
        src = dict(enumerate("abcd"))
        donors = {i: dg.regions(types, [["all"]] * 3) for i in range(3)}
        prior = dg.fit_links(donors, src, range(3), [3])
        self.assertFalse(dg.propose(types, prior).any())

    def test_local_shuffle_does_not_relabel_instances(self):
        from replay_study import shuffle_by_use
        a = np.zeros((5, 3, 3), np.float32)
        a[0, 0, 1:] = a[0, 1:, 0] = .75
        types = ["hall", "consultation", "consultation"]
        w = shuffle_by_use(a, types)
        self.assertFalse(w[0].any())
        self.assertTrue(np.array_equal(w.sum(0), a.sum(0)))
        self.assertTrue(np.array_equal(w[:, 0, 1], w[:, 0, 2]))
        self.assertTrue(np.array_equal(w, shuffle_by_use(a[:, ::-1, ::-1], types[::-1])[:, ::-1, ::-1]))

    def test_doors_windows_and_restricted_paths_are_not_graph_messages(self):
        import brief_graph
        from brief_probe import overlay
        data = brief_graph.teaching_graph()
        w, used = overlay(data, "brief")
        self.assertTrue({"R013", "R021", "R022", "R024"}.isdisjoint(used))
        ids = {r["room_id"]: i for i, r in enumerate(data["rooms"])}
        self.assertTrue(w[1, ids["M05"], ids["M01"]] > 0)
        self.assertEqual(w[2, ids["M08"], ids["M06"]], 0.)
        self.assertEqual(w[2, ids["L02"], ids["L03"]], 0.)
        self.assertTrue(w[2, ids["E04"], ids["I02"]] > 0)
        self.assertEqual(w[4, ids["E04"], ids["I02"]], 0.)
        self.assertNotIn("R014", used)
