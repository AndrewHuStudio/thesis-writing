"""Validate 08-B dual-holdout caches and expose isolated scoring rows."""

from itertools import combinations

import numpy as np

from evaluation.fusion_weights import make_ranked
from training.data import PROJECT, read_json
from training.phase08b_cache import CONFIG, EXPERTS, PROTOCOL
from training.run import SELECTION_SEEDS, sha256


def partition_states(row):
    result = np.zeros(len(row.candidate.labels), dtype=np.int8)
    result[row.masks['same_zone']] = 1
    result[row.masks['cross_zone']] = 2
    return result


def validate_cache(cache, outer, rows, manifest):
    index = read_json(cache / 'partitions.json')
    provenance = index['provenance']
    if (manifest['provenance']['split_sha256'] != provenance['split_sha256']
            or manifest['provenance']['folds_sha256'] != provenance['folds_sha256']
            or provenance['source_sha256'][PROTOCOL] != sha256(PROJECT / PROTOCOL)):
        raise ValueError('The dual-holdout cache does not match the frozen folds or preregistration')
    for name, fingerprint in provenance['outer_archive_sha256'].items():
        if sha256(outer / name) != fingerprint:
            raise ValueError(f'{name}: original fold archive changed')
    by_id = {row.candidate.sample_id: row for row in rows}
    original_spaces = {layout['id']: layout['space_ids']
                       for fold in manifest['folds']
                       for layout in read_json(outer / f'fold-{fold["fold"]}/fold.json')['layout']}
    target_coverage = {fold['fold']: set() for fold in manifest['folds']}
    indexes = {}
    for pair in index['pairings']:
        a, b = pair['folds']
        directory = cache / f'pair-{a}-{b}'
        if (a, b) in indexes:
            raise ValueError(f'{a}-{b}: duplicate pair')
        record = read_json(directory / 'cache.json')
        if pair != record['pairing'] or provenance != record['provenance']:
            raise ValueError(f'{directory}: cache metadata mismatch')
        for name, fingerprint in record['files_sha256'].items():
            if sha256(directory / name) != fingerprint:
                raise ValueError(f'{directory / name}: cache file changed')
        parts = pair['partitions']
        expected_assess = {i for i, row in by_id.items() if row.fold in (a, b)}
        expected_fit = by_id.keys() - expected_assess
        if expected_fit != set(parts['outer_fit']['ids']) or expected_assess != set(parts['outer_assessment']['ids']):
            raise ValueError(f'{directory}: expected disjoint dual holdout and fit complements')
        source_sets = {}
        for name, part in parts.items():
            sources = {by_id[i].candidate.source for i in part['ids']}
            effective = sum(len(by_id[i].known_labels) for i in part['ids'])
            if (len(set(part['ids'])) != len(part['ids']) or sources != set(part['source_groups'])
                    or effective != part['effective_pairs']):
                raise ValueError(f'{directory}: {name} has wrong sources or effective pair counts')
            source_sets[name] = sources
        inner_fit, inner_val = set(parts['inner_fit']['ids']), set(parts['inner_val']['ids'])
        if (inner_fit | inner_val != expected_fit or inner_fit & inner_val
                or source_sets['inner_fit'] & source_sets['inner_val']
                or source_sets['outer_fit'] & source_sets['outer_assessment']):
            raise ValueError(f'{directory}: expert fitting or selection sources overlap scored sources')
        expected_keys = {f'{seed}_{name}' for seed in SELECTION_SEEDS for name in EXPERTS[1:]}
        if record['fitted'].keys() != expected_keys:
            raise ValueError(f'{directory}: wrong expert inventory')
        for key, fit in record['fitted'].items():
            history, refit = fit['inner_history'], fit['refit_history']
            expected_config = CONFIG | {'dropout': 0.0, 'initialization_seed': int(key.split('_')[0])}
            if (fit['config'] != expected_config or len(history) != 30 or len(refit) != fit['epoch']
                    or fit['epoch'] != max(history, key=lambda row: row['validation_budget']['recall'])['epoch']
                    or any(row['train_pairs'] != parts['inner_fit']['effective_pairs'] for row in history)
                    or any(row['train_pairs'] != parts['outer_fit']['effective_pairs'] for row in refit)):
                raise ValueError(f'{directory}: stored expert used an incompatible fit or selection recipe')
        if [layout['id'] for layout in record['layout']] != parts['outer_assessment']['ids']:
            raise ValueError(f'{directory}: stored assessment layout differs')
        start, slices = 0, {}
        for layout in record['layout']:
            sample = layout['id']
            plan = by_id[sample]
            if layout['space_ids'] != original_spaces[sample] or layout['candidates'] != len(plan.candidate.labels):
                raise ValueError(f'{directory}: candidate span differs for {sample}')
            stop = start + layout['candidates']
            slices[sample] = slice(start, stop)
            start = stop
        with np.load(directory / 'logits.npz', allow_pickle=False) as archive:
            if (set(archive.files) != expected_keys | {'Frequency'} or
                    any(v.shape != (start,) or not np.isfinite(v).all() for v in archive.values())):
                raise ValueError(f'{directory}: bad expert score arrays')
        for assigned, donor in ((a, b), (b, a)):
            held = {row.candidate.source for row in rows if row.fold == assigned}
            delivered = {row.candidate.source for row in rows if row.fold == donor}
            if source_sets['outer_fit'] & (held | delivered) or target_coverage[assigned] & delivered:
                raise ValueError(f'{directory}: target or scored source appears during fit or more than once')
            target_coverage[assigned].update(delivered)
        indexes[a, b] = directory / 'logits.npz', slices
    if indexes.keys() != set(combinations(range(1, 6), 2)):
        raise ValueError('Expected all ten dual-holdout caches')
    for fold, delivered in target_coverage.items():
        if delivered != {row.candidate.source for row in rows if row.fold != fold}:
            raise ValueError(f'Fold {fold} does not cover the complete outer-training pool')
    return indexes, {fold: len(groups) for fold, groups in target_coverage.items()}


def load_inner(rows, indexes, target, seed):
    output = []
    for donor in range(1, 6):
        if donor == target:
            continue
        path, spans = indexes[tuple(sorted((target, donor)))]
        with np.load(path, allow_pickle=False) as archive:
            scores = [archive[name] for name in ('Frequency', f'{seed}_MLP', f'{seed}_GCN')]
        for row in rows:
            if row.fold != donor:
                continue
            vectors = [vector[spans[row.candidate.sample_id]] for vector in scores]
            plan = row.candidate
            output.append(make_ranked(vectors, partition_states(row), plan.labels, plan.nodes))
    if len(output) != sum(row.fold != target for row in rows):
        raise ValueError(f'Fold {target}: wrong number of inner predictions')
    return output
