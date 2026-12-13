"""Re-read exported segments and polygons. No candidate generator or placement data needed."""
from collections import Counter
from copy import deepcopy
import csv
from hashlib import sha256
from statistics import mean
import sys

from shapely import LineString, Polygon, union_all, get_parts
from shapely.geometry import shape
from experiments.layout02e_use import fit_rooms, network_use
from experiments.layout02f_use import evaluate
from experiments.layout02f_run import checked, SOURCES, audit_layout, fingerprint, materialize
from experiments.layout02h_boundary import mask, ACCEPTANCE, save, read


def inverse(p,m):
    return round(1000*p[1])-m['to_site_mm'][5], m['to_site_mm'][4]-round(1000*p[0])


def local(layout,m):
    result=deepcopy(layout)
    def point(p):
        return [v/1000 for v in inverse(p,m)]
    for s in result['spaces']:
        assert not s['polygon']['holes']
        s['polygon']['exterior']=list(map(point,s['polygon']['exterior']))
    for d in result['openings']:
        d['segment']=list(map(point,d['segment']))
    return result


def check_geometry(layout,m,inp,fixed=True):
    topo=inp['spatial_topology']
    ids={s['id'] for s in topo['instances']}
    shell,court,floor=[shape(m[k]) for k in ('shell','court','floor')]
    cores=union_all(list(map(shape,m['cores'])))
    rooms={s['id']:Polygon([inverse(p,m) for p in s['polygon']['exterior']]) for s in layout['spaces']}
    assert set(rooms)==ids and len(rooms)==len(layout['spaces'])
    assert all(not s['polygon']['holes'] for s in layout['spaces'])
    assert all(p.is_valid and p.area>0 for p in rooms.values())
    occupied=union_all(list(rooms.values()))
    overlap=sum(p.area for p in rooms.values())-occupied.area
    issues=[]
    if overlap>0:
        issues.append('overlap')
    if fixed and not floor.covers(occupied):
        issues.append('mask')
    def pair(a,b):
        return tuple(sorted((a,b)))
    wanted=Counter(pair(r['from_id'],r['to_id']) for r in topo['instance_plan']['relations'] if r['kind']=='access')
    doors=Counter()
    outside=[]
    records=[]
    for o in layout['openings']:
        i,j=o['from_id'],o['to_id']
        if j:
            doors[pair(i,j)]+=1
            wall=rooms[i].boundary & rooms[j].boundary
        else:
            outside.append(i)
            wall=rooms[i].boundary & (shell.boundary if fixed else occupied.boundary)
        line=LineString([inverse(p,m) for p in o['segment']])
        valid=wall.covers(line) and line.length>=1200 and len(line.coords)==2
        if not valid:
            issues.append(o['id'])
        records.append(dict(id=o['id'],a=i,b=j,width=line.length/1000,shared=wall.length/1000,valid=valid))
    if doors!=wanted or outside!=topo['instance_connectivity']['entrance_node_ids']:
        issues.append('relations')
    residual=floor-occupied
    return dict(issues=issues,doors=records,overlap=overlap/1e6,outer=(occupied-shell).area/1e6,
                in_court=(occupied & court).area/1e6,in_cores=(occupied & cores).area/1e6,
                net=floor.area/1e6,shell=shell.area/1e6,court=court.area/1e6,cores=cores.area/1e6,
                used=occupied.area/1e6,fill=(occupied & floor).area/floor.area,
                match=(occupied.boundary & shell.boundary).length/shell.length,
                residual=residual.area/1e6,pieces=sorted([v.area/1e6 for v in get_parts(residual)],reverse=True),
                edges={k:dict(facade=(p.boundary & shell.boundary).length/1000,
                              court=(p.boundary & court.boundary).length/1000) for k,p in rooms.items()})


