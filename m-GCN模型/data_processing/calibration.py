"""Bind measurements to the exact audited annotation raster before export."""
import hashlib
import json
import math
from pathlib import Path, PurePosixPath

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / 'm-GCN模型/experiments/20261111_01-53_训练数据审计'
BASE = ROOT / 'm-GCN模型/datasets/单层医院_v1'
OUT = BASE.with_name('单层医院_米制标定_v1')
MAX_RELATIVE_DIFFERENCE = 0.02


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def audit_path(legacy):
    parts = PurePosixPath(legacy).parts
    return ROOT.joinpath(*parts[parts.index('p-平面标注与数据处理'):])


def output_directory(path):
    out = Path(path).resolve()
    if (out == BASE or BASE in out.parents or out in BASE.parents
            or (out.is_relative_to(ROOT) and not out.is_relative_to(BASE.parent))):
        raise ValueError('Use a separate output; repository datasets belong under m-GCN模型/datasets')
    return out


def verify_record(row, expected):
    plan = row['plan_id']
    audit = read(AUDIT / '逐图审计' / (plan + '.json'))
    annotation = audit_path(audit['annotation'])
    base = audit_path(audit['source'])
    original = ROOT / 'i-医院门诊平面' / base.name
    for role, path, checksum in [('original', original, audit['source_image_sha256']),
                                 ('base_image', base, expected[base]),
                                 ('annotation', annotation, expected[annotation])]:
        key = 'base_sha256' if role == 'base_image' else role + '_sha256'
        if (ROOT / row[role]).resolve() != path.resolve() or sha(path) != row[key] or row[key] != checksum:
            raise ValueError(f'{plan}: {role} source or hash mismatch')
    metadata = read(annotation)['image']
    if (row['original_sha256'] != row['base_sha256'] or metadata['file'] != base.name
            or row['registration'] != 'identical_bytes'):
        raise ValueError(plan + ': original-to-base registration requires review')
    w, h = row['size_px']
    with Image.open(base) as im:
        if im.size != (w, h) or [w, h] != [metadata['width'], metadata['height']]:
            raise ValueError(plan + ': annotation dimensions mismatch')
    status = row['status']
    if status not in {'已标定', '待复核', '缺少依据'}:
        raise ValueError(plan + ': unresolved review status')
    scales = []
    for m in row['measurements']:
        a, b = m['endpoints_px']
        if not all(len(p) == 2 and 0 <= p[0] < w and 0 <= p[1] < h for p in (a, b)):
            raise ValueError(plan + ': endpoint outside base image')
        length = math.dist(a, b)
        if not (length > 0 and math.isfinite(m['meters']) and m['meters'] > 0 and m['basis']
                and math.isclose(length, m['pixels'], rel_tol=1e-9)):
            raise ValueError(plan + ': invalid measurement')
        scales.append(m['meters'] / length)
    deltas = [(s / scales[0] - 1) * 100 for s in scales[1:]]
    if len(deltas) != len(row['check_difference_percent']) or not all(
        math.isclose(a, b, abs_tol=1e-8) for a, b in zip(deltas, row['check_difference_percent'])
    ):
        raise ValueError(plan + ': reported scale differences disagree with measurements')
    scale = row['meters_per_pixel']
    if status == '已标定':
        if not scales or scale is None or not math.isclose(scales[0], scale, rel_tol=1e-10):
            raise ValueError(plan + ': primary measurement disagrees with scale')
        if any(abs(s / scale - 1) > MAX_RELATIVE_DIFFERENCE for s in scales[1:]):
            raise ValueError(plan + ': conflicting measurements')
    elif scale is not None:
        raise ValueError(plan + ': unresolved record has metric scale')


def audited_hashes():
    return {audit_path(k): v for k, v in read(AUDIT / '原文件哈希_检查前.json').items()}


def load_calibrations(path):
    rows = read(path)
    by_plan = {r['plan_id']: r for r in rows}
    plans = [e['plan_id'] for e in read(BASE / 'manifest.json')['plans']]
    if len(rows) != 53 or len(set(plans)) != 53 or set(by_plan) != set(plans):
        raise ValueError('Expected exactly one calibration record per audited plan')
    expected = audited_hashes()
    for row in rows:
        verify_record(row, expected)
    return by_plan
