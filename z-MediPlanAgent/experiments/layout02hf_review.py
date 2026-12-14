"""Independent readback for a mixed-resolution blind experiment, not a formal database publication."""
from collections import Counter
from itertools import combinations
from math import dist
import sys
from statistics import mean

import networkx as nx
from shapely import Polygon, LineString, Point, box, union_all, get_parts
from shapely.geometry import shape
from experiments.layout02hf_audit import table, read, save, fingerprint, upright, ACCEPTANCE
from experiments.layout02hf_inputs import FILES, validate
from experiments.layout02hf_organize import Program
from experiments.layout02hf_portals import original, materialize, metres, approach
from experiments.layout02hf_paths import evaluate_paths, entries
from experiments.layout02f_use import clinical, probe, PROBES
from experiments.layout02d_use import dual_room
from experiments.layout02e_use import station


def room_checks(p,rooms,plan,paths):
    result = {}
    for k,g in rooms.items():
        row = p.spaces[k]
        kind = row['type']
        raw = [o for o in plan['doors'] if k in [o['from_id'],o['to_id']]]
        supplied = [o for o in raw if entries(o,k)]
        rec = dict(trial=None,witness=None,passed=None,unverified=None)
        if k in paths['waiting']:
            t = paths['waiting'][k]
            if t['tested']:
                rec.update(trial='single_row',witness=t['accepted'],passed=bool(t['accepted']))
            else:
                rec['unverified'] = t['reason']
        elif row['level']!='room':
            rec['unverified'] = 'not an individual room'
        elif kind not in {'consultation','treatment',*PROBES} or '井' in row['name']:
            rec['unverified'] = 'no matching equipment test'
        elif not supplied or len(raw)!=len(supplied):
            rec['unverified'] = 'no complete set of testable door faces'
        elif not g.equals(g.envelope):
            rec['unverified'] = 'existing trial requires a rectangular room'
        elif ((kind=='consultation' and len(supplied) not in (1,2))
              or (kind=='treatment' and len(supplied)!=2)):
            rec['unverified'] = 'unsupported clinical door count'
        else:
            ds = [dict(id=o['id'],from_id=o['from_id'],to_id=o['to_id'],
                    segment=[[round(x,3),round(y,3)] for x,y in entries(o,k)]) for o in supplied]
            test = box(*(round(q,3) for q in g.bounds))
            if kind in PROBES:
                attempt = probe(test,ds,kind)
                method = 'equipment block'
            elif kind=='consultation' and len(ds)==2:
                attempt = station(dual_room(test,ds,rooms,k,False),test)
                method = 'dual access'
            else:
                attempt = clinical(test,ds,kind,False)
                method = 'joint'
            rec.update(trial=method,witness=attempt,passed=bool(attempt))
        result[k] = rec
    return result


def proportions(g):
    coords = list(g.minimum_rotated_rectangle.exterior.coords)
    w,h = dist(coords[0],coords[1]),dist(coords[1],coords[2])
    return max(w,h)/min(w,h)


