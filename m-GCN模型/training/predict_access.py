"""Score direct-access candidates for one design using the frozen formal GCN."""

import argparse
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from evaluation.relation_metrics import rank_weights, score_candidate_chunks
from training.data import DATASET, PROJECT, ResearchPlan, feature_schema, prepare_plan
from training.engine import load_checkpoint
from training.heldout import read_frozen_run
from training.run import sha256
from encode_nodes_p1 import active_columns, feature_layout
from prior_rules_p1 import Space, VERSION, build_edges


MAX_SPACES = 1024


def predict(run_dir, request):
    run, _ = read_frozen_run(run_dir)
    row = run['models']['GCN']
    for name in ('models/relation.py', 'training/engine.py', 'evaluation/relation_metrics.py', 'training/data.py'):
        if sha256(PROJECT / name) != run['implementation']['source_sha256'][name]:
            raise ValueError(f'{name}: GCN inference source differs from the formal run')
    assets = run['assets_sha256']
    for name in ('taxonomy.json', 'features/node_features_index.json', 'prior_graph/freeze.json'):
        if sha256(DATASET / name) != assets[name]:
            raise ValueError(f'{name}: GCN inference asset differs from the formal run')
    prior = json.loads((DATASET / 'prior_graph/freeze.json').read_bytes())
    for name in ('encode_nodes_p1.py', 'prior_rules_p1.py'):
        if sha256(PROJECT / 'data_processing' / name) != prior['code_sha256'][name]:
            raise ValueError(f'{name}: encoding or prior rules differ from the frozen release')

    taxonomy = json.loads((DATASET / 'taxonomy.json').read_bytes())
    if request['taxonomy_version'] != taxonomy['version']:
        raise ValueError('Topology taxonomy version differs from the model vocabulary')
    spaces = sorted(request['spaces'], key=lambda space: space['id'])
    ids = tuple(space['id'] for space in spaces)
    if len(ids) != len(set(ids)) or not 2 <= len(ids) <= MAX_SPACES:
        raise ValueError(f'Provide 2 to {MAX_SPACES} unique space instances')
    schema = feature_schema()
    _, lookup = feature_layout(taxonomy)
    matrix = np.zeros((len(spaces), schema['features']), dtype=np.uint8)
    semantic_spaces = []
    for i, space in enumerate(spaces):
        semantics = space['semantics']
        matrix[i, active_columns(semantics, lookup, ids[i])] = 1
        semantic_spaces.append(Space(**{key: semantics[key] for key in lookup}))
    edges, truncated = build_edges(semantic_spaces)
    plan = ResearchPlan('design', '', ids, matrix, tuple(edges), (), ())
    device = torch.device('cpu')
    torch.set_num_threads(1)
    model = load_checkpoint(run_dir / row['checkpoint'], SimpleNamespace(
        seed=run['seed'], split_sha256=run['split_sha256']), schema, device)
    model.eval()
    pairs, logits = score_candidate_chunks(model, prepare_plan(plan, device))
    scores = logits.numpy()
    if not np.isfinite(scores).all():
        raise ValueError('GCN returned nonfinite scores')
    budget = min(len(ids), len(pairs))
    weights, _, boundary, slots = rank_weights(scores, budget)
    # Candidate enumeration follows sorted IDs. Keep that order among equal scores.
    selected = np.argsort(-scores, kind='stable')[:budget]
    pair_indices = pairs.numpy()
    return {
        'model': 'GCN', 'checkpoint_sha256': row['checkpoint_sha256'], 'epoch': row['best_epoch'],
        'split_sha256': run['split_sha256'], 'taxonomy_version': taxonomy['version'], 'prior_version': VERSION,
        'score_meaning': 'Raw direct-access logit used for ranking',
        'selection': 'Global Top-K; stable instance ID order within equal logits',
        'nodes': len(ids), 'scored_pairs': math.comb(len(ids), 2), 'budget': budget,
        'prior_edges': len(edges), 'prior_truncated_pairs': truncated,
        'cutoff_tied_pairs': int(boundary.sum()), 'cutoff_slots': slots,
        'candidates': [
            {'from_id': ids[pair_indices[i, 0]], 'to_id': ids[pair_indices[i, 1]], 'relation': 'access',
             'logit': float(scores[i]), 'cutoff_selection_weight': float(weights[i])}
            for i in selected
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    args = parser.parse_args()
    response = predict(args.run_dir, json.load(sys.stdin))
    json.dump(response, sys.stdout, ensure_ascii=False, allow_nan=False)


if __name__ == '__main__':
    main()
