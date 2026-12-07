"""Verify the original sources and reproduce the fixed phase 06 research split."""

import argparse
from collections import defaultdict
from itertools import combinations
from math import comb
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from audit_annotation import image_checks
from build_prior_p1 import write_json
from research_dataset import (CLASSES, DATASET, FORMAT, SEED, SPLITS, asset_hashes,
                              read_research_plans, validate_partitions)
from semantics_p1 import read_json, source_assets


HOLDOUT_TARGETS = {'A': (4, 5), 'B': (2, 3), 'C': (4, 4)}
NEGATIVE_SOURCE_LIMIT = 0.70
NEGATIVE_COVERAGE_FLOOR = 0.40
DRAW_COUNT = 20_000
REVIEWED_SOURCES = (
    (('42', '44', '47'), '桂平市人民医院。42 标为江北院区，44、47 为门诊楼；按同一医院保守归组。'),
    (('45', '46', '48'), '贵港市人民医院儿科楼、综合住院楼及第二门诊楼，沿用同医院归组。'),
    (('49', '50'), '喀什地区第一人民医院门诊楼及儿科综合病房楼，沿用同医院归组。'),
)


def audit_sources(samples):
    parent = {sample['sample_id']: sample['sample_id'] for sample in samples}
    evidence, seen, signatures, paths = [], {}, {}, set()

    def root(sample_id):
        while parent[sample_id] != sample_id:
            sample_id = parent[sample_id]
        return sample_id

    def link(left, right, basis):
        first, second = sorted((root(left), root(right)))
        parent[second] = first
        evidence.append({'sample_ids': sorted((left, right)), 'basis': basis})

    for ids, basis in REVIEWED_SOURCES:
        for sample_id in ids[1:]:
            link(ids[0], sample_id, basis)
    for sample in samples:
        sample_id = sample['sample_id']
        assets = source_assets(sample)
        if paths.intersection(assets.values()):
            raise ValueError(f'{sample_id}: original paths must be distinct across manifest entries')
        paths.update(assets.values())
        original = read_json(assets['annotation'])['image']
        agrees, signature = image_checks(assets['image'], (original['width'], original['height']))
        if not agrees:
            raise ValueError(f'{sample_id}: image size differs from the annotation frame')
        signatures[sample_id] = signature
        identifiers = {(role + ' SHA-256', sample['files'][role]['sha256'])
                       for role in ('image', 'annotation')}
        for url in sample['external_source_urls']:
            parts = urlsplit(url)
            if parts.path.strip('/'):
                identifier = (parts.netloc.lower().removeprefix('www.'), parts.path.rstrip('/'), parts.query)
                identifiers.add(('same catalog source page', identifier))
        for identifier in sorted(identifiers):
            if identifier in seen:
                link(seen[identifier], sample_id, identifier[0])
            else:
                seen[identifier] = sample_id
    for (left, first), (right, second) in combinations(signatures.items(), 2):
        distance = (first ^ second).bit_count()
        if distance <= 24:
            link(left, right, f'256-bit image dHash distance {distance} (conservative grouping)')
    groups = defaultdict(list)
    for sample_id in sorted(parent):
        groups[f'G{int(root(sample_id)):03d}'].append(sample_id)
    return dict(groups), {'original_files_checked': len(paths), 'image_hash_comparisons': comb(len(signatures), 2),
                          'merge_evidence': evidence}


def plan_counts(plan):
    return len(plan.space_ids), len(plan.positive_pairs), len(plan.negative_pairs)


