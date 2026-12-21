"""Re-read independently saved inspections. A is a point-only reference, never ranked as a candidate."""
from collections import Counter
from statistics import mean,median
from pathlib import Path
from hashlib import sha256
import sys
import platform

from shapely.geometry import shape
import shapely
import networkx as nx
import ortools
from experiments.layout02hf_audit import digest, table, read, save, ACCEPTANCE, ARCHIVE, fingerprint
from experiments.layout02hf_inputs import validate, FILES


def select(rows):
    passed = [v for v in rows if not v['hard'] and not v['reference']]
    def values(v):
        return [-v['passed'],-v['seats'],v['ratio'],v['patient_m'],v['public_service_m']]
    def beats(a,b):
        pairs = list(zip(values(a),values(b),strict=True))
        return all(x<=y for x,y in pairs) and any(x<y for x,y in pairs)
    front = [v for v in passed if not any(beats(w,v) for w in passed)]
    return dict(attempts=len(rows),eligible=len(passed),front=[v['name'] for v in front],
                selected=min(front,key=lambda v:(values(v),v['name']))['name'] if front else None)


def collect(root):
    signature = validate({k:read(root/'blind'/f'{k}.json') for k in FILES})
    ref = read(root/'A/floor.json')
    original = {k:shape(g) for k,g in ref['rooms_px'].items()}
    rows = []
    nodata = []
    snapshots = {}
    for stage in (root/'versions').iterdir():
        for source in stage.glob('*.txt'):
            snapshots[digest(source)] = str(source.relative_to(root))
    sample = read(root/'blind/brief.json')
    free = [v['id'] for v in sample['instances'] if v['level']!='core_block']
    for name in ['A',*[a+str(i) for a in 'BC' for i in range(1,7)]]:
        path = root/name
        v = read(path/'evaluation.json')
        assert v['input_sha256']==signature
        plan = read(path/'floor.json')
        assert v['geometry_sha256']==fingerprint(plan['rooms_px'])
        if name!='A':
            job = read(path/'generation.json')
            stamp = read(path/'started.json')
            assert all(h in snapshots for h in stamp['sources'].values())
            assert stamp['job']==job['job'] and stamp['input_sha256']==signature
            v.update(mode=job['job']['mode'],generation_s=job['elapsed_s'],rejection=job['rejection'])
            diffs = []
            for k in free:
                if k not in plan['rooms_px']:
                    continue
                a,b = original[k],shape(plan['rooms_px'][k])
                diffs.append(dict(id=k,iou=(a&b).area/(a|b).area,
                             shift_m=a.centroid.distance(b.centroid)*plan['unit_mm_per_px']/1000,
                             equal=a.equals(b)))
            v.update(median_iou=median(d['iou'] for d in diffs),unchanged=sum(d['equal'] for d in diffs),
                     median_shift_m=median(d['shift_m'] for d in diffs))
            table(path/'after_blind.csv',diffs)
        rows.append(v)
        nodata.extend(dict(name=name,id=k) for k in v['unknown'])
    choices = {a:select([v for v in rows if v['name'][0]==a]) for a in 'BC'}
    result = {v['name']:v for v in rows}
    for i in range(1,7):
        b,c = (read(root/f'{a}{i}/started.json') for a in 'BC')
        assert b['sources']==c['sources']
        assert {k:v for k,v in b['job'].items() if k!='mode'}=={k:v for k,v in c['job'].items() if k!='mode'}
    save(root/'evaluation.json',result)
    table(root/'comparison.csv',rows)
    table(root/'unverified.csv',nodata)
    save(root/'selection.json',choices)
    print(choices)
    for v in rows:
        print(v['name'],v.get('mode'),v['n'],v['passed'],v['tested'],v['seats'],
              *[round(v.get(k) or 0,3) for k in ['ratio','patient_m','public_service_m','median_iou',
                 'median_shift_m','generation_s']],v.get('unchanged'))


def seal(root):
    cases = read(root/'audit/provenance.json')['cases']
    for code,checks in cases.items():
        folder, = ARCHIVE.glob(code+'_*')
        assert {p.name:digest(p) for p in folder.iterdir() if p.is_file()}==checks
    files = [*Path('experiments').glob('layout02hf*.py'),*Path('tests').glob('test_layout02hf*.py'),
             *Path('../docs/layout/layout01-02').glob('Layout02H-F*.md')]
    save(root/'delivery.json',dict(source_sha256={p.as_posix():digest(p) for p in files},seed=2029,
         python=platform.python_version(),ortools=ortools.__version__,shapely=shapely.__version__,
         networkx=nx.__version__,model_tokens=0,originals_unchanged=True))
    ledger = root/'SHA256SUMS.txt'
    lines = [f"{digest(p)}  {p.relative_to(root).as_posix()}"
             for p in sorted(root.rglob('*')) if p.is_file() and p!=ledger]
    ledger.write_text('\n'.join(lines)+'\n','utf8')
    print(len(lines),'sealed')


if __name__=='__main__':
    (seal if sys.argv[2:]==['seal'] else collect)(ACCEPTANCE/sys.argv[1])
