"""Independent geometry/port checks on saved evidence. No solver variables."""
from collections import Counter
from hashlib import sha256
from math import sqrt
from statistics import mean
import sys
import csv

import networkx as nx
from shapely import LineString, Polygon, box, union_all
from experiments.layout02g_cases import ACCEPTANCE, read, save, SELECT, CLINIC, ROOT, dimensions, shape
from experiments.layout02f_run import checked, SOURCES, fingerprint, F
from tools.layout_geometry.audit import audit_layout


def geometry(rec):
    if 'polygons' in rec:
        return {k:Polygon(v) for k,v in rec['polygons'].items()}
    return {k:box(x,y,x+w,y+h) for k,(x,y,w,h) in rec['boxes'].items()}


def space_test(poly,doors):
    # A movable rectangle occupying 36% of area against a corner.
    # Protect an approach square in front of every door. No real units implied.
    x,y,u,v=poly.bounds
    q=sqrt(poly.area)
    obstacle=union_all([s.buffer(2,cap_style='flat') for s in doors])
    for w,h in [(.8*q,.45*q),(.45*q,.8*q)]:
        for i in [x,u-w]:
            for j in [y,v-h]:
                trial=box(i,j,i+w,j+h)
                if poly.covers(trial) and trial.intersection(obstacle).area<1e-8:
                    return list(trial.bounds)


def inspect(d,rec):
    p=geometry(rec)
    assert set(p)==set(d['types'])==set(d['areas'])
    assert all(s.is_valid and s.area>0 and box(0,0,rec['side'],rec['side']).covers(s) for s in p.values())
    outer=union_all(list(p.values()))
    assert abs(outer.area-sum(s.area for s in p.values()))<1e-7
    error=[abs(s.area/d['areas'][k]-1) for k,s in p.items()]
    assert max(error)<=.0600001
    edges,entries,lines=[],[],[]
    ports={k:[] for k in p}
    for door in rec['metrics']['doors']:
        a,b=door['a'],door['b']
        line=LineString(door['segment'])
        assert abs(line.length-2)<1e-6 and p[a].boundary.buffer(1e-7).covers(line)
        assert all(line.disjoint(other) for other in lines)
        ports[a].append(line)
        lines.append(line)
        if b is not None:
            assert p[b].boundary.buffer(1e-7).covers(line)
            assert p[a].boundary.intersection(p[b].boundary).length>=3
            ports[b].append(line)
            edges.append(frozenset((a,b)))
        else:
            assert outer.envelope.boundary.buffer(1e-7).covers(line)
            entries.append((door['id'],a))
    assert Counter(edges)==Counter(map(frozenset,d['edges']))
    assert Counter(entries)==Counter(map(tuple,d['entries']))
    graph=nx.Graph()
    graph.add_nodes_from(p)
    graph.add_edges_from(d['edges'])
    reachable=set()
    for _,k in entries:
        reachable.update(nx.node_connected_component(graph,k))
    blocks={k:space_test(s,ports[k]) for k,s in p.items() if d['types'][k] in CLINIC}
    near=[min(pt.distance(line.centroid) for pt in points(s)) / sqrt(s.area)
          for k,s in p.items() if d['types'][k] in CLINIC for line in ports[k]]
    m=rec['metrics']
    return dict(n=len(p),edges=len(edges),entries=len(entries),reachable=len(reachable),
                disconnected=sorted(set(p)-reachable),error=mean(error),max_error=max(error),
                blocks=blocks,tested=len(blocks),fit=sum(bool(b) for b in blocks.values()),
                offset=mean(near) if near else None,fill=m['fill'],compact=m['compact'],
                parts=m['parts'],enclosed=m['enclosed'],loss=m.get('loss'))


def points(s):
    from shapely import Point
    return [Point(v) for v in s.exterior.coords]


def reference(d,case,prior):
    rr=[case['rooms'][k] for k in d['types']]
    vals=[]
    for r in rr:
        low,mid,high=prior.get(r['type'],{}).get('aspect',[1,1.45,2])
        vals.append(max(0,low-r['aspect'],r['aspect']-high))
    return mean(vals)