def relation_review(p,plan,rooms,ref):
    unit = p.mm/1000
    shell = metres(p.shell,unit)
    graph = nx.Graph()
    graph.add_nodes_from(rooms)
    issues = []
    rows = []
    by_id = {e['relation']:e for e in plan['relations']}
    expected = {r['id'] for r in p.edges}
    if set(by_id)!=expected or len(by_id)!=len(plan['relations']):
        issues.append('relation inventory')
    for e in p.edges:
        r = by_id[e['id']]
        a,b,t = e['source'],e['target'],e['type']
        assert (a,b,t)==(r['source'],r['target'],r['kind'])
        missing = b not in rooms or a and a not in rooms
        ok = not missing
        amount = 0 if missing else (rooms[b].boundary & (rooms[a].boundary if a else shell.boundary)).length
        expected_ids = e.get('evidence',[]) if a else [e['id']]
        rec = dict(id=e['id'],source=a,target=b,kind=t,shared_m=amount,expected_ids=expected_ids)
        found = [w['id'] for w in r['witnesses'] if w['id']]
        ok &= found==expected_ids
        if not ref:
            ok &= len(r['witnesses'])==max(1,len(expected_ids))
            for w in r['witnesses']:
                assert w['relation']==r['relation']
                line = LineString(w['segment_m'])
                ok &= not missing and all(rooms[k].boundary.buffer(1e-6).covers(line) for k in (a,b) if k)
                if t=='entrance':
                    ok &= shell.boundary.buffer(1e-6).covers(line)
                    ok &= line.centroid.distance(Point([q*unit for q in p.anchors[b]]))<1e-6
                if t not in ('service','shared_wall'):
                    ok &= abs(line.length-1.2)<1e-6
                    ok &= not missing and all(approach(rooms[k],w['segment_m']) is not None for k in (a,b) if k)
                else:
                    ok &= not w['id'] and w['purpose']==t
            if t=='access' and ok:
                graph.add_edge(a,b)
            if not ok:
                issues.append(e['id'])
        rec.update(found=found,verified=bool(ok) if not ref else None)
        rows.append(rec)
    if not ref:
        actual = [w for r in plan['relations'] for w in r['witnesses'] if w['id']]
        if actual!=plan['doors'] or len({d['id'] for d in actual})!=len(actual):
            issues.append('door inventory')
        for a,b in combinations(plan['doors'],2):
            if LineString(a['segment_m']).distance(LineString(b['segment_m']))<.04999:
                issues.append('door clash '+a['id']+' '+b['id'])
    return rows,issues,sorted(map(len,nx.connected_components(p.graph if ref else graph)),reverse=True)