def assess(folder,m,inp,store):
    layout=read(folder/'floor_layout.json')
    result=read(folder/'result.json')
    assert result['geometry_hash']==fingerprint(layout)
    check=check_geometry(layout,m,inp,not folder.name.startswith('A'))
    assert not check['issues'],check['issues']
    audit=audit_layout(store,layout)
    assert audit['status']==result['audit']=='passed'
    separate=[r for r in audit['access'] if r['kind']=='separate']
    assert len(separate)==9 and all(not r['opening_ids'] for r in separate)
    check['separate_without_doors']=len(separate)
    routes=network_use(layout,audit)
    usage=evaluate(layout,audit)
    assert routes['blocked']==read(folder/'routes.json')['blocked']
    assert usage['failures']==read(folder/'usage.json')['failures']
    info={s['id']:s for s in audit['spaces']}
    _,fits=fit_rooms(local(layout,m),{k:s['type'] for k,s in info.items()},False)
    check['rotation_fits']=fits
    check['remaining']=[k for k in usage['failures'] if not fits.get(k)]
    check['mean_path']={kind:mean(r['length'] for r in routes['routes'] if r['kind']==kind)
                        for kind in {r['kind'] for r in routes['routes']}}
    check['blocked']=routes['blocked']
    assert len(routes['routes'])==21 and not routes['blocked']
    table=[]
    for k,s in info.items():
        x,y,u,v=s['bounds_m']
        target=s['brief_area_target']
        table.append(dict(id=k,name=s['name'],group=s['group_id'],area=s['area_m2'],
                          target=target['value'] if target else None,short=min(u-x,v-y),long=max(u-x,v-y),
                          aspect=max(u-x,v-y)/min(u-x,v-y),**check['edges'][k],
                          original='untested' if k in usage['unknown'] else 'failed' if k in usage['failures'] else 'passed',
                          additional_fit=bool(fits.get(k))))
    save(folder/'review.json',check)
    with (folder/'quality.csv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(table[0]))
        out.writeheader()
        out.writerows(table)
    print(folder.name,{k:v for k,v in check.items() if k not in ['doors','edges','rotation_fits']})


def door_control(root,store,inp):
    """Undo the sample portal adjustment alone, keeping the final exterior entry."""
    dest=root/'Cdoor'
    m=read(root/'C/mask.json')
    layout=read(root/'C/floor_layout.json')
    key,old,new=read(root/'C/result.json')['portal_changes'][0]
    door=next(o for o in layout['openings'] if o['id']==key)
    def site(points):
        return [[round(m['to_site_mm'][4]/1000-y,3),round(m['to_site_mm'][5]/1000+x,3)]
                for x,y in points]
    assert door['segment']==site(new)
    door['segment']=site(old)
    assert check_geometry(layout,m,inp)['issues']==[]
    if not dest.exists():
        dest.mkdir()
        save(dest/'mask.json',m)
        rec=dict(status='ablation',strategy='Cdoor',input_hash=fingerprint(inp),hubs=[],reserved=[])
        materialize(dest,store,inp,layout,rec)
    assert layout==read(dest/'floor_layout.json')
    assert read(dest/'routes.json')['blocked']==[['f_sample','brief:diagnostic_wait:1']]
    assert read(root/'C/routes.json')['blocked']==[]


def verify(root):
    for path in (root/'boundary').glob('H[1-5].json'):
        r=read(path)
        assert sha256((root/r['source']).read_bytes()).hexdigest()==r['sha256']
    row=read(root/'boundary/H5.json')
    with checked(SOURCES[17]) as (store,inp):
        assert inp==read(root/'inputs.json')
        door_control(root,store,inp)
        log={}
        for path in sorted(root.glob('*/result.json')):
            d=path.parent
            r=read(path)
            assert r['input_hash']==fingerprint(inp)
            m=read(d/'mask.json')
            assert m['source']==row['sha256']
            shell,court,cores,floor=mask(row,m['mm_per_px'])
            if m['margin_mm']:
                floor=floor.buffer(-m['margin_mm'],join_style='mitre')
            assert floor.equals(shape(m['floor'])) and shell.equals(shape(m['shell']))
            assert court.equals(shape(m['court'])) and union_all(cores).equals(union_all(list(map(shape,m['cores']))))
            if (d/'floor_layout.json').exists():
                previous=read(d/'floor_layout.json')
                assert fingerprint(previous)==r['geometry_hash']
                replay=audit_layout(store,previous)
                assert replay['status']==r['audit']
                if r['audit']=='passed':
                    assert network_use(previous,replay)['blocked']==read(d/'routes.json')['blocked']
            rec={k:r.get(k) for k in ['status','audit','blocked','geometry_hash','generation_s']}
            if (d/'search.json').exists():
                rec['reasons']=dict(Counter(t for _,t in read(d/'search.json')))
            log[d.name]=dict(scale=m['mm_per_px'],margin=m['margin_mm'],**rec)
        for a in ['A','C']:
            assert log[a]['geometry_hash']==log[a+'Repeat']['geometry_hash']
        assert read(root/'Bmain/mask.json')==read(root/'C/mask.json')
        for a in ['A','C','Cplus']:
            m=read(root/('C' if a=='A' else a)/'mask.json')
            assess(root/a,m,inp,store)
        save(root/'verification.json',log)


if __name__=='__main__':
    verify(ACCEPTANCE/sys.argv[1])