def validate(root):
    cases=read(root/'cases.json')
    prior=read(root/'stats.json')['train']['types']
    assert len(cases)==110
    for case in cases.values():
        for f in case['files'].values():
            assert sha256((ROOT.parent/f['path']).read_bytes()).hexdigest()==f['sha256']
    evidence={}
    for file in sorted(root.glob('*/*/comparison.json')):
        path=file.parent
        i=path.parent.name
        d=read(path/'program.json')
        case=cases[i]
        assert d['edges']==[e for e in case['access'] if set(e)<=d['types'].keys()]
        if path.name=='full':
            assert set(d['types'])==set(case['rooms'])
            assert d['entries']==[[e['id'],e['target']] for e in case['entrances']]
        comp=read(file)
        records=comp['trials']
        for label in ('fold','long'):
            if (path/(label+'.json')).exists():
                records[label]=read(path/(label+'.json'))
        row=dict(sample=i,scope=path.name,split=SELECT[i],winner=comp['winner'],
                 reference_loss=reference(d,case,prior),runs={})
        for name,rec in records.items():
            row['runs'][name]=dict(status=rec['status'])
            if rec.get('metrics'):
                row['runs'][name].update(inspect(d,rec))
        evidence[i+'-'+path.name]=row
    save(root/'verified.json',evidence)
    old=read(F/'metrics.json')
    table=[]
    for file in sorted(root.glob('D*/*/*/*/result.json')):
        rec=read(file)
        dest=file.parent
        n=int(file.parts[-4])
        mode,site=file.parts[-3:-1]
        inp=read(dest/'inputs.json')
        assert fingerprint(inp)==rec['input_hash']
        row=dict(series=file.parts[-5],n=n,mode=mode,site=site,status=rec['status'],audit_status=rec.get('audit'),bays=len(rec.get('side_wait',[])))
        table.append(row)
        if not (dest/'floor_layout.json').exists():
            continue
        layout=read(dest/'floor_layout.json')
        with checked(SOURCES[n]) as (store,src):
            assert all(inp[k]==src[k] for k in ('spatial_topology','design_brief'))
            check=audit_layout(store,layout)
        assert fingerprint(layout)==rec['geometry_hash']==check['layout']['sha256']
        assert check['status']==rec['audit']
        if check['status']!='passed':
            row['missing']=rec['unplaced']
            continue
        m=read(dest/'metrics.json')
        assert m['required']==m['access'] and m['doors']==len(layout['openings'])
        assert all(t['status']=='valid' for t in check['openings'])
        use=read(dest/'usage.json')
        assert len(use['failures'])==m['tested']-m['used']
        shapes={v['id']:shape(v) for v in layout['spaces']}
        for k,r in use['rooms'].items():
            w=r['witness'] or {}
            for v in list(w.get('items',{}).values())+w.get('seats',[]):
                assert shapes[k].buffer(1e-6).covers(box(*v))
        row.update(m)
        row['audit_seconds']=row.pop('audit')
        ref=next((r for r in old if r['n']==n and
                  (r['mode']==mode and ((r['phase']=='pilot' and site in ('base','revised')) or
                  (r['phase']=='site' and r['site']==site)) or n in (17,21) and r['mode']=='02E')),None)
        if ref:
            row.update({'prior_'+k:v for k,v in ref.items() if k in
                        ('seats','outer','courtyard','fill','corridor','occupied','used','passed',
                         'patient_outside','staff_outside','clean_supply_outside','soiled_material_outside')})
    checks=read(root/'D/21/end/base/minimum.json')
    assert checks['proved'] and checks['work_minimum_m2']==43
    evidence35=read(root/'D/35/proof/base/result.json')
    assert evidence35['edges']==56 and len(evidence35['K33'])==4
    feedback=[]
    for n,owner,reason in [(35,'Topology','复核四间房与三条公共邻边的物理直通语义'),
                           (21,'Analyst','复核分项交通面积、服务对象与总建边界')]:
        p=root/'D'/str(n)/('proof' if n==35 else 'end')/'base'
        inp=read(p/'inputs.json')
        proof=evidence35['K33'] if n==35 else checks['work_minimum_m2']
        ids=({v for pair in proof for side in pair for v in side} if n==35
             else {v['id'] for v in read(p/'audit.json')['spaces'] if v['type']=='corridor'})
        feedback.append(dict(n=n,target=owner,question=reason,proof=proof,inputs=fingerprint(inp),
                             instances=sorted(ids),state='offline_only',
                             affected=[v for v in inp['spatial_topology']['instance_plan']['relations']
                                       if any(k in v.values() for k in ids)]))
    save(root/'feedback.json',feedback)
    save(root/'open.json',table)
    with (root/'open.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in table for k in row)))
        writer.writeheader()
        writer.writerows(table)
    print('verified',len(evidence),sum('fit' in v for s in evidence.values() for v in s['runs'].values()),len(table))


if __name__=='__main__':
    validate(ACCEPTANCE/sys.argv[1])
