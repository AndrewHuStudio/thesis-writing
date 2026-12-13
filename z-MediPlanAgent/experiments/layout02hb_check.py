"""Reopen exported evidence and test clear paths after placing actual seat rectangles."""
from collections import Counter
from copy import deepcopy
from itertools import combinations, product
from statistics import mean
from math import hypot
import csv
import sys

from shapely import box, Polygon, LineString, Point, get_parts, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape
from experiments.layout02hb_run import BASE, ROOT, ACCEPTANCE, read, save, fingerprint, trace, checked, SOURCES
from experiments.layout02h_review import local, check_geometry, fit_rooms
from experiments.layout02f_use import evaluate
from tools.layout_contract import INPUT_FIELDS
from tools.layout_geometry.audit import audit_layout
from tools.layout_geometry.routes import clear_path, inner_portal, visible_path


def independent(layout, m, inp):
    if shape(m['court']).is_empty:
        # An empty GeometryCollection has no boundary in GEOS. A polygon has an empty one.
        from shapely.geometry import mapping
        m=dict(m,court=mapping(Polygon()))
    # Use the locked 02H-A geometry audit, mapping the translated H4 drawing
    # to its expected temporary coordinate frame without moving any portal.
    if m['to_site_mm'][:4]==[0,-1,1,0]:
        return check_geometry(layout,m,inp)
    assert m['to_site_mm'][:4]==[1,0,0,1]
    x,y=m['to_site_mm'][4:]
    temp=deepcopy(layout)
    def rotate(pt):
        return [-pt[1],pt[0]]
    for s in temp['spaces']:
        s['polygon']['exterior']=list(map(rotate,s['polygon']['exterior']))
    for d in temp['openings']:
        d['segment']=list(map(rotate,d['segment']))
    return check_geometry(temp,dict(m,to_site_mm=[0,-1,1,0,-y,x]),inp)


def seat_pass(poly,doors,seats):
    surface=poly-union_all([box(*v) for v in seats])
    blocked=[]
    for d,e in combinations(doors,2):
        if not clear_path(surface,d['segment_m'],e['segment_m'],1.2):
            blocked.append([d['id'],e['id']])
    return blocked


def extra_seats(poly,doors,audit,k):
    """Test repeated rows with explicit access points, not counted in the legacy score."""
    circulation=[LineString(part['points_m']) for r in audit['circulation'] if r['kind']=='patient'
                 for part in r['parts'] if part['space_id']==k and len(part['points_m'])>1]
    keep=union_all([union_all(circulation).buffer(.6),*[LineString(d['segment_m']).buffer(.9) for d in doors]])
    x,y,u,v=poly.bounds
    best=dict(seats=[],stands=[])
    for axis,reverse,phase,spacing in product([0,1],[0,1],[0,.3],[0,3.8,4.2,4.6,4.8,5.4,5.8,6.0]):
        length,depth=(u-x,v-y) if axis==0 else (v-y,u-x)
        def xy(i,j):
            z=depth-j if reverse else j
            return (x+i,y+z) if axis==0 else (x+z,y+i)
        choices=[]
        if spacing and depth<spacing:
            continue
        count=2 if spacing else int((depth+.01)/2.5)
        for row in range(count):
            z=spacing*row if spacing else 2.5*row
            sign=-1 if spacing and row else 1
            for i in range(int((length-phase+1e-6)/.6)):
                t=phase+i*.6
                seat=box(*xy(t,z),*xy(t+.6,z+sign*1.2))
                stand=Point(xy(t+.3,z+sign*1.84))
                if not poly.buffer(1e-7).covers(seat) or (seat & keep).area>1e-8:
                    continue
                if not poly.contains(stand) or stand.distance(poly.boundary)<.602:
                    continue
                choices.append((seat,stand))
        if len(choices)<=len(best['seats']):
            continue
        free=poly-union_all([s for s,_ in choices])
        starts=[inner_portal(free,d['segment_m'],.603) for d in doors]
        if not all(starts):
            continue
        for part in get_parts(free.buffer(-.602)):
            if not all(part.covers(Point(q)) for q in starts):
                continue
            kept=[(s.bounds,list(a.coords[0])) for s,a in choices if part.covers(a)]
            seats=[s for s,_ in kept]
            if len(seats)>len(best['seats']) and not seat_pass(poly,doors,seats):
                best=dict(seats=seats,stands=[a for _,a in kept])
    return best


