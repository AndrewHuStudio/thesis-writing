"""Validate the approved sources and replay the saved Phase 03 semantic decisions."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata
from xml.etree import ElementTree

from audit_p0 import GCN, ROOT, digest, write_json

DATASET = GCN / 'datasets'
BACKGROUND = {'courtyard', 'landscape'}
BUILDING_EQUIPMENT = {'building_control', 'building_services'}
SHARED_SCOPES = {'shared_public_service', 'shared_clinical'}
CIRCULATION = {'corridor', 'vertical_core', 'entrance'}
FIELDS = ('scope', 'functional_zone', 'department', 'group_id', 'type', 'level',
          'access_attribute', 'known')
UNKNOWN = 'unknown'
NA = 'not_applicable'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def source_assets(sample):
    result = {}
    for role, source in sample['files'].items():
        path = (ROOT / source['path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or digest(path) != source['sha256']:
            raise ValueError(f'{sample["sample_id"]}/{role}: source has changed: {path}')
        result[role] = path
    if set(result) != {'annotation', 'image', 'svg', 'note'}:
        raise ValueError(f'{sample["sample_id"]}: incomplete source references')
    return result


def read_svg_regions(path):
    regions = {}
    for _, element in ElementTree.iterparse(path, ('end',)):
        attrs = element.attrib
        if 'data-region-id' in attrs and 'data-member-spaces' in attrs:
            identifier = attrs['data-region-id']
            members = attrs['data-member-spaces'].split()
            if identifier in regions or len(set(members)) != len(members):
                raise ValueError(f'{path}: duplicate SVG region or member: {identifier}')
            regions[identifier] = (attrs['data-region-name'], set(members))
        element.clear()
    return regions


def name_key(name):
    return ' '.join(unicodedata.normalize('NFKC', name).casefold().split())


def index_names(reviews):
    result = defaultdict(list)
    for index, review in enumerate(reviews):
        for name in set(map(name_key, review['names'])):
            result[name].append((review, f'name_review:{index + 1}'))
    return result


def check_values(values, vocabularies, where):
    for field, value in values.items():
        if field not in vocabularies or value not in vocabularies[field]:
            raise ValueError(f'{where}: invalid semantic value {field}={value!r}')


def apply_fields(values, evidence, decision, source):
    for field, value in decision.items():
        values[field] = value
        evidence[field] = source


def known_fields(record):
    return {key: value for key, value in record.items() if key in FIELDS}


def build_context(sample_id, spaces, svg_regions, decisions, taxonomy, vocabularies):
    context = defaultdict(list)
    groups = {}
    reviewed = decisions['region_review'].get(sample_id, {})
    extra_groups = decisions['additional_groups'].get(sample_id, [])
    overrides = decisions['space_review'].get(sample_id, {})
    if overrides.keys() - spaces.keys():
        raise ValueError(f'{sample_id}: space decision refers to a missing S ID')
    entries = []
    for region_id, review in reviewed.items():
        label, members = svg_regions[region_id]
        if label != review['label']:
            raise ValueError(f'{sample_id}/{region_id}: SVG region label changed')
        entries.append((f'svg:{region_id}', region_id, label, members, review))
    for group in extra_groups:
        identifier = group['id']
        members = set(group.get('members', []))
        if 'raw_scope' in group:
            members = {sid for sid, row in spaces.items() if row.get('scope') == group['raw_scope']}
        entries.append((f'local_group:{identifier}', identifier, group['label'], members, group))

    for source, identifier, label, members, review in entries:
        if not members or members - spaces.keys():
            raise ValueError(f'{sample_id}/{identifier}: invalid or missing group/region members')
        values = known_fields(review)
        kind = review.get('group_kind')
        if kind:
            group_id = f'{sample_id}:{identifier}'
            if kind not in taxonomy['group_kinds'] or group_id in groups or len(members) < 2:
                raise ValueError(f'{sample_id}/{identifier}: invalid group kind, membership or duplicate group')
            groups[group_id] = {'sample_id': sample_id, 'group_id': group_id, 'label': label,
                                'group_kind': kind, 'evidence': review.get('basis', source)}
            values['group_id'] = group_id
        check_values(values, {**vocabularies, 'group_id': groups}, f'{sample_id}/{identifier}')
        for sid in members:
            context[sid].append((values, source))
    for sid, review in overrides.items():
        check_values(known_fields(review), {**vocabularies, 'group_id': {None, *groups}},
                     f'{sample_id}/{sid}')
    return context, groups, overrides


def apply_context(values, evidence, rows):
    # SVG outlines can overlap. A local group can resolve an overlap using explicit room evidence.
    conflicts = set()
    for field in ('scope', 'functional_zone', 'department', 'group_id'):
        choices = [(row[field], source) for row, source in rows if field in row]
        local = [(value, source) for value, source in choices if source.startswith('local_group:')]
        preferred = local or choices
        if len({value for value, _ in preferred}) > 1:
            conflicts.add(field)
        elif preferred:
            value = preferred[0][0]
            values[field] = value
            evidence[field] = '+'.join(sorted(source for _, source in preferred))
    return conflicts


def extract_space(space, context, override, names, decisions):
    raw = {key: space.get(key) for key in ('name', 'type', 'level', 'scope')}
    kind = override.get('type', raw['type'])
    values = dict.fromkeys(FIELDS, UNKNOWN)
    values.update(type=kind, level=raw['level'], group_id=None)
    evidence = {'type': 'annotation.type', 'level': 'annotation.level'}
    apply_fields(values, evidence, decisions['raw_scope_mapping'][raw['scope']], 'annotation.scope')
    conflicts = apply_context(values, evidence, context)
    for field in conflicts:
        values[field] = None if field == 'group_id' else UNKNOWN
        evidence[field] = 'overlapping_context'
    for review, source in names.get(name_key(raw['name'] or ''), ()):
        if kind not in review.get('when_types', [kind]):
            continue
        for field, value in review['fields'].items():
            if not review.get('fallback') or values[field] == UNKNOWN and field not in conflicts:
                apply_fields(values, evidence, {field: value}, source)

    if kind in BUILDING_EQUIPMENT:
        apply_fields(values, evidence, {'scope': 'institutional_operations', 'functional_zone': 'Z13',
                                         'department': NA, 'group_id': None}, 'equipment_purpose')
        conflicts.difference_update(('scope', 'functional_zone', 'department', 'group_id'))

    # Generic corridor or core classification is supported only in a shared context.
    if values['scope'] in SHARED_SCOPES and kind in CIRCULATION and values['functional_zone'] == UNKNOWN:
        if 'functional_zone' not in conflicts:
            apply_fields(values, evidence, {'functional_zone': 'Z14'}, 'shared_circulation_purpose')

    if values['functional_zone'] == UNKNOWN and 'functional_zone' not in conflicts:
        if kind in decisions['standalone_type_zone']:
            value = decisions['standalone_type_zone'][kind]
            apply_fields(values, evidence, {'functional_zone': value}, 'standalone_purpose')

    if values['access_attribute'] == UNKNOWN and kind in decisions['access_by_purpose']:
        value = decisions['access_by_purpose'][kind]
        apply_fields(values, evidence, {'access_attribute': value}, 'staff_or_equipment_purpose')

    apply_fields(values, evidence, known_fields(override), 'space_review')
    conflicts.difference_update(known_fields(override))

    if kind in BACKGROUND or raw['level'] == 'landscape':
        apply_fields(values, evidence, {'scope': NA, 'functional_zone': NA, 'department': NA,
                                         'group_id': None, 'access_attribute': UNKNOWN}, 'background_purpose')
        conflicts.clear()

    if kind not in decisions['use_needs_evidence'] and (raw['name'] or '').strip():
        values['known'] = 'confirmed'
        evidence['known'] = 'space_review' if 'type' in override else 'annotation.name+type'

    return {'raw': raw, **values, 'evidence': evidence, 'context_conflicts': sorted(conflicts)}


def vocabularies_for(taxonomy):
    return {field: set(taxonomy[spec['vocabulary']]) for field, spec in taxonomy['semantic_fields'].items()
            if 'vocabulary' in spec}


def summarize(counts, total):
    result = {}
    for field in FIELDS:
        counter = counts[field]
        missing = counter[UNKNOWN] + (counter['<null>'] if field == 'group_id' else 0)
        not_applicable = counter[NA]
        result[field] = {'known': total - missing - not_applicable, 'unknown': missing,
                         'not_applicable': not_applicable, 'counts': dict(sorted(counter.items()))}
    return result


def increment(counts, row):
    for field in FIELDS:
        value = row[field] if row[field] is not None else '<null>'
        counts[field][value] += 1


def run(output):
    taxonomy_path = DATASET / 'taxonomy.json'
    manifest_path = DATASET / 'manifest.json'
    decisions_path = DATASET / 'semantic_decisions.json'
    taxonomy, manifest, decisions = map(read_json, (taxonomy_path, manifest_path, decisions_path))
    if manifest['taxonomy']['sha256'] != digest(taxonomy_path) or taxonomy['version'] != decisions['version']:
        raise ValueError('Vocabulary, approved catalog and semantic decisions have different versions')
    samples = manifest['samples']
    sample_ids = {sample['sample_id'] for sample in samples}
    if len(sample_ids) != len(samples) or len(samples) != manifest['sample_count']:
        raise ValueError('The plan inventory has duplicate or missing entries')
    for section in ('plan_review', 'space_review', 'additional_groups', 'region_review'):
        if decisions[section].keys() - sample_ids:
            raise ValueError(f'{section} references an unknown plan')

    vocabularies = vocabularies_for(taxonomy)
    for key, values in decisions['raw_scope_mapping'].items():
        check_values(values, vocabularies, f'raw_scope:{key}')
    for review in decisions['name_review']:
        check_values(review['fields'], vocabularies, review['basis'])
    for key, field in (('standalone_type_zone', 'functional_zone'), ('access_by_purpose', 'access_attribute')):
        for kind, value in decisions[key].items():
            check_values({'type': kind, field: value}, vocabularies, key)
    if set(decisions['use_needs_evidence']) - vocabularies['type']:
        raise ValueError('Purpose confirmation policy refers to an unknown space type')
    names = index_names(decisions['name_review'])
    counts = defaultdict(Counter)
    counts_by_class = defaultdict(lambda: defaultdict(Counter))
    raw_counts = defaultdict(Counter)
    plan_stats, groups = [], []
    totals, coverage, conflicts = Counter(), Counter(), Counter()
    hashes = {}
    with TemporaryDirectory(prefix='.phase03-', dir=output) as staging:
        staged = Path(staging)
        with (staged / 'space_semantics.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
            for sample in samples:
                sample_id, sample_class = sample['sample_id'], sample['sample_class']
                assets = source_assets(sample)
                hashes.update({source['path']: source['sha256'] for source in sample['files'].values()})
                annotation = read_json(assets['annotation'])
                spaces = {row['id']: row for row in annotation['spaces']}
                expected = sample['annotation_counts']['nodes']
                if len(spaces) != len(annotation['spaces']) or len(spaces) != expected:
                    raise ValueError(f'{sample_id}: duplicate nodes or count mismatch')
                regions = read_svg_regions(assets['svg']) if sample_id in decisions['region_review'] else {}
                context, plan_groups, overrides = build_context(
                    sample_id, spaces, regions, decisions, taxonomy, vocabularies)
                plan = defaultdict(Counter)
                members = defaultdict(list)
                for sid, raw in spaces.items():
                    row = extract_space(raw, context[sid], overrides.get(sid, {}), names, decisions)
                    check_values({key: row[key] for key in FIELDS},
                                 {**vocabularies, 'group_id': {None, *plan_groups}}, f'{sample_id}/{sid}')
                    if row['group_id']:
                        members[row['group_id']].append(sid)
                    stream.write(json.dumps({'sample_id': sample_id, 'space_id': sid, **row},
                                            ensure_ascii=False, separators=(',', ':')) + '\n')
                    increment(counts, row)
                    increment(counts_by_class[sample_class], row)
                    increment(plan, row)
                    for key in ('type', 'scope', 'level'):
                        raw_counts[key][row['raw'][key]] += 1
                    conflicts.update(row['context_conflicts'])
                    if any(source == 'space_review' or source.startswith(('svg:', 'local_group:'))
                           for source in row['evidence'].values()):
                        coverage['spaces_with_specific_review'] += 1
                for group_id, ids in members.items():
                    groups.append({**plan_groups[group_id], 'members': ids})
                coverage.update({'svg_reviewed_plans': bool(regions), 'plans_with_groups': bool(members),
                                 'explicit_space_reviews': len(overrides)})
                totals.update(sample['annotation_counts'])
                plan_stats.append({'sample_id': sample_id, 'sample_class': sample_class,
                                   'intake_floor': sample.get('intake_floor'), 'catalog_floor': sample['floor'],
                                   'scope_review': decisions['plan_review'].get(sample_id, {}),
                                   'space_count': expected, 'group_count': len(members),
                                   'field_coverage': {field: summary['known'] for field, summary in
                                                      summarize(plan, expected).items()}})

        if set(raw_counts['scope']) != set(decisions['raw_scope_mapping']):
            raise ValueError('Saved scope decisions do not match the recorded vocabulary')
        if set(raw_counts['type']) != vocabularies['type'] or set(raw_counts['level']) != vocabularies['level']:
            raise ValueError('Original space purposes or levels differ from the approved taxonomy')
        if len(hashes) != manifest['files_indexed']:
            raise ValueError('File inventory does not match catalog')
        actual_class_counts = dict(Counter(sample['sample_class'] for sample in samples))
        if actual_class_counts != manifest['class_counts']:
            raise ValueError('Class totals do not match catalog')
        if any(digest(ROOT / path) != fingerprint for path, fingerprint in hashes.items()):
            raise RuntimeError('Original files changed during processing')
        write_json(staged / 'groups.json', {'taxonomy_version': taxonomy['version'], 'groups': groups})
        by_class = {}
        for sample_class, class_counts in sorted(counts_by_class.items()):
            total = sum(class_counts['level'].values())
            by_class[sample_class] = {'space_count': total, 'fields': summarize(class_counts, total)}
        artifacts = {name: digest(staged / name) for name in ('space_semantics.jsonl', 'groups.json')}
        summary = {'taxonomy_version': taxonomy['version'], 'decision_version': decisions['version'],
                   'source_fingerprints': {'manifest.json': digest(manifest_path), 'taxonomy.json': digest(taxonomy_path),
                                           'semantic_decisions.json': digest(decisions_path)},
                   'artifacts': artifacts, 'sample_count': len(samples), 'class_counts': actual_class_counts,
                   'original_file_count_verified': len(hashes), 'raw_annotation_totals': dict(totals),
                   'raw_vocabulary_counts': {key: dict(sorted(value.items())) for key, value in raw_counts.items()},
                   'field_coverage': summarize(counts, totals['nodes']), 'by_sample_class': by_class,
                   'group_count': len(groups), 'group_kind_counts': dict(Counter(g['group_kind'] for g in groups)),
                   'review_counts': dict(coverage), 'context_conflict_counts': dict(conflicts),
                   'plans': plan_stats}
        write_json(staged / 'semantic_summary.json', summary)
        for name in (*artifacts, 'semantic_summary.json'):
            (staged / name).replace(output / name)
    print(f'{len(samples)} plans, {totals["nodes"]} spaces, {len(groups)} groups, {len(hashes)} original files verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DATASET)
    destination = parser.parse_args().output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    run(destination)
