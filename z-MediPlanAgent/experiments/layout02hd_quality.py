"""Measurements common to all arms. Keep route endpoints and comparison geometry explicit."""
from itertools import combinations
from statistics import mean

from shapely import LineString, Point, Polygon, get_parts, union_all
from tools.layout_geometry.routes import inner_portal, visible_path
from experiments.layout02hb_run import read, save, fingerprint
from experiments.layout02hc_stability import passage


def skeleton(audit,rooms):
    result = {}
    for v in audit['spaces']:
        if v['type']!='corridor':
            continue
        k = v['id']
        poly = rooms[k]
        portals = [inner_portal(poly,d['segment_m'],.603) for d in audit['openings']
                   if k in (d['from_id'],d['to_id'])]
        result[k] = bool(portals and all(portals) and any(
            all(piece.covers(Point(z)) for z in portals) for piece in get_parts(poly.buffer(-.602))))
    return result


def movement(audit,network):
    # Subtract room representative-point legs. Exterior entrance legs were replaced by 02E.
    exterior = {o['from_id'] for o in audit['openings'] if not o['to_id']}
    legs = []
    for r,v in zip(audit['circulation'],network['routes'],strict=True):
        assert r['route']==v['route'] and r['kind']==v['kind'] and r['flow_id']==v['flow']
        caps = sum(s['length_m'] for s in r['parts'] if s['space_id'] not in exterior and
                   (not s['from_opening_id'] or not s['to_opening_id']))
        legs.append(dict(**v,caps=caps,through=v['length']-v['outdoor']-caps))
    kinds = sorted({r['kind'] for r in legs})
    means = {k:mean(r['through'] for r in legs if r['kind']==k) for k in kinds}
    # Unique intersections/overlaps of verified corridor centrelines, not traffic counts.
    lines = {k:union_all([LineString(x['points']) for x in network['segments'] if x['kind']==k])
             for k in kinds}
    touches = {}
    for a,b in combinations(kinds,2):
        common = lines[a] & lines[b]
        touches[a+'+'+b] = dict(shared_m=common.length,
            point_contacts=sum(s.geom_type=='Point' for s in get_parts(common)),contact=not common.is_empty)
    return legs,means,touches


def seating(folder,rooms,audit,rev,plus,pressure):
    results,detail = {},{}
    for k,v in rev['waiting'].items():
        chosen = plus['rows'].get(k,{}).get('selected',{})
        results[k] = dict(seats=v['legacy'],extra=len((v['extra'] or {}).get('seats',[])),
                          combined=len(chosen.get('seats',[])),blocked=v['blocked'])
        if pressure and v['legacy']:
            curves = passage(folder,k)
            detail[k] = curves
            # Discrete lower bound over all door pairs and all recorded modes.
            results[k]['clear'] = min((max(z['verified_discs'] or [0])
                                      for mode in curves.values() for z in mode),default=None)
        if not chosen.get('stands'):
            continue
        means = {}
        for d in audit['openings']:
            if k not in (d['from_id'],d['to_id']):
                continue
            lengths = []
            for pt in chosen['stands']:
                path = visible_path(rooms[k],tuple(pt),tuple(d['midpoint_m']))
                if path:
                    lengths.append(LineString(path).length)
            means[d['id']] = mean(lengths) if len(lengths)==len(chosen['stands']) else None
        results[k]['empty_hall_from_stands'] = means
    return results,detail


