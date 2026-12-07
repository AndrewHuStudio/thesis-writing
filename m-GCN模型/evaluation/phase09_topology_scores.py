"""Score one synthetic Topology case with the three frozen deployment-seed models."""

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from evaluation.relation_metrics import rank_weights, score_candidate_chunks
from training.data import DATASET, ResearchPlan, feature_schema, prepare_plan, read_json
from training.engine import load_checkpoint
from training.heldout import read_frozen_run
from training.predict_access import predict
from encode_nodes_p1 import active_columns, feature_layout
from prior_rules_p1 import Space, build_edges


def score_models(directory, request):
    gcn = predict(directory, request)
    run, _ = read_frozen_run(directory)
    taxonomy = read_json(DATASET / 'taxonomy.json')
    schema, device = feature_schema(), torch.device('cpu')
    _, lookup = feature_layout(taxonomy)
    spaces = sorted(request['spaces'], key=lambda space: space['id'])
    ids = tuple(space['id'] for space in spaces)
    features = np.zeros((len(ids), schema['features']), dtype=np.uint8)
    semantics = []
    for i, space in enumerate(spaces):
        fields = space['semantics']
        features[i, active_columns(fields, lookup, ids[i])] = 1
        semantics.append(Space(**{key: fields[key] for key in lookup}))
    edges, _ = build_edges(semantics)
    batch = prepare_plan(ResearchPlan('design', '', ids, features, tuple(edges), (), ()), device)
    definition = SimpleNamespace(seed=run['seed'], split_sha256=run['split_sha256'])
    budget = gcn['budget']
    results = {'GCN': gcn}
    for name in ('Frequency', 'MLP'):
        row = run['models'][name]
        model = load_checkpoint(directory / row['checkpoint'], definition, schema, device)
        if isinstance(model, torch.nn.Module):
            model.eval()
        pairs, scores = score_candidate_chunks(model, batch)
        pairs, scores = pairs.numpy(), scores.numpy()
        if not np.isfinite(scores).all():
            raise ValueError(f'{name} returned nonfinite scores')
        weights, _, boundary, slots = rank_weights(scores, budget)
        candidates = []
        for index in np.argsort(-scores, kind='stable')[:budget]:
            i, j = pairs[index]
            candidates.append({'from_id': ids[i], 'to_id': ids[j], 'relation': 'access',
                               'logit': float(scores[index]), 'cutoff_selection_weight': float(weights[index])})
        results[name] = gcn | {'model': name, 'checkpoint_sha256': row['checkpoint_sha256'],
                              'epoch': row['best_epoch'], 'cutoff_tied_pairs': int(boundary.sum()),
                              'cutoff_slots': slots, 'candidates': candidates}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('formal_run', type=Path)
    args = parser.parse_args()
    json.dump(score_models(args.formal_run, json.load(sys.stdin)), sys.stdout, ensure_ascii=False, allow_nan=False)


if __name__ == '__main__':
    main()
