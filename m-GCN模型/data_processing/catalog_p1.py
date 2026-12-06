"""Build the P1 intake catalog and review table from the original annotation inventory."""

from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_p0 import GCN, OUTPUT, audit, digest, write_csv, write_json

CATALOG = GCN / 'datasets/v2'
REVIEW = OUTPUT.with_name('P1')
INTAKE_ROLES = ('annotation', 'image', 'svg', 'note')


def read_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def select_class(current, previous):
    number = int(current['sample_id'])
    if number == 107:
        return ('B', 'proposed', 'A-102 单层多学科门诊与社区健康中心，含牙科、医疗与药房等完整片区。')
    if number == 53:
        return ('A', 'user_confirmed', '按用户确认，采用一层口径归入 A 类；原始标注说明记录为二层。')
    candidate = previous['grain_candidate']
    if current['grain_candidate'] != candidate:
        raise ValueError(f'P0 candidate for sample {number} changed during the intake refresh')
    if 'grain_pending' in current['issues'].split(';'):
        return (candidate, 'needs_scope_review',
                '沿用 P0 候选。完整性、楼层或医疗组团范围仍需核对原图与说明。')
    return (candidate, 'proposed', '沿用 P0 候选，依据项目题名、图名和标注说明。')


def make_entry(current, previous, source_digests):
    number = int(current['sample_id'])
    candidate, status, reason = select_class(current, previous)
    files = {role: {'path': current[role], 'sha256': source_digests[current[role]]}
             for role in INTAKE_ROLES}
    floor = current['floor']
    floor_evidence = {'path': current['floor_evidence_path'], 'text': current['floor_evidence_text']}
    if number == 107:
        floor = '单层（楼层编号未记录）'
        floor_evidence = {'path': current['note'], 'text': '已按原图完成单层概念级标注。'}
    intake_floor = {'intake_floor': '一层'} if number == 53 else {}
    return {
        'sample_id': f'{number:02d}', 'project': current['project_title'],
        'sample_class': candidate, 'classification_status': status, 'classification_evidence': reason,
        'floor': floor, 'floor_evidence': floor_evidence, **intake_floor, 'files': files,
        'external_source_urls': current['source_urls'].split(' | ') if current['source_urls'] else [],
        'annotation_counts': {key: int(current[key]) for key in (
            'nodes', 'relation_rows', 'recorded_access', 'valid_openings')},
    }


def build_catalog(audit_dir):
    taxonomy_path = CATALOG / 'taxonomy.json'
    taxonomy = json.loads(taxonomy_path.read_bytes())
    words = read_rows(audit_dir / '语义原值统计.csv')
    for field, key in (('type', 'space_types'), ('level', 'levels')):
        observed = {row['raw_value'] for row in words if row['field'] == field}
        if observed != set(taxonomy[key]):
            raise ValueError(f'{field} codebook differs from observed values: {observed ^ set(taxonomy[key])}')

    previous = {row['sample_id']: row for row in read_rows(OUTPUT / '样本台账.csv')}
    current = read_rows(audit_dir / '样本台账.csv')
    source_digests = json.loads((audit_dir / '来源指纹.json').read_bytes())
    ids = [int(row['sample_id']) for row in current]
    if ids != list(range(1, 111)) or any(row['status'] != '结构可用候选' for row in current):
        raise ValueError('The refreshed audit does not contain 110 structurally usable numbered samples')

    samples = [make_entry(row, previous[row['sample_id']], source_digests) for row in current]
    counts = dict(Counter(sample['sample_class'] or 'unclassified' for sample in samples))
    if set(counts) - (set(taxonomy['sample_classes']) | {'unclassified'}):
        raise ValueError('Catalog contains a sample class missing from the taxonomy')
    annotations = {sample['files']['annotation']['path'] for sample in samples}
    if len(annotations) != len(samples):
        raise ValueError('Multiple samples reference the same annotation')

    manifest = {'dataset': 'mediplan-gcn-v2', 'status': 'intake_pending_user_confirmation',
                'taxonomy': {'path': 'taxonomy.json', 'version': taxonomy['version'], 'sha256': digest(taxonomy_path)},
                'sample_count': len(samples), 'files_indexed': len({file['path'] for sample in samples
                                                                  for file in sample['files'].values()}),
                'class_counts': counts,
                'classification_status_counts': dict(Counter(sample['classification_status'] for sample in samples)),
                'samples': samples}
    REVIEW.mkdir(parents=True, exist_ok=True)
    write_json(CATALOG / 'manifest.json', manifest)
    write_csv(REVIEW / '分类入库核对表.csv', [
        {'样本编号': sample['sample_id'], '项目': sample['project'], '样本类别': sample['sample_class'] or '待定',
         '分类状态': {'proposed': '拟入类', 'needs_scope_review': '范围待核', 'unclassified': '归类待定',
                  'user_confirmed': '用户已确认'}
         [sample['classification_status']], '分类依据': sample['classification_evidence'],
         '楼层': sample['floor'], '入库楼层口径': sample.get('intake_floor', ''),
         '楼层证据': sample['floor_evidence']['text'],
         '空间数': sample['annotation_counts']['nodes'],
         '标注说明': sample['files']['note']['path'], '原始标注': sample['files']['annotation']['path']}
        for sample in samples])
    print(json.dumps({key: value for key, value in manifest.items() if key != 'samples'},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    with TemporaryDirectory(prefix='mediplan-p1-intake-') as temp:
        audit(Path(temp))
        build_catalog(Path(temp))