def draw_partitions(plans, groups):
    rng = random.Random(SEED)
    partitions = {name: [] for name in SPLITS}
    counts = {sample_id: plan_counts(plan) for sample_id, plan in plans.items()}
    for sample_class, targets in HOLDOUT_TARGETS.items():
        class_ids = [i for i, plan in plans.items() if plan.sample_class == sample_class]
        class_set = set(class_ids)
        means = [sum(counts[i][column] for i in class_ids) / len(class_ids) for column in range(3)]
        eligible = [tuple(ids) for ids in groups.values() if set(ids) <= class_set
                    and all(min(counts[i][1:]) > 0 for i in ids)]
        by_source = {ids: tuple(sum(counts[i][column] for i in ids) for column in range(3))
                     for ids in eligible}

        def assess(chosen, target):
            if len(chosen) < 2 or sum(map(len, chosen)) != target:
                return None
            totals = [sum(by_source[ids][column] for ids in chosen) for column in range(3)]
            concentration = max(by_source[ids][2] for ids in chosen) / totals[2]
            if (concentration > NEGATIVE_SOURCE_LIMIT
                    or totals[2] < NEGATIVE_COVERAGE_FLOOR * target * means[2]):
                return None
            deviation = sum(((total / target - mean) / mean) ** 2 for total, mean in zip(totals, means))
            return deviation + concentration ** 2

        best = None
        for _ in range(DRAW_COUNT):
            order = rng.sample(eligible, len(eligible))
            chosen = [[], []]
            remaining = list(targets)
            for ids in order:
                for dest in (0, 1):
                    if len(ids) <= remaining[dest]:
                        chosen[dest].append(ids)
                        remaining[dest] -= len(ids)
                        break
                if not any(remaining):
                    break
            scores = [assess(part, target) for part, target in zip(chosen, targets)]
            if None in scores:
                continue
            memberships = tuple(tuple(sorted(i for group in part for i in group)) for part in chosen)
            candidate = (sum(scores), memberships)
            if best is None or candidate < best:
                best = candidate
        if best is None:
            raise ValueError(f'{sample_class}: no source-disjoint split satisfies the frozen holdout criteria')
        for name, ids in zip(('val', 'test'), best[1]):
            partitions[name].extend(ids)
    partitions['train'] = sorted(plans.keys() - set(partitions['val']) - set(partitions['test']))
    return {name: sorted(ids) for name, ids in partitions.items()}


def summarize(plans, by_sample, sample_ids):
    rows = [plans[i] for i in sample_ids]
    negatives = defaultdict(int)
    for row in rows:
        negatives[by_sample[row.sample_id]] += len(row.negative_pairs)
    positive_count = sum(len(row.positive_pairs) for row in rows)
    negative_count = sum(negatives.values())
    return {
        'plans': len(rows), 'source_groups': len(negatives),
        'sources_with_both_labels': len({by_sample[row.sample_id] for row in rows
                                        if row.positive_pairs and row.negative_pairs}),
        'nodes': sum(len(row.space_ids) for row in rows),
        'positive_pairs': positive_count, 'negative_pairs': negative_count,
        'unknown_pairs': sum(comb(len(row.space_ids), 2) for row in rows) - positive_count - negative_count,
        'max_negative_source_share': round(max(negatives.values()) / negative_count, 4),
    }


def build(dataset):
    fingerprints = asset_hashes(dataset)
    manifest = read_json(dataset / 'manifest.json')
    groups, audit = audit_sources(manifest['samples'])
    if audit['original_files_checked'] != manifest['files_indexed']:
        raise ValueError('Original file inventory count differs from the manifest')
    plans = read_research_plans(dataset, fingerprints)
    partitions = draw_partitions(plans, groups)
    by_sample = validate_partitions(plans, groups, partitions)
    summaries = {}
    for split, ids in partitions.items():
        summaries[split] = {'all': summarize(plans, by_sample, ids), 'by_class': {}}
        for sample_class in CLASSES:
            class_ids = [i for i in ids if plans[i].sample_class == sample_class]
            summary = summarize(plans, by_sample, class_ids)
            if split != 'train' and summary['max_negative_source_share'] > NEGATIVE_SOURCE_LIMIT:
                raise ValueError(f'{split}/{sample_class}: negatives are concentrated in one source')
            summaries[split]['by_class'][sample_class] = summary
    if asset_hashes(dataset) != fingerprints:
        raise RuntimeError('Research data changed during validation')
    return {
        'format': FORMAT, 'seed': SEED, 'assets_sha256': fingerprints,
        'holdout_design': {'val_test_targets_by_class': HOLDOUT_TARGETS,
                           'max_negative_share_per_source_within_class': NEGATIVE_SOURCE_LIMIT,
                           'min_share_of_proportional_negative_count': NEGATIVE_COVERAGE_FLOOR,
                           'random_draws_per_class': DRAW_COUNT},
        'source_audit': audit, 'source_groups': groups, 'partitions': partitions,
        'plans_without_negatives': [i for i, plan in plans.items() if not plan.negative_pairs],
        'summary': summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write a new split or verify an identical existing split')
    args = parser.parse_args()
    target = args.output or DATASET / 'splits.json'
    result = build(DATASET)
    with TemporaryDirectory(prefix='.phase06-', dir=target.parent) as temp:
        generated = Path(temp) / target.name
        write_json(generated, result)
        if args.output and (not target.exists() or not target.stat().st_size):
            generated.replace(target)
        elif target.read_bytes() != generated.read_bytes():
            raise ValueError(f'{target}: frozen split differs from the reproduced data')
    sizes = '/'.join(str(len(result['partitions'][name])) for name in SPLITS)
    print(f'Phase 06 verified: {sizes} plans, {len(result["source_groups"])} disjoint sources, seed {SEED}')


if __name__ == '__main__':
    main()
