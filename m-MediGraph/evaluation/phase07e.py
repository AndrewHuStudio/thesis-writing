"""Re-evaluate the 07-D validation cache without fitting or scoring held-out plans."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch

from evaluation.candidate_selection import CandidatePlan
from evaluation.common_neighborhood import neighborhood_report
from evaluation.grouped_folds import propose_folds
from evaluation.multidimensional import evaluate_model
from evaluation.selection_metrics import graph_strata
from training.data import DATASET, PROJECT, RULE_FAMILY, ResearchDataset, feature_schema, prepare_plan, read_json
from training.fusion_selection import CACHE_VERSION, MODELS, reference_checkpoints, unpack_scores, write_json
from training.run import SELECTION_SEEDS, sha256, source_revision


PROTOCOL = 'experiments/07-E多维评价协议.md'
SOURCES = ('evaluation/phase07e.py', 'evaluation/multidimensional.py', 'evaluation/common_neighborhood.py',
           'evaluation/grouped_folds.py', 'evaluation/candidate_selection.py', 'training/fusion_selection.py',
           'training/diagnose_ranking.py', PROTOCOL)


def plan_masks(candidate, plan, schema):
    prior_masks, _ = graph_strata(plan, candidate.pairs, candidate.labels, schema, RULE_FAMILY)
    _, indices, counts = np.unique(plan.node_features, axis=0, return_inverse=True, return_counts=True)
    repeated = (counts[indices.ravel()][candidate.pairs] > 1).any(axis=1)
    overall = np.ones(len(candidate.labels), dtype=bool)
    return {'overall': overall, candidate.sample_class: overall,
            'zero_degree': prior_masks['at_least_one_zero_degree'],
            'nonzero_degree': prior_masks['both_nonzero_degree'],
            'repeated_semantics': repeated, 'unique_semantics': ~repeated,
            'equivalent_context': prior_masks['at_least_one_equivalent_node'],
            'known_cross_zone': prior_masks['known_cross_zone'],
            'without_prior': prior_masks['without_prior'], 'with_prior': prior_masks['with_prior']}


def verified_scores(cache, root, dataset, batches, plans):
    saved = json.loads((cache / 'prediction-manifest.json').read_bytes())
    layout = [{'id': batch.plan.sample_id, 'space_ids': list(batch.plan.space_ids), 'candidates': len(plan.pairs)}
              for batch, plan in zip(batches, plans, strict=True)]
    checkpoints = reference_checkpoints(root, dataset)
    archive = cache / 'predictions.npz'
    fingerprint = sha256(archive)
    expected = {'format': CACHE_VERSION, 'split_sha256': dataset.split_sha256, 'layout': layout,
                'checkpoints': json.loads(json.dumps(checkpoints)), 'score_sha256': fingerprint}
    if any(saved[key] != value for key, value in expected.items()):
        raise ValueError('07-D prediction manifest differs from the frozen layout or weights')
    with np.load(archive, allow_pickle=False) as cached:
        scores = dict(cached)
    keys = {f'{seed}_{name}' for seed in SELECTION_SEEDS for name in MODELS}
    size = sum(len(plan.pairs) for plan in plans)
    if scores.keys() != keys or any(s.shape != (size,) or not np.isfinite(s).all() for s in scores.values()):
        raise ValueError('07-D cache has missing, malformed or nonfinite scores')
    if any(not np.array_equal(scores[f'{seed}_Frequency'], scores[f'{SELECTION_SEEDS[0]}_Frequency'])
           for seed in SELECTION_SEEDS):
        raise ValueError('Frequency differs across the paired seeds')
    return checkpoints, fingerprint, scores


def run(root, cache, output):
    if output.exists():
        raise FileExistsError(f'Choose a new output directory: {output}')
    dataset = ResearchDataset()
    schema = feature_schema()
    train, val = dataset.plans('train'), dataset.plans('val')
    if (len(train), len(val), sum(len(p.positive_pairs) + len(p.negative_pairs) for p in train)) != (88, 10, 16421):
        raise ValueError('Expected the frozen training and validation partitions')
    batches = [prepare_plan(plan, torch.device('cpu')) for plan in val]
    plans = [CandidatePlan.from_batch(batch, schema, dataset.source_group(batch.plan.sample_id), RULE_FAMILY)
             for batch in batches]
    masks = [plan_masks(candidate, plan, schema) for candidate, plan in zip(plans, val, strict=True)]
    checkpoints, fingerprint, scores = verified_scores(cache, root, dataset, batches, plans)
    results = {}
    for seed in SELECTION_SEEDS:
        packed = unpack_scores(scores, plans, seed)
        evaluated = {name: evaluate_model(plans, masks, [packed[plan.sample_id][name] for plan in plans])
                     for name in MODELS}
        for name, record in evaluated.items():
            main = record['budgets']['1']['overall']
            if any(abs(main[key] - value) > 1e-10 for key, value in checkpoints[seed][name]['reference_metrics'].items()):
                raise ValueError(f'{seed}/{name}: N-budget metrics differ from the 07-D references')
        results[seed] = evaluated
        print(f'Verified 07-D main-budget reproduction for seed {seed}', flush=True)
    descriptors = {}
    for plan, strata in zip(plans, masks, strict=True):
        descriptors[plan.sample_id] = {'source': plan.source, 'class': plan.sample_class, 'nodes': plan.nodes,
                                       'strata': {name: {'candidates': int(mask.sum()),
                                                         'positive': int((mask & (plan.labels == 1)).sum()),
                                                         'negative': int((mask & (plan.labels == 0)).sum())}
                                                  for name, mask in strata.items()}}
    diagnosis = neighborhood_report(train, dataset.source_group, schema)
    folds = propose_folds(train + val, dataset.source_group, dataset.seed)
    implementation = source_revision()
    implementation['source_sha256'].update({name: sha256(PROJECT / name) for name in SOURCES})
    metadata = {'seed': dataset.seed, 'initialization_seeds': SELECTION_SEEDS, 'validation_ids': list(descriptors),
                'split_sha256': dataset.split_sha256, 'assets_sha256': read_json(DATASET / 'splits.json')['assets_sha256'],
                'checkpoint_refs': checkpoints, 'cached_predictions_sha256': fingerprint, 'protocol': PROTOCOL,
                'implementation': implementation, 'numpy': np.__version__, 'torch': str(torch.__version__)}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.phase07e-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'result'
        staged.mkdir()
        write_json(staged / 'run.json', metadata | {'plans': descriptors, 'results': results})
        write_json(staged / 'common-neighborhood.json', diagnosis)
        write_json(staged / 'grouped-five-fold.json', folds)
        staged.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-root', type=Path, default=PROJECT.parent / '.venv/gcn-runs')
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = args.reference_root.resolve()
    run(root, (args.cache or root / 'phase07d-fusion').resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