def review(root,folder,inp,store,*,expected_mask=None):
    name=folder.name
    n=len(inp['spatial_topology']['instances'])
    old=name in ['A','C']
    target=root/('prior-'+name) if old else folder
    target.mkdir(exist_ok=True)
    m=trace('H5',17) if old else read(folder/'mask.json')
    if expected_mask is None:
        expected_mask=trace('H5' if n==17 else 'H4',n,n==63)
    assert fingerprint(m)==fingerprint(expected_mask)
    layout=read(folder/'floor_layout.json')
    result=read(folder/'result.json')
    assert result['geometry_hash']==fingerprint(layout)
    assert result['input_hash']==fingerprint(inp)
    assert all(layout[k]==inp[k] for k in INPUT_FIELDS)
    check=independent(layout,m,inp)
    if name!='A':
        assert not check['issues'] and not any(check[k] for k in ('overlap','outer','in_court','in_cores'))
        from tools.layout_generation import mm_polygon
        site=union_all([mm_polygon(v['polygon']) for v in inp['site']['buildable_areas']])
        assert site.covers(affine_transform(shape(m['shell']),m['to_site_mm']))
    audit=audit_layout(store,layout)
    assert audit['status']==result['audit']=='passed'
    assert audit['circulation']==read(folder/'audit.json')['circulation']
    assert all(not r['opening_ids'] for r in audit['access'] if r['kind']=='separate')
    metrics=result['metrics']
    routes=read(folder/'routes.json')
    assert len(routes['blocked'])==result['blocked']
    assert routes['blocked'] or len(routes['routes'])==len(inp['spatial_topology']['instance_plan']['circulation'])
    info={s['id']:s for s in audit['spaces']}
    rooms={s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
    check['portal_failures']=[]
    exterior={}
    for d in layout['openings']:
        for k in [d['from_id'],d['to_id']]:
            if k and not inner_portal(rooms[k],d['segment'],.6):
                check['portal_failures'].append([k,d['id']])
        if not d['to_id'] and name!='A':
            site=Polygon(inp['site']['boundary']['polygon']['exterior'])
            shell=affine_transform(shape(m['shell']),m['to_site_mm'])
            full=Polygon([(round(x)/1000,round(y)/1000) for x,y in shell.exterior.coords])
            anchor=next(o for o in inp['site']['entrance_anchors'] if o['id']==d['from_id'])
            mid=LineString(d['segment']).centroid.coords[0]
            path=visible_path(site-full,tuple(anchor['point']),mid)
            exterior[d['from_id']]=dict(path=path,length=LineString(path).length if path else None)
    check['shell_approaches']=exterior
    usage=evaluate(layout,audit)
    assert usage['failures']==read(folder/'usage.json')['failures']
    fits={}
    if n==17:
        _,fits=fit_rooms(local(layout,m),{k:s['type'] for k,s in info.items()},False)
    remaining=[k for k in usage['failures'] if not fits.get(k)]
    check.update(rotation_fits=fits,remaining=remaining)
    check['waiting']={}
    for k,record in usage['rooms'].items():
        if record['kind']!='hall':
            continue
        doors=[d for d in audit['openings'] if d['id'] in record['doors']]
        seats=(record['witness'] or {}).get('seats',[])
        blocked=seat_pass(rooms[k],doors,seats)
        extra=extra_seats(rooms[k],doors,audit,k) if n==17 and not routes['blocked'] else None
        check['waiting'][k]=dict(legacy=len(seats),blocked=blocked,extra=extra)
    rows=[]
    for k,s in info.items():
        row=usage['rooms'][k]
        state='unknown' if k in usage['unknown'] else 'failed' if k in remaining else (
            'rotation' if k in usage['failures'] else 'passed')
        target_area=s['brief_area_target']
        rows.append(dict(id=k,name=s['name'],group=s['group_id'],target=target_area and target_area['value'],
                         area=s['area_m2'],short=s['enclosing_short_m'],long=s['enclosing_long_m'],
                         doors=','.join(row['doors']),test=row['level'],outcome=state,**check['edges'][k]))
    with (target/'rooms.csv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    save(target/'review.json',check)
    tested=n-len(usage['unknown'])
    count=Counter(r['kind'] for r in audit['access'])
    return dict(n=n,hash=result['geometry_hash'],access=count['access'],separate=count['separate'],
        openings=len(layout['openings']),routes=len(audit['circulation']),blocks=routes['blocked'],
        tested=tested,original=tested-len(usage['failures']),passed=tested-len(remaining),failed=remaining,
        seats=usage['seats'],wait_block=sum(len(w['blocked']) for w in check['waiting'].values()),
        additional=sum(len((w['extra'] or {}).get('seats',[])) for w in check['waiting'].values()),
        gross=check['used']/.9,traffic=metrics['corridor_m2'],fill=check['fill'],
        groups=metrics['continuous_group_count'],targets=metrics['room_targets_within_1pct'],
        length={kind:mean(r['length'] for r in routes['routes'] if r['kind']==kind)
                for kind in sorted(set(r['kind'] for r in routes['routes']))})


def caliper(shell):
    """Smallest separation of parallel support lines of the traced convex hull, in m."""
    ring=list(shell.convex_hull.exterior.coords)
    spans=[]
    for (x,y),(u,v) in zip(ring,ring[1:]):
        offsets=[(a*(v-y)-b*(u-x))/hypot(u-x,v-y) for a,b in ring]
        spans.append(max(offsets)-min(offsets))
    return min(spans)/1000


def transfer_checks(root):
    records=[]
    for folder in sorted(root.glob('transfer-*')):
        _,key,count=folder.name.split('-')
        n=int(count)
        m=read(folder/'mask.json')
        expected=trace(key,n,key=='H4' and n==63)
        for k in ['floor','court','shell','cores','source','mm_per_px']:
            assert fingerprint(m[k])==fingerprint(expected[k])
        qs=read(folder/'summary.json')
        inp=read(root/f'inputs{n}.json')
        assert qs['input_hash']==fingerprint(inp)
        nearest=read(folder/'near.json')
        assert set(nearest['rooms'])=={s['id'] for s in inp['spatial_topology']['instances']}
        g=union_all([Polygon(poly) for poly in nearest['rooms'].values()])
        best=min(t[-1] for t in read(folder/'trials.json'))
        assert 0<best==qs['outside_floor_m2'] and abs((g-shape(m['floor'])).area/1e6-best)<1e-6
        land=Polygon(inp['site']['buildable_areas'][0]['polygon']['exterior'])
        records.append(dict(key=key,n=n,min_span=caliper(shape(m['shell'])),
                            site_height=land.bounds[3]-land.bounds[1],**qs))
    assert len(records)==15 and all(r['trial_count']==(756 if r['n']==63 else 648) for r in records)
    save(root/'transfer.json',records)


def run(root):
    report={}
    for n in (17,23,63,154):
        with checked(SOURCES[n]) as (store,inp):
            assert read(root/f'inputs{n}.json')==inp
            folders=[BASE/'A',BASE/'C',*sorted(root.glob('H5-*'))] if n==17 else sorted(root.glob(f'H4-{n}-*'))
            for folder in folders:
                if (folder/'floor_layout.json').exists():
                    rec=review(root,folder,inp,store)
                    report[folder.name]=rec
                    print(folder.name,rec['passed'],rec['seats'],rec['additional'],rec['wait_block'],flush=True)
        save(root/'verification.json',report)
    transfer_checks(root)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1] if len(sys.argv)>1 else ROOT)
