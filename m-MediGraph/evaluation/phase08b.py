"""Fit fusion rules on audited inner scores and evaluate untouched 08-A fold-outs."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import scipy

from evaluation.foldout_data import load_archives
from evaluation.fusion_cache import load_inner, partition_states, validate_cache
from evaluation.fusion_evaluation import METHODS, adoption, plan_counts, summarize_plans
from evaluation.fusion_weights import STATES, fit_constant, fit_gate, fit_rule, fuse, make_ranked
from training.data import PROJECT
from training.fusion_selection import write_json
from training.phase08b_cache import PROTOCOL
from training.run import SELECTION_SEEDS, sha256


def fit_weights(plans):
    constant = fit_constant(plans)
    rule, rule_meta = fit_rule(plans, constant)
    gate, gate_meta = fit_gate(plans, constant)
    return {'constant': constant, 'rule': rule, 'gate': gate}, {'rule': rule_meta, 'gate': gate_meta}


def run(outer, cache, output):
    if output.exists():
        raise FileExistsError(f'Choose a new diagnostics directory: {output}')
    rows, _, manifest, _ = load_archives(outer)
    indexes, coverage = validate_cache(cache, outer, rows, manifest)
    print('Ten caches, full held-source complements, and the original 08-A files verified', flush=True)
    results, records, fitted, fused = {}, {}, {}, {}
    for seed in SELECTION_SEEDS:
        by_method = {name: [] for name in METHODS}
        fitted[seed] = {}
        for target in range(1, 6):
            weights, details = fit_weights(load_inner(rows, indexes, target, seed))
            fitted[seed][target] = {'weights': {name: w.tolist() for name, w in weights.items()},
                                    'training_sources': coverage[target], 'details': details}
            for row in rows:
                if row.fold != target:
                    continue
                p = row.candidate
                states = partition_states(row)
                independent = {name: row.scores[name if name == 'Frequency' else f'{seed}_{name}']
                               for name in METHODS[:3]}
                ranked = make_ranked(list(independent.values()), states, p.labels, p.nodes)
                combined = {name: fuse(ranked, weight) for name, weight in weights.items()}
                for name, scores in (independent | combined).items():
                    by_method[name].append({'fold': target, 'source': p.source, 'plan_id': p.sample_id,
                                            'counts': plan_counts(row, states, scores)})
                for name, scores in combined.items():
                    fused.setdefault(f'{seed}_{name}', []).append(scores)
            print(f'Assessed original outer fold {target}, seed {seed}', flush=True)
        records[seed] = by_method
        results[seed] = {name: summarize_plans(items) for name, items in by_method.items()}
    layout = [{'id': row.candidate.sample_id, 'fold': row.fold, 'source': row.candidate.source,
               'candidates': len(row.candidate.labels)}
              for row in rows]
    summary = adoption(results)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.fusion08b-', dir=output.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        priority_file = staged / 'fusion-priorities.npz'
        np.savez_compressed(priority_file, **{key: np.concatenate(values) for key, values in fused.items()})
        source = ('evaluation/phase08b.py', 'evaluation/fusion_cache.py', 'evaluation/fusion_weights.py',
                  'evaluation/fusion_evaluation.py', 'evaluation/candidate_selection.py', PROTOCOL)
        write_json(staged / 'run.json', {
            'protocol': PROTOCOL, 'source_sha256': {name: sha256(PROJECT / name) for name in source},
            'outer_manifest_sha256': sha256(outer / 'partitions.json'),
            'crossfit_manifest_sha256': sha256(cache / 'partitions.json'),
            'numpy': np.__version__, 'scipy': scipy.__version__,
            'seeds': SELECTION_SEEDS, 'state_order': STATES, 'expert_order': METHODS[:3], 'budget_per_node': 1,
            'layout': layout, 'weights': fitted, 'results': results, 'plan_counts': records,
            'fusion_priorities_sha256': sha256(priority_file),
        })
        write_json(staged / 'summary.json', summary)
        staged.rename(output)
    print(f'08-B decision: {summary["adoption"]}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = PROJECT.parent / '.venv/gcn-runs'
    parser.add_argument('--outer', type=Path, default=root / 'phase08a-nested')
    parser.add_argument('--cache', type=Path, default=root / 'phase08b-crossfit')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.outer.resolve(), args.cache.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
