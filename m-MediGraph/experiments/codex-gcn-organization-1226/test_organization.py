import unittest

import numpy as np

import organization as org


class DesignInventoryTests(unittest.TestCase):
    def test_only_purpose_and_service_words_specify_roles(self):
        rows = [
            dict(space_id="r", name="儿科候诊及医护通道1", type="corridor",
                 primary_organization_id="wrong", functional_zone="Z09", level="functional_block"),
            dict(space_id="s", name="儿科候诊及医护通道2", type="corridor"),
            dict(space_id="u", name="药房北侧医护走廊", type="corridor"),
        ]
        a, b, c = org.inventory(rows)
        self.assertEqual(a, dict(b, space_id="r"))
        self.assertEqual(a["scope"], "unknown")
        self.assertNotIn("primary_organization_id", a)
        self.assertTrue({"child", "wait", "staff", "traffic"} <= org.roles(a))
        self.assertNotIn("pharmacy", org.roles(c))
        self.assertIn("staff", org.roles(c))

    def test_donor_sources_cannot_include_recipient(self):
        with self.assertRaises(ValueError):
            org.fit_prior({"a": {}, "b": {}}, {"a": "one", "b": "one"}, ["a"], ["b"])

    def test_no_arbitrary_choice_between_anonymous_recipients(self):
        rows = org.inventory([dict(type=t, space_id=str(i), name=name)
                              for i, (t, name) in enumerate([("corridor", "通道")] +
                                                           [("consultation", "诊室")] * 10)])
        # Three donors have the same observed role distribution, without a room assignment.
        prior = dict(nodes={}, pairs={("consultation", "corridor"): [1, 0.8, 0.2, 0.1, 3]})
        a, q = org.describe(rows, prior, np.ones((11, 11)))
        self.assertGreater(q[0, 1, 1], 0)
        np.testing.assert_array_equal(q[0, 1:], np.repeat(q[0, 1:2], 10, axis=0))
        b, w = org.describe(list(reversed(rows)), prior, np.ones((11, 11)))
        np.testing.assert_array_equal(a, b[::-1])
        np.testing.assert_array_equal(q, w[::-1, ::-1])
        self.assertTrue(np.all(q[1:, 1:, 6] == 0))
        self.assertTrue(np.all(q == q.transpose(1, 0, 2)))

    def test_shared_technical_service_does_not_require_same_department(self):
        rows = org.inventory([dict(space_id="1", name="儿科诊室", type="consultation"),
                              dict(space_id="2", name="影像检查", type="imaging")])
        prior = dict(nodes={}, pairs={("consultation", "imaging"): [.4, .1, .9, .3, 4]})
        _, q = org.describe(rows, prior, np.ones((2, 2)))
        self.assertEqual(q[0, 1, 5], 0)
        self.assertGreater(q[0, 1, 6], 0)

    def test_fractional_proposals_use_no_row_order(self):
        rows = org.inventory([dict(type=t, space_id=str(i), name=name)
                              for i, (t, name) in enumerate([("corridor", "通道")] * 5 +
                                                           [("consultation", "诊室")] * 5)])
        prior = dict(nodes={}, pairs={("consultation", "corridor"): [1, 1, 0, 0, 5]})
        _, q = org.describe(rows, prior, np.zeros((10, 10)))
        # 25 identical candidates for 20 slots, affinity = (1/sqrt(25)) / 2.
        np.testing.assert_allclose(q[:5, 5:, 6]**2, .08, rtol=1e-6)

    def test_real_design_ids_are_only_join_keys(self):
        import run_study as study
        from torch import load
        run = org.HERE/"run02"
        request = org.read(org.HERE/"brief.json")
        ref = org.read(run/"Topology-brief-116.json")
        evidence = org.read(org.HERE/"brief-evidence.json")
        ids = sorted(s["id"] for s in request["spaces"])
        change = dict(zip(ids, reversed(ids)))
        request["spaces"] = [dict(s, id=change[s["id"]]) for s in reversed(request["spaces"])]
        b, _, _, _ = study.design_batch(run, request, evidence)
        values = []
        for seed in study.SEEDS:
            net = study.make("OrgMLP")
            net.load_state_dict(load(run/f"fold0/OrgMLP_{seed}.pt", weights_only=True))
            ij, s = study.score_candidate_chunks(net.eval(), b)
            values.append(org.tie_scores(s, b)[0].numpy())
        scores = np.mean(values, axis=0, dtype=np.float64)
        weights, _, _, _ = org.rank_weights(scores, 464)
        pairs = {frozenset(change[b.plan.space_ids[i]] for i in ij[k].tolist()): (scores[k], weights[k])
                 for k in np.flatnonzero(weights > 0)}
        original = {frozenset([v["from_id"], v["to_id"]]): (v["logit"], v["cutoff_selection_weight"])
                    for v in ref["candidates"]}
        self.assertEqual(pairs.keys(), original.keys())
        for key, (score, mass) in pairs.items():
            self.assertAlmostEqual(score, original[key][0], delta=1e-5)
            self.assertEqual(mass, original[key][1])
        self.assertAlmostEqual(sum(v[1] for v in pairs.values()), 464)
