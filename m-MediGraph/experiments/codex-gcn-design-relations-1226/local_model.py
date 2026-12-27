"""Single change to the prior SoftNet: how a hidden state reads its local neighbors."""
from design_graph import S, KINDS, org, torch, prev
from evaluation.ranking_diagnostics import budget_counts, summarize_budget


class TypedGCN(S.SoftNet):
    def __init__(self, arm="TypedGCN"):
        super().__init__(arm)
        self.type_gate = torch.nn.Parameter(torch.zeros(len(KINDS)))

    def prop(self, h, ctx):
        if self.arm == "Off":
            return h
        gate = .6 * self.type_gate.sigmoid()
        if self.arm == "Permuted":
            # Fixed derangement of role-to-gate correspondence. Topology, strengths, decoder
            # inputs, degrees, and exchange classes are preserved, including every tie.
            gate = gate.roll(1)
        elif self.arm != "TypedGCN":
            raise ValueError(self.arm)
        delta = ctx.norm @ h - ctx.mass * h
        return h + (gate[:, None, None] * delta).sum(0) / ctx.active


def make(arm):
    if arm == "Frequency":
        return org.InventoryFrequency()
    if arm in ("InventoryMLP", "MatchedMLP", "OriginalGCN"):
        return S.mk("SoftGCN" if arm == "OriginalGCN" else "SoftMLP")
    if arm in ("TypedGCN", "Off", "Permuted"):
        return TypedGCN(arm)
    raise ValueError(arm)


class Validation4N(prev.Ranking):
    def quick(self, predictions):
        return summarize_budget([budget_counts(b, lab, prior, score, 4.)
                                 for b, _, lab, prior, score in self._rows(predictions)])
