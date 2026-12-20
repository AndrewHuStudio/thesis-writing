"""Validate the frozen outer folds and plan inner source-group splits."""

from evaluation.grouped_folds import propose_folds


def nested_partitions(dataset, manifest):
    pool = {plan.sample_id: plan for part in ('train', 'val') for plan in dataset.plans(part)}
    source = dataset.source_group
    seen_ids, seen_groups = set(), set()
    folds = []
    if len(pool) != 98 or len({source(i) for i in pool}) != 93:
        raise ValueError('Expected the frozen 98-plan development pool')
    for fold, row in enumerate(manifest['folds'], start=1):
        fit = row['development']['sample_ids']
        assessment = row['assessment']['sample_ids']
        fit_ids, assessment_ids = set(fit), set(assessment)
        if (row['fold'] != fold or len(fit_ids) != len(fit) or len(assessment_ids) != len(assessment)
                or fit_ids & assessment_ids or fit_ids | assessment_ids != pool.keys() or assessment_ids & seen_ids):
            raise ValueError(f'Outer fold {fold} has inconsistent plan membership')
        fit_groups, assessment_groups = {source(i) for i in fit}, {source(i) for i in assessment}
        if (fit_groups & assessment_groups or assessment_groups & seen_groups
                or sorted(fit_groups) != row['development']['source_groups']
                or sorted(assessment_groups) != row['assessment']['source_groups']):
            raise ValueError(f'Outer fold {fold} splits source groups')
        seen_ids.update(assessment_ids)
        seen_groups.update(assessment_groups)
        inner = propose_folds([pool[i] for i in fit], source, dataset.seed + fold)['folds'][0]
        partitions = {'outer_fit': fit, 'outer_assessment': assessment,
                      'inner_fit': inner['development']['sample_ids'], 'inner_val': inner['assessment']['sample_ids']}
        inner_fit, inner_val = set(partitions['inner_fit']), set(partitions['inner_val'])
        if (inner_fit | inner_val != fit_ids or inner_fit & inner_val
                or {source(i) for i in inner_fit} & {source(i) for i in inner_val}):
            raise ValueError(f'Inner fold {fold} is not mutually exclusive within the outer fit pool')
        folds.append({'fold': fold, 'inner_seed': dataset.seed + fold,
                      'partitions': {name: {'ids': ids, 'source_groups': sorted({source(i) for i in ids}),
                                            'effective_pairs': sum(len(pool[i].positive_pairs) +
                                                                   len(pool[i].negative_pairs) for i in ids)}
                                     for name, ids in partitions.items()}})
    if len(folds) != 5 or seen_ids != pool.keys() or len(seen_groups) != 93:
        raise ValueError('The five frozen assessment folds must partition all development sources')
    return pool, folds
