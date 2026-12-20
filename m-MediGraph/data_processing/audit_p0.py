"""Inventory source plans and evidence without creating training labels."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import html
from itertools import combinations
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError

from audit_annotation import inspect_graph, image_checks, svg_openings

GCN = Path(__file__).resolve().parents[1]
ROOT = GCN.parent
RAW = ROOT / 'p-平面标注与数据处理/标注试样'
OUTPUT = GCN / 'experiments/GCN-V2/P0'
FLOOR = re.compile(r'地下[一二三123]层|1[0-9]\s*层|首层|地面层|[一二三四五六七八九1-9]\s*层|\b[1-9]F\b|ground floor|透析标准层', re.I)
SOURCE_URL = re.compile(r'https?://[^\s>)]+')
STRUCTURAL_BLOCKERS = {'missing_annotation', 'unreadable_annotation', 'missing_image', 'invalid_image_ref',
                       'image_unreadable', 'image_size_mismatch', 'duplicate_node_id',
                       'invalid_endpoint', 'too_few_nodes'}

# Candidate provenance only. Related buildings stay together until P1 identity review.
HOSPITALS = (
    ((44, 47), '桂平市人民医院'), ((45, 46, 48), '贵港市人民医院'),
    ((49, 50), '喀什地区第一人民医院'),
)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def write_csv(path, rows, fields=None):
    with path.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def semantic_context(number, title, image_path, note_path, notes):
    """Record working hypotheses, explicit floor text and its locator separately."""
    scope_lines = [line.strip() for line in notes.splitlines()
                   if not line.strip().startswith(('|', '![', '[', '>', '`'))]
    sources = [(relative(image_path), image_path.name),
               (relative(note_path), ' '.join(line for line in scope_lines[:25]
                                             if not re.search('其他楼层|楼层未|首层功能平面理解', line)))]
    match = next(((path, FLOOR.search(value)[0]) for path, value in sources if FLOOR.search(value)), ('', ''))
    if number in {82, 83}:
        match = (relative(note_path), '1F')
    if number == 24:
        match = ('', '')
    floor = {'一层': '首层', '1层': '首层', '1f': '首层', 'ground floor': '首层',
             '地面层': '首层'}.get(match[1].lower().replace(' ', ''), match[1])
    if match[1].lower() == 'ground floor':
        floor = '首层'
    # Project titles and note scope identify study-object candidates, not final classes.
    if number == 53:
        grain, building = '待定', '医院：二层整图需核用途'
    elif number <= 41 or number in {51, 52, 109}:
        grain, building = 'A', '医院'
    elif number in {42, 43, 44, 45, 46, 47, 48, 49, 50, 57, 58, 60, 65, 71, 73, 93, 94, 95, 98, 108, 110}:
        grain, building = 'B', '门诊楼／诊疗组团'
    else:
        grain, building = 'C', '诊所／基层医疗／局部医疗'
    ambiguous = (grain == 'A' and floor != '首层') or number in {
        17, 27, 42, 43, 44, 45, 46, 47, 48, 49, 50, 53, 58, 60, 78, 107, 109, 110
    }
    return {
        'building_candidate': building, 'grain_candidate': grain, 'grain_confirmed': False,
        'grain_evidence': '核对原图范围与楼层' if ambiguous else '项目题名、图名与标注说明初筛',
        'floor': floor or '未知', 'floor_evidence_path': match[0], 'floor_evidence_text': match[1],
        'source_urls': ' | '.join(dict.fromkeys(SOURCE_URL.findall(notes))),
        'project_title': title,
    }


def inspect_sample(number, project, annotations, issues, fingerprints, vocabulary):
    sample = {'sample_id': number, 'project_dir': relative(project), 'annotation': '',
              'image': '', 'svg': '', 'note': '', 'annotation_sha256': '', 'image_sha256': ''}
    flags = set()

    def issue(code, locator='', detail=''):
        flags.add(code)
        issues.append({'sample_id': number, 'code': code, 'locator': locator, 'detail': detail})

    def record(path):
        key = relative(path)
        fingerprints[key] = digest(path)
        return fingerprints[key]

    if len(annotations) != 1:
        issue('missing_annotation' if not annotations else 'unreadable_annotation', relative(project),
              f'{len(annotations)} canonical files')
        for path in project.iterdir():
            if path.is_file():
                record(path)
                if '原图' in path.stem:
                    sample.update(image=relative(path), image_sha256=fingerprints[relative(path)])
        return {**sample, 'status': '排除', 'issues': ';'.join(sorted(flags))}, None, []

    annotation = annotations[0]
    image = note = annotation
    notes = ''
    sample.update(annotation=relative(annotation), annotation_sha256=record(annotation))
    signature, pair_types, nodes = None, {}, {}
    try:
        data = json.loads(annotation.read_text(encoding='utf-8-sig'))
        image_name = data['image']['file']
        image = annotation.parent / image_name
        if Path(image_name).name != image_name or not image.resolve().is_relative_to(project.resolve()):
            issue('invalid_image_ref', image_name)
            image = annotation
        elif not image.is_file():
            issue('missing_image', image_name)
        else:
            sample.update(image=relative(image), image_sha256=record(image))
            try:
                agrees, signature = image_checks(image, tuple(data['image'][key] for key in ('width', 'height')))
                if not agrees:
                    issue('image_size_mismatch', sample['image'])
            except OSError as error:
                issue('image_unreadable', sample['image'], str(error))
        counts, openings, kinds, pair_types = inspect_graph(data, issue)
        sample.update(counts, relation_types=dict(kinds))
        if counts['usable_node_ids'] < 2:
            issue('too_few_nodes', sample['annotation'])
        if not counts['recorded_access']:
            issue('zero_access', sample['annotation'], '历史 PU 风险需要正例')
        if counts['unknown_type_nodes']:
            issue('unknown_function', sample['annotation'], str(counts['unknown_type_nodes']))
        if counts['uncertain_scope_nodes']:
            issue('uncertain_scope', sample['annotation'], str(counts['uncertain_scope_nodes']))
        for node in data['spaces']:
            vocabulary.update((field, str(node.get(field, ''))) for field in ('type', 'scope', 'level', 'name'))
            nodes[node['id']] = node
        svg = annotation.with_name('标注.svg')
        if svg.is_file():
            sample['svg'] = relative(svg)
            record(svg)
            try:
                svg_ids = svg_openings(svg)
                missing, extra = openings - svg_ids, svg_ids - openings
                if missing or extra:
                    issue('svg_opening_id_difference', relative(svg), f'JSON only {dict(missing)}; SVG only {dict(extra)}')
            except ParseError as error:
                issue('svg_unreadable', relative(svg), str(error))
        else:
            issue('missing_svg', relative(svg))
        note = annotation.with_name('标注说明.md')
        if note.is_file():
            sample['note'] = relative(note)
            record(note)
            notes = html.unescape(note.read_text(encoding='utf-8-sig'))
            for i, line in enumerate(notes.splitlines(), 1):
                if not line.lstrip().startswith('|') and re.search('尚有.{0,15}待确认|状态.{0,12}草稿|明确不通|确认不通|连续.{0,8}墙.{0,8}(撤|不通)|不直接相通', line):
                    issue('note_review_clue', f'{relative(note)}:{i}', line.strip()[:350])
        else:
            issue('missing_note', relative(note))
    except (OSError, ValueError, KeyError, TypeError) as error:
        issue('unreadable_annotation', sample['annotation'], str(error))
    sample.update(semantic_context(number, project.name.split('_', 1)[1], image, note, notes))
    if sample['floor'] == '未知':
        issue('floor_unverified', sample['note'])
    if not sample['source_urls']:
        issue('no_external_source_locator_in_note', sample['note'])
    if sample['grain_evidence'] == '核对原图范围与楼层':
        issue('grain_pending', sample['note'], sample['grain_candidate'])
    status = ('排除' if flags & STRUCTURAL_BLOCKERS else
              '暂缓' if 'zero_access' in flags else '结构可用候选')
    candidates = [
        {'sample_id': number, 'source': left, 'target': right,
         'source_name': nodes[left].get('name', ''), 'target_name': nodes[right].get('name', ''),
         'source_scope': nodes[left].get('scope', ''), 'target_scope': nodes[right].get('scope', ''),
         'audit_clue': '+'.join(sorted(types)), 'label': 'unknown'}
        for (left, right), types in sorted(pair_types.items())
        if 'access' not in types and types & {'shared_wall', 'service'} and left in nodes and right in nodes
    ]
    return {**sample, 'status': status, 'issues': ';'.join(sorted(flags))}, signature, candidates


def audit(output):
    output.mkdir(parents=True, exist_ok=True)
    all_annotations = set(RAW.rglob('annotation.json'))
    used, rows, issues, fingerprints, signatures, type_counts = set(), [], [], {}, {}, Counter()
    pair_review = []
    for project in sorted(p for p in RAW.iterdir() if p.is_dir() and re.match(r'\d+_', p.name)):
        number = int(project.name.split('_')[0])
        annotations = sorted(a for a in all_annotations if a.is_relative_to(project)
                             and not any('备份' in part or part == '临时核对' for part in a.relative_to(project).parts))
        used.update(annotations)
        row, signature, candidates = inspect_sample(number, project, annotations, issues, fingerprints, type_counts)
        rows.append(row)
        if signature is not None:
            signatures[number] = signature
        pair_review.extend(candidates)
    rows.sort(key=lambda row: row['sample_id'])
    by_id = {row['sample_id']: row for row in rows}
    parent = {key: key for key in by_id}
    evidence = []

    def root(key):
        while parent[key] != key:
            key = parent[key]
        return key

    def group(left, right, basis):
        parent[root(right)] = root(left)
        evidence.append({'left': left, 'right': right, 'basis': basis})

    for members, name in HOSPITALS:
        for other in members[1:]:
            if members[0] in by_id and other in by_id:
                group(members[0], other, '医院名一致: ' + name)
    for left, right in combinations(rows, 2):
        for key in ('annotation_sha256', 'image_sha256'):
            if left[key] and left[key] == right[key]:
                group(left['sample_id'], right['sample_id'], '完全相同: ' + key)
    near_matches = []
    for (left, a), (right, b) in combinations(signatures.items(), 2):
        distance = (a ^ b).bit_count()
        if distance <= 24:
            near_matches.append({'left': left, 'right': right, 'hamming_256': distance})
            group(left, right, '近重复待核: 256-bit dHash')
    group_members = defaultdict(list)
    for row in rows:
        row['provisional_source_group'] = f'G{root(row["sample_id"]):03d}'
        group_members[row['provisional_source_group']].append(row['sample_id'])
    historical = [{'path': relative(file), 'sha256': digest(file), 'status': '历史备份'}
                  for file in sorted(all_annotations - used)]
    fingerprints.update({entry['path']: entry['sha256'] for entry in historical})
    counted = [row for row in rows if 'nodes' in row]
    summary = {
        'numbered_projects': len(rows), 'missing_numbers': sorted(set(range(1, 111)) - by_id.keys()),
        'annotations_found': len(all_annotations), 'canonical_annotations': len(used),
        'noncanonical_annotations': historical, 'source_files_hashed': len(fingerprints),
        'status': dict(Counter(row['status'] for row in rows)),
        'candidate_grains': dict(Counter(row.get('grain_candidate', '无标注') for row in rows)),
        'provisional_groups': len(group_members), 'floors': dict(Counter(row.get('floor', '未知') for row in rows)),
        'semantic_distinct_values': dict(Counter(field for field, _ in type_counts)),
        'review_candidate_pairs': len(pair_review),
        'issue_counts': dict(Counter(row['code'] for row in issues)),
        'totals': {key: sum(row[key] for row in counted) for key in (
            'nodes', 'relation_rows', 'pairs', 'recorded_access', 'located_access', 'unlocated_access',
            'raw_confirmed_negative', 'unlabeled_pairs', 'isolated_nodes', 'valid_openings',
            'unknown_type_nodes', 'uncertain_scope_nodes', 'indoor_candidate_nodes', 'indoor_candidate_pairs',
            'indoor_recorded_access', 'indoor_located_access', 'indoor_unlocated_access')},
    }
    totals = summary['totals']
    if totals['pairs'] != totals['recorded_access'] + totals['unlabeled_pairs']:
        raise ValueError('The recorded access and unlabeled counts do not partition the candidate pairs.')
    changed = [name for name, checksum in fingerprints.items() if digest(ROOT / name) != checksum]
    if changed:
        raise RuntimeError('Input files changed during the audit: ' + '; '.join(changed))
    write_json(output / '审计统计.json', summary)
    write_json(output / '来源指纹.json', fingerprints)
    write_json(output / '来源分组草案.json', {'members': dict(group_members), 'evidence': evidence,
                                              'near_matches_to_review': near_matches, 'split': None})
    write_json(output / '关系监督统计.json', {'totals': summary['totals'], 'per_plan': [
        {key: value for key, value in row.items() if key in summary['totals'] or key in {
            'sample_id', 'status', 'grain_candidate', 'relation_types'}} for row in rows]})
    write_csv(output / '样本台账.csv', rows, list(dict.fromkeys(key for row in rows for key in row)))
    write_csv(output / '问题清单.csv', issues, ['sample_id', 'code', 'locator', 'detail'])
    write_csv(output / '困难负例复核候选.csv', pair_review,
              ['sample_id', 'source', 'target', 'source_name', 'target_name',
               'source_scope', 'target_scope', 'audit_clue', 'label'])
    write_csv(output / '语义原值统计.csv', [
        {'field': field, 'raw_value': value, 'nodes': count}
        for (field, value), count in sorted(type_counts.items())])
    print(json.dumps({key: value for key, value in summary.items() if key != 'noncanonical_annotations'},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    destination = parser.parse_args().output.resolve()
    if destination.is_relative_to(RAW.resolve()) or RAW.resolve().is_relative_to(destination):
        parser.error('Audit output must be outside the original annotation tree.')
    audit(destination)
