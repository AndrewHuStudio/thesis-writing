"""Post-blind comparison. Never imported by the constructive modules."""
from collections import Counter
from pathlib import Path
from statistics import median
import json
import platform
import sys
from hashlib import sha256
import sqlite3
import shapely
import ortools
import networkx
from shapely import LineString,box,union_all
from shapely.geometry import shape

from experiments.layout02hf_audit import ARCHIVE,ACCEPTANCE,read,save,digest,table,fingerprint
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_organize import Program
from experiments.layout02hf_score import select
from experiments.layout02hf_portals import metres
from experiments.layout02hg_frame import infer
from experiments.layout02hg_review import vacancy,read_csv


def records(root):
    p = Program({k:read(root/'blind'/f'{k}.json') for k in FILES})
    return p


def follow(root):
    prior = ACCEPTANCE/'layout02h-f-20261214'
    out = root/'followup'
    out.mkdir(exist_ok=True)
    p = records(prior)
    save(out/'transfer.json',infer(p))
    plan = read(prior/'C5/floor.json')
    rooms = {k:metres(shape(t),p.mm/1000) for k,t in plan['rooms_px'].items()}
    parts,v = vacancy(p,rooms)
    table(out/'vacancy.csv',parts)
    original = read(prior/'A/floor.json')
    usage = read(prior/'C5/usage.json')
    info = []
    for k,r in sorted(p.spaces.items()):
        if r['type']!='consultation':
            continue
        row = usage[k]
        info.append(dict(id=k,name=r['name'],level=r['level'],scope=r['scope'],area_m2=r['area_m2'],
                         doors=sum(k in (w['from_id'],w['to_id']) for w in plan['doors']),
                         trial=row['trial'],passed=row['passed'],reason=row['unverified'],
                         under_minimum=r['area_m2']<3.35*4.2 if row['trial']=='joint' else None))
    table(out/'consultations.csv',info)
    entry = next(e for e in p.data['site']['anchors'] if e['id']=='E07')
    save(out/'review.json',dict(input=validate(p.data),vacancy=v,entry=entry,
         offset_m=entry['offset_px']*p.mm/1000,antechamber=shape(original['rooms_px'][entry['target']]).bounds,
         service_room=shape(original['rooms_px']['S047']).bounds,access=list(p.graph['S047']),
         missing_edges=[e for e in p.edges if 'S047' in [e['target'],e['source']]],
         initial_fails=read(prior/'C5/evaluation.json')['failed'],
         unchanged=digest(prior/'SHA256SUMS.txt')))
    print(v)


def verify_paths(folder,p):
    plan = read(folder/'floor.json')
    rooms = {k:metres(shape(t),p.mm/1000) for k,t in plan['rooms_px'].items()}
    paths = read(folder/'routes.json')
    contacts = {r['id'] for r in read_csv(folder.parent/'audit/evidence-reviewed.csv')
                if r['category'] in ('conceptual access','opening unresolved')}
    confidence = []
    waiting = paths['waiting']
    blocks = {k:union_all([box(*b) for b in v.get('accepted',[])]) for k,v in waiting.items()}
    hazards = []
    count = 0
    for k,g in blocks.items():
        assert rooms[k].buffer(1e-6).covers(g)
        assert abs(g.area-len(waiting[k]['accepted'])*.72)<1e-6
    for trip in paths['scenarios']:
        relies_on = sorted(contacts.intersection(edge for leg in trip['parts'] for edge in leg['via']))
        confidence.append(dict(kind=trip['kind'],start=trip['start'],goal=trip['goal'],
                               verified=trip['verified'],contact_only=relies_on,
                               supported_without_contact=trip['verified'] and not relies_on))
        if not trip['verified']:
            continue
        total = 0
        for leg in trip['parts']:
            pts = leg['points_m']
            k = leg['space_id']
            line = LineString(pts)
            assert (line-rooms[k]).length<1e-6
            assert rooms[k].boundary.distance(LineString(pts[1:-1]))>=.6-1e-6
            if k in blocks and line.distance(blocks[k])<.6-1e-6:
                hazards.append([trip['goal'],k])
            total+=line.length
            count+=1
        assert abs(total-trip['length_m'])<1e-6
    table(folder/'route-evidence.csv',confidence)
    supported = Counter(r['kind'] for r in confidence if r['supported_without_contact'])
    return dict(checked_legs=count,chair_conflicts=hazards,without_concept=dict(supported),
                after_seat_pairs=sum(t.get('pairs',0) for t in waiting.values()))


