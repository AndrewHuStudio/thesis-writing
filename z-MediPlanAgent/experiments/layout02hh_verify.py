"""Post-placement evidence. Never imported in blind construction."""
from collections import Counter
from pathlib import Path
from statistics import median
import sys
import zipfile
from hashlib import sha256
import platform

import networkx as nx
import shapely
import ortools
from shapely import union_all
from shapely.geometry import shape
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_audit import ARCHIVE,ACCEPTANCE,read,save,table,digest,fingerprint
from experiments.layout02hf_portals import materialize
from experiments.layout02hg_review import read_csv
from experiments.layout02hh_network import Network,choice
from experiments.layout02hh_feeders import bay
from experiments.layout02hh_evidence import regression,overlay
from experiments.layout02hh_review import program


def local_transfer(root):
    # Only the bounding region of a previously generated, rectangular local cluster.
    results={}
    for letter,tag in [('f','C5'),('g','C6')]:
        folder=ACCEPTANCE/f'layout02h-{letter}-20261214'
        data={k:read(folder/'blind'/f'{k}.json') for k in FILES}
        p=Network(data,dict(auto=True,order='direct',reverse=False))
        plan={k:shape(t) for k,t in read(folder/tag/'floor.json')['rooms_px'].items()}
        report=dict(choice=choice(p.info),options=p.info['options'],trials=[])
        for hub in sorted(p.hubs):
            groups=p.local(hub)
            if not (3<=len(groups)<=15 and all(len(c)==1 for c in groups)
                    and len(p.near(hub))==1 and not p.near(hub,p.K)):
                continue
            leaves={c[0] for c in groups}
            ids=leaves|{hub}
            space=union_all([plan[k] for k in ids])
            result=dict(hub=hub,ids=sorted(ids),fill=space.area/space.envelope.area)
            report['trials'].append(result)
            if not space.equals(space.envelope):
                result['skip']='irregular envelope'
                continue
            p.rear=p.street=next(iter(p.near(hub)))
            x,y,u,v=space.bounds
            bay(p,hub,x,u,y)
            doors=materialize(p,{j:p.cells[j] for j in ids})['doors']
            expected={w for e in p.edges if e['source'] in ids and e['target'] in ids
                      for w in e.get('evidence',[])}
            fresh=union_all([p.cells[k] for k in ids])
            result.update(changed=sum(not p.cells[k].equals(plan[k]) for k in leaves),
                    internal=len(expected),openings=len(doors),door_ids=sorted(expected),
                    shape_delta=(space^fresh).area,overlap=sum(p.cells[k].area for k in ids)-fresh.area,
                    area_delta=max(abs(p.cells[k].area/p.area[k]-1) for k in ids),
                    supported={w['id'] for w in doors}==expected and all(w['clear'] for w in doors))
        results[letter]=report
    save(root/'transfer.json',results)
    print([(k,[(t['hub'],t.get('supported',t.get('skip'))) for t in v['trials']]) for k,v in results.items()])


def compare(root):
    rows=read(root/'evaluation.json')
    ref=read(root/'A/floor.json')
    frames={}
    compact=[]
    for k,v in rows.items():
        folder=root/k
        if k=='C1':
            assert (root/'zero/C1/generation.json').exists() and v['hard']
            compact.append(dict(tag=k,version=1,ledger=v['ledger_n'],failure=v['rejection']))
            continue
        revision=2 if k in ('B1','B2','C2') else 3
        p=program(root/'revision2' if revision==2 else root)
        plan=read(folder/'floor.json')
        cats={v['id']:v['category'] for v in read_csv(root/'audit/evidence.csv')}
        overlay(p,cats,folder,folder)
        assert v['input_sha256']==validate(p.data)
        assert v['geometry_sha256']==fingerprint(plan['rooms_px'])
        if k!='A':
            raw=read(folder/'generation.json')
            fresh=materialize(p,{j:shape(t) for j,t in raw['geometry'].items()})
            assert fingerprint(fresh['rooms_px'])==v['geometry_sha256']
            for a,b in zip(plan['relations'],fresh['relations'],strict=True):
                assert a['relation']==b['relation']
                assert [(w['id'],w['segment_m']) for w in a['witnesses']]==[
                    (w['id'],w['segment_m']) for w in b['witnesses']]
            changes=[]
            for j,t in plan['rooms_px'].items():
                if j not in p.cores:
                    old,new=shape(ref['rooms_px'][j]),shape(t)
                    changes.append(dict(id=j,unchanged=old.equals(new),iou=(old&new).area/(old|new).area,
                                        shift_m=old.centroid.distance(new.centroid)*p.mm/1000))
            table(folder/'after-blind.csv',changes)
            frames[k]=dict(openings_replayed=len(plan['doors']),unchanged=sum(a['unchanged'] for a in changes),
                           median_shift=median(a['shift_m'] for a in changes))
        metrics={j:v[j] for j in ['passed','tested','seats','ratio','over3','entry_n','patient_n','patient_m',
            'public_service_n','public_service_m','residual_m2','largest_free','fragment_count','thin_parts',
            'under_1_2_m2','broad_3_m2','geometry_sha256','input_sha256']}
        compact.append(dict(tag=k,version=revision,ledger=v['ledger_n'],failure=v['hard'],**metrics))
        parts=read_csv(folder/'vacancy.csv')
        free=[]
        for i,part in enumerate(parts):
            a,n,b=(float(part[t]) for t in ('area_m2','clear_1_2','clear_3'))
            free.append(dict(**part,thin_m2=a-n,mid_m2=n-b,
                         priority='inspect contiguous reserve' if b>=50 else
                         'narrow strip' if float(part['aspect'])>5 else 'check local edge'))
        table(folder/'free-audit.csv',free)
    for i in range(2,7):
        a,b=[read(root/f'{arm}{i}'/'started.json') for arm in 'BC']
        assert a['input_sha256']==b['input_sha256'] and a['sources']==b['sources']
    table(root/'summary.csv',compact)
    save(root/'readback.json',frames)
    print(frames['C5'])


def seal(root):
    f=read(root/'freeze.json')
    assert all(digest(Path(k))==v for k,v in f['working'].items())
    assert digest(root/'frozen.zip')==f['archive']
    with zipfile.ZipFile(root/'frozen.zip') as book:
        assert all(sha256(book.read(k)).hexdigest()==v for k,v in f['files'].items())
    src,=ARCHIVE.glob('13_*')
    assert {t.name:digest(t) for t in src.iterdir() if t.is_file()}==read(root/'audit/audit.json')['sources']
    files=[*Path('experiments').glob('layout02hh*.py'),*Path('tests').glob('test_layout02hh*.py'),
           *Path('../docs/layout/layout01-02').glob('Layout02H-H*.md')]
    save(root/'delivery.json',dict(source_sha256={f.as_posix():digest(f) for f in files},
           original_hashes_checked=True,commit=f['commit'],python=platform.python_version(),
           networkx=nx.__version__,shapely=shapely.__version__,ortools=ortools.__version__,
           seed=2029,solver_model_tokens=0))
    manifest=root/'SHA256SUMS.txt'
    lines=[digest(t)+'  '+t.relative_to(root).as_posix() for t in sorted(root.rglob('*')) if t.is_file() and t!=manifest]
    manifest.write_text('\n'.join(lines)+'\n','utf8')
    print('sealed',len(lines))


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    if sys.argv[2:]==['seal']:
        seal(root)
    else:
        regression(root)
        local_transfer(root)
        compare(root)
