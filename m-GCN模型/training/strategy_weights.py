"""Training-only weights for the frozen 07-F direct-access experiment."""

from statistics import median

import numpy as np
import torch
from torch.nn.functional import binary_cross_entropy_with_logits as bce


def hard_mask(batch):
    prior = {(i, j) for i, j, _ in batch.plan.prior_edges}
    conflict = [(tuple(pair) in prior) != bool(label)
                for pair, label in zip(batch.pairs.tolist(), batch.labels.tolist(), strict=True)]
    return torch.tensor(conflict, dtype=torch.bool, device=batch.labels.device)


def strategy_weights(batches, balance):
    if balance == 'graph':
        return {}
    ids = [batch.plan.sample_id for batch in batches]
    if balance == 'hard':
        return {batch.plan.sample_id: 1 + hard_mask(batch).to(batch.labels.dtype) for batch in batches}
    sizes = np.array([len(batch.plan.space_ids) for batch in batches])
    if balance == 'pair':
        counts = np.array([batch.labels.numel() for batch in batches])
        scales = counts / counts[counts > 0].mean()
    elif balance in ('small', 'large'):
        large = sizes > median(sizes)
        scales = 1.0 + (large if balance == 'large' else ~large)
        scales /= scales.mean()
    else:
        raise ValueError(f'Unknown graph balance: {balance}')
    return dict(zip(ids, map(float, scales), strict=True))


def weighted_epoch(model, batches, optimizer, weights):
    model.train()
    total_bce, total_objective, pairs, steps = 0.0, 0.0, 0, 0
    for batch in batches:
        if not batch.labels.numel():
            continue
        optimizer.zero_grad(set_to_none=True)
        logits = model(batch.features, batch.graph_for(model), batch.pairs)
        per_pair = bce(logits, batch.labels, reduction='none')
        weight = weights[batch.plan.sample_id]
        loss = ((per_pair * weight).sum() / weight.sum() if isinstance(weight, torch.Tensor)
                else per_pair.mean() * weight)
        if not torch.isfinite(loss):
            raise ValueError(f'{batch.plan.sample_id}: nonfinite weighted loss')
        loss.backward()
        optimizer.step()
        total_bce += per_pair.detach().sum().item()
        total_objective += loss.item()
        pairs += batch.labels.numel()
        steps += 1
    return {'train_bce': total_bce / pairs, 'objective_per_step': total_objective / steps,
            'train_pairs': pairs, 'optimizer_steps': steps}


@torch.inference_mode()
def difficult_pair_statistics(model, batches):
    model.eval()
    sums = np.zeros((2, 2))
    counts = np.zeros((2, 2), dtype=int)
    for batch in batches:
        positive = batch.labels == 1
        hard = hard_mask(batch)
        logits = model(batch.features, batch.graph_for(model), batch.pairs)
        loss = bce(logits, batch.labels, reduction='none')
        for p in (0, 1):
            for h in (0, 1):
                mask = (positive == bool(p)) & (hard == bool(h))
                sums[p, h] += loss[mask].sum().item()
                counts[p, h] += mask.sum().item()
    return {label: {group: {'pairs': int(counts[p, h]), 'mean_bce': float(sums[p, h] / counts[p, h])}
                    for h, group in enumerate(('other', 'hard'))}
            for p, label in enumerate(('negative', 'positive'))}