def measure(folder,row,pressure=True):
    audit = read(folder/'audit.json')
    layout = read(folder/'floor_layout.json')
    rev = read(folder/'review.json')
    plus = read(folder/'supplement.json')
    metrics = read(folder/'result.json')['metrics']
    network = read(folder/'routes.json')
    rooms = {r['id']:Polygon(r['polygon']['exterior']) for r in layout['spaces']}
    ratios = {v['id']:v['enclosing_long_m']/v['enclosing_short_m'] for v in audit['spaces']
              if v['brief_area_target']}
    passages = skeleton(audit,rooms)
    legs,through,cross = movement(audit,network) if not network['blocked'] else ([],{}, {})
    halls,clearance = seating(folder,rooms,audit,rev,plus,pressure)
    signatures = sorted((v['type'],[round(n*10) for n in rooms[v['id']].bounds],
                         round(rooms[v['id']].area*10)) for v in audit['spaces']
                        if v['type'] in ('corridor','hall','examination','toilet'))
    hard = []
    if row['blocks']:
        hard.append('blocked route')
    if rev['portal_failures'] or not all(x['path'] for x in rev['shell_approaches'].values()):
        hard.append('portal')
    row.update(hard=hard,through=through,max_ratio=max(ratios.values()),mean_ratio=mean(ratios.values()),
               backbone=sum(passages.values()),corridors=len(passages),halls=halls,contacts=cross,
               longest_patient=max((r['length'] for r in legs if r['kind']=='patient'),default=None),
               largest_free=max(rev['pieces'],default=0),pieces=len(rev['pieces']),
               share=metrics['corridor_share'],shape_key=fingerprint(signatures),
               area_error_m2=metrics['max_absolute_area_deviation_m2'],
               crossings=metrics['flow_contacts'],target_pairs=metrics['assigned_target_pairs_reached'])
    save(folder/'organisation.json',dict(ratios=ratios,backbone=passages,legs=legs,
                                       contacts=cross,passage=clearance,metrics=row))
    return row


def loss(row,ref):
    if row['hard']:
        return row['hard']
    reasons = []
    if set(row['failed'])-set(ref['failed']) or row['tested']!=ref['tested'] or row['paired']<ref['paired']:
        reasons.append('room use')
    if row['wait_block']:
        reasons.append('blocked after seating')
    if row['groups']<ref['groups'] or row['backbone']<ref['backbone']:
        reasons.append('continuity')
    for k,base in ref['halls'].items():
        now = row['halls'].get(k,{})
        for key in ('seats','extra','combined','clear'):
            if base.get(key) and (now.get(key) or 0)<base[key]:
                reasons.append(key+' '+k)
    return reasons


def objectives(row):
    v = dict(traffic=row['traffic'],narrow=row['narrow'],aspect=row['mean_ratio'],
             seats=-row['seats'],multi=-row['combined'],continuous=-row['groups'],
             reach=row['longest_patient'])
    for name in ('length','indoor','through'):
        v.update({name+'/'+k:d for k,d in row[name].items()})
    for k,z in row['contacts'].items():
        v['shared/'+k] = z['shared_m']
        v['contact/'+k] = z['point_contacts']
    return {k:round(x,6) for k,x in v.items()}


def dominates(left,right):
    if left.keys()!=right.keys():
        raise ValueError('incomparable flow sets')
    return all(left[k]<=right[k] for k in left) and any(left[k]<right[k] for k in left)


def compromise(v,ref):
    # A candidate without a regression in any mean flow gets priority on the Pareto front.
    worse = any(v[key][k]>ref[key][k]+1e-6 for key in ('length','indoor') for k in ref[key])
    return (worse,v['length']['patient'],v['length']['staff'],v['traffic'],-v['seats'],v['name'])


def choose(rows,ref):
    eligible = []
    for r in rows:
        r['excluded'] = loss(r,ref)
        if not r['excluded']:
            r['objectives'] = objectives(r)
            eligible.append(r)
    front = []
    for r in eligible:
        r['dominated_by'] = [x['name'] for x in eligible if dominates(x['objectives'],r['objectives'])]
        if not r['dominated_by']:
            front.append(r)
    best = min(front,key=lambda r:compromise(r,ref)) if front else None
    return dict(attempts=len(rows),hard=sum(not r['hard'] for r in rows),eligible=len(eligible),
                distinct=len({r['shape_key'] for r in eligible}),front=[r['name'] for r in front],
                selected=best['name'] if best else None)