def collect(root):
    p = records(root)
    header = read(root/'freeze.json')
    assert all(digest(Path(f))==v for f,v in header['sources'].items())
    assert all(digest(Path(f))==v or sha256(Path(f).read_bytes().replace(b'\n',b'\r\n')).hexdigest()==v
               for f,v in header['prior']['source_sha256'].items())
    db = sqlite3.connect((root/'trial.sqlite3').as_uri()+'?mode=ro',uri=True)
    assert {k:json.loads(v) for k,v in db.execute('select kind,value from documents')}==p.data
    db.close()
    known = {digest(v) for v in (root/'versions').rglob('*.txt')}
    base = read(root/'A/floor.json')['rooms_px']
    rows,missing = {},[]
    for key in ['A',*[a+str(j) for a in 'BC' for j in range(1,7)]]:
        folder = root/key
        v = read(folder/'evaluation.json')
        plan = read(folder/'floor.json')
        assert validate(p.data)==v['input_sha256']
        assert v['geometry_sha256']==fingerprint(plan['rooms_px'])
        assert len(read_csv(folder/'relations.csv'))==len(p.edges)
        if key!='A':
            start = read(folder/'started.json')
            assert start['policy_sha256']==read(root/'organization.json')['policy_sha256']
            assert set(start['sources'].values())<=known
            assert start['sources']==read(root/('B'+key[1:])/'started.json')['sources']
            check = verify_paths(folder,p)
            if check['chair_conflicts']:
                v['hard'].append('chair conflict')
            v.update(check)
            changes = []
            for k,g in plan['rooms_px'].items():
                if k not in p.cores:
                    a,b = shape(base[k]),shape(g)
                    changes.append(dict(id=k,equal=a.equals(b),iou=(a&b).area/(a|b).area,
                                        shift=a.centroid.distance(b.centroid)*p.mm/1000))
            table(folder/'after_blind.csv',changes)
            v.update(unchanged=sum(t['equal'] for t in changes),median_shift=median(t['shift'] for t in changes))
        rows[key]=v
        missing.extend(dict(candidate=key,id=k,reason=why['unverified'])
                       for k,why in read(folder/'usage.json').items() if why['passed'] is None)
    choice = {a:select([v for k,v in rows.items() if k.startswith(a)]) for a in 'BC'}
    save(root/'evaluation.json',rows)
    save(root/'selection.json',choice)
    table(root/'comparison.csv',list(rows.values()))
    table(root/'unverified.csv',missing)
    print(choice)
    for k,v in rows.items():
        print(k,v['hard'],v['passed'],v['seats'],v.get('chair_conflicts'),v.get('unchanged'))


def seal(root):
    files = [*Path('experiments').glob('layout02hg*.py'),*Path('tests').glob('test_layout02hg*.py'),
             *Path('../docs/layout/layout01-02').glob('Layout02H-G*.md')]
    for n in [19,20]:
        folder, = ARCHIVE.glob(f'{n}_*')
        orig = read(ACCEPTANCE/'layout02h-f-20261214/audit/provenance.json')['cases'][str(n)]
        assert orig=={p.name:digest(p) for p in folder.iterdir() if p.is_file()}
    save(root/'delivery.json',dict(source_sha256={f.as_posix():digest(f) for f in files},
         python=platform.python_version(),shapely=shapely.__version__,networkx=networkx.__version__,
         ortools=ortools.__version__,seed=2029,experiment_model_tokens=0,originals_unchanged=True))
    log = root/'SHA256SUMS.txt'
    rows = [digest(p)+'  '+p.relative_to(root).as_posix() for p in sorted(root.rglob('*')) if p.is_file() and p!=log]
    log.write_text('\n'.join(rows)+'\n','utf8')
    print('sealed',len(rows))


if __name__=='__main__':
    dest = ACCEPTANCE/sys.argv[1]
    if sys.argv[2:]==['seal']:
        seal(dest)
    else:
        follow(dest)
        collect(dest)
