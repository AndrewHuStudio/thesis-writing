"""One relation-specific convolution on ordered room pairs, with shared residual controls."""
from dataclasses import dataclass

import torch
from torch import nn

CHANNELS = ("department", "cooperation", "circulation", "public_service", "other")
ARMS = ("BaseMLP", "ContextMLP", "PairGCN")
R = len(CHANNELS)
TRAFFIC = {"corridor", "vertical_core", "entrance", "vestibule"}
PUBLIC = {"hall", "registration", "triage", "service", "pharmacy_counter", "waiting"}
COOP = {"room:business", "room:clinical_workflow", "room:public_service",
        "room:staff_support", "room:logistics"}


@dataclass
class Field:
    logits: torch.Tensor
    soft: torch.Tensor
    links: torch.Tensor
    scale: torch.Tensor
    path: torch.Tensor
    descriptors: torch.Tensor


def build_field(logits, department, cooperation, types):
    """A[r,i,k] sends (k,j) to (i,j). Neither i nor j can act as intermediary k."""
    n = len(types)
    assert logits.shape == (n, n) and torch.equal(logits, logits.T)
    assert torch.isfinite(logits).all()
    soft = logits.sigmoid().fill_diagonal_(0)
    traffic = torch.tensor([t in TRAFFIC for t in types])
    public = torch.tensor([t in PUBLIC for t in types])
    groups = [traffic, public, ~(traffic | public)]
    # Specific relations can overlap a purpose channel. Each has its own normalization.
    a = torch.stack([department.float(), cooperation.float()] +
                    [soft.square() * g[None, :] for g in groups])
    a.diagonal(dim1=1, dim2=2).zero_()
    # Remove j from each denominator. Floor protects weak and empty neighborhoods.
    mass = (a.sum(2, keepdim=True) - a).clamp_min(0)
    scale = mass.clamp_min(1).reciprocal()
    path = (a @ soft) * scale
    # Direction-specific fixed statistics. Symmetric summaries are made in the decoder.
    descriptors = torch.cat([path, torch.log1p(mass) / 5], dim=0).permute(1, 2, 0).contiguous()
    return Field(logits, soft, a, scale, path, descriptors)


def attach(batch, ij, z, types, relation_names):
    ctx = batch.pair_features
    n = len(types)
    assert n == len(batch.plan.space_ids)
    assert torch.equal(torch.from_numpy(ij), batch.candidates())
    logits = torch.zeros(n, n)
    i, j = torch.from_numpy(ij).T
    logits[i, j] = logits[j, i] = torch.from_numpy(z)
    # Bits 12..19 are the eight membership flags from ORG.hierarchical.
    department = ctx.bits[:, :, 13].bool()
    coop = torch.zeros_like(logits)
    src, dst, rid, _, _ = ctx.typed
    selected = torch.tensor([relation_names[k] in COOP for k in rid.tolist()], dtype=torch.bool)
    coop[src[selected], dst[selected]] = ctx.confidence[selected]
    assert torch.equal(coop, coop.T)
    ctx.field = build_field(logits, department, coop, types)


def convolve(field, projection, arm):
    """Identical projections for both arms. Only the source of the learned state changes."""
    own = field.path * projection.T[:, :, None]
    if arm == "ContextMLP" or arm == "Off":
        return own
    if arm == "BaseMLP":
        return projection.T[:, :, None].expand_as(own)
    if arm not in ("PairGCN", "NoTraffic"):
        raise ValueError(arm)
    propagated = ((field.links * projection.T[:, None, :]) @ field.soft) * field.scale
    if arm == "NoTraffic":
        # Switch only the soft circulation channel to its self-only equivalent.
        propagated = torch.cat([propagated[:2], own[2:3], propagated[3:]])
    return propagated


def symmetric(matrix, i, j):
    a, b = matrix[i, j], matrix[j, i]
    return torch.cat(((a + b) * .5, (a - b).abs()), dim=1)


class PairNet(nn.Module):
    uses_pair_features = True

    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.encoder = nn.Sequential(nn.Linear(153, 64), nn.ReLU(), nn.Linear(64, 64))
        self.projection = nn.Linear(64, R)
        self.decoder = nn.Sequential(nn.Linear(128 + 47 + 1 + 6 * R, 64), nn.ReLU(), nn.Linear(64, 1))
        nn.init.zeros_(self.decoder[-1].weight)
        nn.init.zeros_(self.decoder[-1].bias)

    def encode(self, features, adjacency):
        ctx = adjacency[1]
        x = features[:len(ctx.field.soft)]
        h = self.encoder(torch.cat([x[:, :48], x[:, 59:73], x[:, 74:]], dim=1))
        q = self.projection(h).tanh()
        messages = convolve(ctx.field, q, self.arm).permute(1, 2, 0)
        return h, ctx, messages

    def score_pairs(self, encoding, pairs):
        h, ctx, messages = encoding
        i, j = pairs.T
        z = ctx.field.logits[i, j]
        left, right = h[i], h[j]
        fixed = symmetric(ctx.field.descriptors, i, j)
        if self.arm == "BaseMLP":
            fixed = torch.zeros_like(fixed)
        features = torch.cat([(left-right).abs(), left*right, ctx.select(pairs),
                              z[:, None] / 8, fixed, symmetric(messages, i, j)], dim=1)
        return z + self.decoder(features).squeeze(-1)

    def forward(self, features, adjacency, pairs):
        return self.score_pairs(self.encode(features, adjacency), pairs)
