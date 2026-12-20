"""Fit models on all effective training pairs and select checkpoints on validation."""

import math
import random

import torch
from torch import nn
from torch.nn.functional import binary_cross_entropy_with_logits as bce

from models.relation import Frequency, RelationNetwork
from models.enhanced_relation import EnhancedRelationNetwork
from models.decoder_variants import DecoderVariant


CHECKPOINT_FORMAT = 'gcn-research-relation-checkpoint'


def make_model(name, schema, config, device):
    if name == 'Frequency':
        return Frequency(slice(*schema['use_range']), config['frequency_strength'])
    if name in ('MLP', 'GCN') and 'decoder_variant' in config:
        return DecoderVariant(schema['features'], config['hidden'], use_graph=name == 'GCN',
                              variant=config['decoder_variant']).to(device)
    if name == 'GCN' and 'architecture' in config:
        return EnhancedRelationNetwork(schema['features'], config['hidden'], config['architecture']).to(device)
    if name in ('MLP', 'GCN'):
        return RelationNetwork(schema['features'], config['hidden'], use_graph=name == 'GCN').to(device)
    raise ValueError(f'Unknown research model {name}')


def training_epoch(model, batches, optimizer):
    model.train()
    total_loss = 0.0
    pairs, steps = 0, 0
    for batch in batches:
        if not batch.labels.numel():
            continue
        optimizer.zero_grad(set_to_none=True)
        loss = bce(model(batch.features, batch.graph_for(model), batch.pairs), batch.labels)
        if not torch.isfinite(loss):
            raise ValueError(f'{batch.plan.sample_id}: nonfinite training loss')
        loss.backward()
        optimizer.step()
        total_loss += loss.item() * batch.labels.numel()
        pairs += batch.labels.numel()
        steps += 1
    if not pairs:
        raise ValueError('Training requires at least one valid pair')
    return {'train_bce': total_loss / pairs, 'train_pairs': pairs, 'optimizer_steps': steps}


@torch.inference_mode()
def validation_loss(model, batches):
    if isinstance(model, nn.Module):
        model.eval()
    loss_sum, count = 0.0, 0
    for batch in batches:
        encoded = model.encode(batch.features, batch.graph_for(model))
        logits = model.score_pairs(encoded, batch.pairs)
        loss_sum += bce(logits, batch.labels, reduction='sum').item()
        count += batch.labels.numel()
    if not count or not math.isfinite(loss_sum):
        raise ValueError('Validation requires labeled pairs and finite loss')
    return loss_sum / count


def fit(model, train, val, config, seed, monitor=None, *, validation_ranking=None):
    training_pairs = sum(batch.labels.numel() for batch in train)
    if isinstance(model, Frequency):
        model.fit(train)
        return None, [{'epoch': None, 'train_pairs': training_pairs, 'optimizer_steps': 0,
                       'val_bce': validation_loss(model, val)}]

    optimizer = torch.optim.Adam(model.parameters(), lr=config['learning_rate'])
    order = list(train)
    shuffle = random.Random(seed)
    best_score, best_epoch, best_state = -math.inf, None, None
    history = []
    for epoch in range(1, config['epochs'] + 1):
        shuffle.shuffle(order)
        stats = training_epoch(model, order, optimizer)
        val_bce = validation_loss(model, val)
        row = {'epoch': epoch, 'val_bce': val_bce} | stats
        score = -val_bce
        if validation_ranking is not None:
            metrics = validation_ranking.quick(validation_ranking.predictions(model))
            score = metrics['recall']
            if score is None or not math.isfinite(score):
                raise ValueError('Budget-recall selection requires known validation positives')
            row['validation_budget'] = metrics
        history.append(row)
        if score > best_score:
            best_score, best_epoch = score, epoch
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
        if monitor is not None:
            monitor(model, epoch, val_bce)
    if best_state is None:
        raise ValueError('No checkpoint selected')
    model.load_state_dict(best_state)
    return best_epoch, history


def save_checkpoint(path, model, name, schema, config, seed, split_sha256, best_epoch):
    torch.save({
        'format': CHECKPOINT_FORMAT, 'model': name, 'schema': schema, 'config': config,
        'seed': seed, 'split_sha256': split_sha256, 'best_epoch': best_epoch, 'state': model.state_dict(),
    }, path)


def load_checkpoint(path, dataset, schema, device):
    saved = torch.load(path, map_location='cpu', weights_only=True)
    if (saved['format'] != CHECKPOINT_FORMAT or saved['seed'] != dataset.seed
            or saved['split_sha256'] != dataset.split_sha256 or saved['schema'] != schema):
        raise ValueError('Checkpoint differs from the frozen data or feature schema')
    model = make_model(saved['model'], schema, saved['config'], device)
    model.load_state_dict(saved['state'])
    return model
