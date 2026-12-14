"""Endpoint and exterior sensitivity. Keep previous lengths and the frozen polygons."""
from copy import deepcopy
from itertools import pairwise
from math import dist
from statistics import mean
import sys

from shapely import LineString, Polygon, box, union_all

from experiments.layout02hb_check import inner_portal, visible_path
from experiments.layout02hd_verify import seat_sensitivity
from experiments.layout02he_run import ACCEPTANCE, PREVIOUS, H4, read, save, choose, export, fingerprint


def stand_path(free,clear,stand,segment):
    """Actual centreline from a seat-front point through a chair-free floor to a door."""
    door = LineString(segment).centroid.coords[0]
    inside = inner_portal(free,segment,.603)
    if inside is None:
        return None
    path = visible_path(clear,tuple(stand),inside)
    if not path:
        return None
    if len(path)>1:
        line = LineString(path)
        if not free.covers(line) or free.boundary.distance(line)<.60-1e-7:
            return None
    assert free.covers(LineString([inside,door]))
    return [*path,door]


def seat_paths(folder):
    layout = read(folder/'floor_layout.json')
    audit = read(folder/'audit.json')
    rooms = {s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
    checks = {}
    records = []
    for k,v in read(folder/'supplement.json')['rows'].items():
        data = v['selected']
        free = rooms[k]-union_all([box(*r) for r in data['seats']])
        clear = free.buffer(-.602,quad_segs=16)
        checks[k] = {}
        for door in audit['openings']:
            if k not in (door['from_id'],door['to_id']):
                continue
            lengths = []
            for i,(seat,q) in enumerate(zip(data['seats'],data['stands'],strict=True)):
                pts = stand_path(free,clear,q,door['segment_m'])
                length = sum(dist(a,b) for a,b in pairwise(pts)) if pts else None
                records.append(dict(hall=k,seat_index=i+1,bounds=seat,stand=q,door=door['id'],
                                    path=pts,metres=length))
                if pts:
                    lengths.append(length)
            checks[k][door['id']] = dict(tested=len(data['seats']),valid=len(lengths),
                mean=mean(lengths) if len(lengths)==len(data['seats']) else None)
    return records,checks


def h5(root):
    out = root/'H5'
    out.mkdir(exist_ok=True)
    totals = {}
    legs_out = []
    for name in ('H5-A1','H5-C4'):
        f = PREVIOUS/'final'/name
        old = read(f/'evaluation.json')
        assert old['hash']==fingerprint(read(f/'floor_layout.json'))
        audit = read(f/'audit.json')
        legs = read(f/'organisation.json')['legs']
        flows = audit['circulation']
        paths,checks = seat_paths(f)
        save(out/f'{name}-seats.json',paths)
        empty = seat_sensitivity(legs,flows,old['halls'])
        # Same endpoint substitution as 02H-D, now using chair-aware distances.
        alt = {k:dict(empty_hall_from_stands={j:t['mean'] for j,t in items.items()})
               for k,items in checks.items()}
        occupied = seat_sensitivity(legs,flows,alt)
        summary = {}
        for kind in sorted(old['length']):
            data = [v for v in legs if v['kind']==kind]
            summary[kind] = {k:mean(v[k] for v in data) for k in ['length','outdoor','caps','through']}
        for v in legs:
            assert abs(v['length']-v['outdoor']-v['through']-v['caps'])<1e-7
            legs_out.append(dict(name=f"{name}-{len(legs_out)+1:02}",case=name,flow=v['flow'],
                                 kind=v['kind'],route=v['route'],full_m=v['length'],outdoor_m=v['outdoor'],
                                 endpoint_m=v['caps'],door_to_door_m=v['through']))
        totals[name] = dict(layout=old['hash'],means=summary,empty=empty,chair_aware=occupied,doors=checks)
    save(out/'summary.json',totals)
    export(out,legs_out)


def shell_rows(root,rows):
    table = deepcopy(rows)
    for name,r in table.items():
        if r['hard']:
            continue
        f = root/'regression'/H4[63] if name=='A1' else root/'aligned'/name
        rev = read(f/'review.json')
        access = rev['shell_approaches']
        trips = []
        for leg in read(f/'organisation.json')['legs']:
            end = next(k for k in leg['route'] if k in access)
            inside = leg['length']-leg['outdoor']
            trips.append(dict(**leg,shell_outdoor=access[end]['length'],indoor=inside,
                              shell_length=inside+access[end]['length']))
        corrected = {k:mean(v['shell_length'] for v in trips if v['kind']==k) for k in r['length']}
        r['original_length'] = r['length']
        r['length'] = corrected
        r['longest_patient'] = max(v['shell_length'] for v in trips if v['kind']=='patient')
        save(root/'shell'/f'{name}.json',trips)
    return table


def exterior(root):
    out = root/'shell'
    out.mkdir()
    table = shell_rows(root,read(root/'aligned/evaluation.json'))
    selection = {k:choose([v for n,v in table.items() if n.startswith(k)],table['A1']) for k in 'ABC'}
    save(out/'selection.json',selection)
    export(out,list(table.values()))


if __name__=='__main__':
    root = ACCEPTANCE/sys.argv[1]
    exterior(root)
    h5(root)