def inspect(p,folder,ref=False):
    plan = read(folder/'floor.json')
    unit = p.mm/1000
    rooms = {k:metres(shape(g),unit) for k,g in plan['rooms_px'].items()}
    geo = union_all(list(rooms.values()))
    keep = metres(union_all(p.fixed),unit)
    shell = metres(p.shell,unit)
    reserve = metres(union_all(list(p.cores.values())),unit)
    unplaced = sorted(set(p.area)-set(rooms))
    occupied = union_all([g for k,g in rooms.items() if k not in p.cores])
    errors = {}
    details = []
    for k,g in rooms.items():
        s = p.spaces[k]
        delta = g.area/s['area_m2']-1
        drift = (g^metres(p.cores[k],unit)).area if k in p.cores else 0.
        rec = dict(id=k,name=s['name'],type=s['type'],scope=s['scope'],level=s['level'],
                   target_m2=s['area_m2'],area_m2=g.area,error_pct=100*delta,aspect=proportions(g),
                   outside_m2=(g-shell).area,fixed_m2=(g&keep).area,core_delta_m2=drift,
                   core_intrusion_m2=0 if k in p.cores else (g&reserve).area)
        if abs(delta)>.01 or not g.is_valid or g.geom_type!='Polygon':
            errors[k] = 'area or geometry'
        if k in p.cores and g.hausdorff_distance(metres(p.cores[k],unit))>.000001:
            errors[k] = 'core moved'
        details.append(rec)
    overlap = sum(g.area for g in rooms.values())-geo.area
    outside,conflict,in_core = (geo-shell).area,(geo&keep).area,(occupied&reserve).area
    relations,invalid,components = relation_review(p,plan,rooms,ref)
    paths = evaluate_paths(p,rooms,plan,ref)
    uses = room_checks(p,rooms,plan,paths)
    for row in details:
        row.update(uses[row['id']])
    hard = []
    if not ref:
        hard.extend(invalid)
        if unplaced or set(p.area)!=set(rooms):
            hard.append('instances')
        if errors:
            hard.append('room or core geometry')
        if max(outside,overlap,conflict)>1e-6 or in_core>.00002:
            hard.append('shell, structure or overlap')
        if sorted(map(len,nx.connected_components(p.graph)),reverse=True)!=components:
            hard.append('disconnected')
        if any(not v['continuous'] for v in paths['backbone'].values()):
            hard.append('portal component')
        if any(v['route'] and not v['verified'] for v in paths['scenarios']):
            hard.append('derived path blocked')
        if any(v.get('blocked') for v in paths['waiting'].values()):
            hard.append('post-seat obstruction')
    table(folder/'rooms.csv',details)
    table(folder/'relations.csv',relations)
    table(folder/'openings.csv',plan['doors'])
    table(folder/'routes.csv',[{k:v for k,v in r.items() if k!='parts'} for r in paths['scenarios']])
    save(folder/'routes.json',paths)
    save(folder/'usage.json',uses)
    groups = {}
    for hub in p.hubs:
        members = set([hub]+[k for group in p.local(hub) for k in group])
        union = union_all([rooms[k] for k in members if k in rooms])
        groups[hub] = dict(members=sorted(members),connected=members<=set(rooms) and union.geom_type=='Polygon')
    save(folder/'groups.json',groups)
    result = dict(name=folder.name,input_sha256=validate(p.data),geometry_sha256=fingerprint(plan['rooms_px']),
                  n=len(rooms),reference=ref,missing=unplaced,hard=None if ref else sorted(set(hard)),
                  errors=errors,max_error_pct=max(abs(r['error_pct']) for r in details),
                  outer_m2=outside,overlap_m2=max(0,overlap),structure_m2=conflict,core_m2=in_core,
                  doors=sum(d['to_id'] is not None for d in plan['doors']),
                  entries=sum(d['to_id'] is None for d in plan['doors']),
                  access=sum(t['kind']=='access' and t['verified']==True for t in relations) if not ref else None,
                  service=sum(t['kind']=='service' and t['verified']==True for t in relations) if not ref else None,
                  components=components,groups=sum(t['connected'] for t in groups.values()),
                  tested=sum(v['passed'] is not None for v in uses.values()),
                  passed=sum(v['passed'] is True for v in uses.values()),
                  unknown=[k for k,v in uses.items() if v['passed'] is None],
                  failed=[k for k,v in uses.items() if v['passed'] is False],
                  seats=None if ref else sum(len(v.get('accepted',[])) for v in paths['waiting'].values()),
                  corridor_m2=sum(g.area for k,g in rooms.items() if p.spaces[k]['type']=='corridor'),
                  hall_m2=sum(g.area for k,g in rooms.items() if p.spaces[k]['type']=='hall'),
                  hub_m2=rooms[p.roles['centre']].area if p.roles['centre'] in rooms else None,
                  backbone=None if ref else sum(t['continuous'] for t in paths['backbone'].values()))
    residual = (shell-keep)-geo
    aspects = [r['aspect'] for r in details if r['level']=='room']
    result.update(ratio=mean(aspects),over3=sum(v>3 for v in aspects),
                  residual_m2=residual.area,largest_free=max(g.area for g in get_parts(residual)))
    for category in ('patient','public_service'):
        lengths = [q['length_m'] for q in paths['scenarios'] if q['kind']==category and q['verified']]
        result[category+'_n'] = len(lengths) if not ref else None
        result[category+'_m'] = mean(lengths) if lengths else None
    save(folder/'evaluation.json',result)
    return result


def review(root,names):
    data = {name:read(root/'blind'/f'{name}.json') for name in FILES}
    assert validate(data)==read(root/'organization.json')['input_sha256']
    p = Program(data)
    p.classify()
    for name in names:
        folder = root/name
        if name=='A':
            folder.mkdir(exist_ok=True)
            source = read(root/'audit/reference.json')
            rooms = {s['id']:Polygon([upright(a) for a in s['polygon_px']]) for s in source['spaces']}
            plan = original(p,source,rooms)
        else:
            record = read(folder/'started.json')
            assert record['input_sha256']==validate(data)
            assert record['policy_sha256']==read(root/'organization.json')['policy_sha256']
            result = read(folder/'generation.json')
            raw = {k:shape(g) for k,g in result['geometry'].items()}
            plan = materialize(p,raw)
        save(folder/'floor.json',plan)
        r = inspect(p,folder,name=='A')
        print(name,r['n'],r['hard'],r['tested'],r['passed'],r['seats'],r['patient_n'],r['public_service_n'],
              round(r['ratio'],2),r['over3'],flush=True)


if __name__=='__main__':
    review(ACCEPTANCE/sys.argv[1],sys.argv[2:] or ['A',*[a+str(i) for a in 'BC' for i in range(1,7)]])
