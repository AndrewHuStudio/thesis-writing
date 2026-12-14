"""Recheck serialized plans and regenerate only their interfaces inside a file allowlist."""
from itertools import pairwise
from math import dist
import sys
from pathlib import Path

from shapely import LineString, Point, box, union_all
from shapely.geometry import shape

from experiments.layout02hf_run import lock
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_organize import Program
from experiments.layout02hf_portals import materialize, metres
from experiments.layout02hf_audit import read, save, ACCEPTANCE, fingerprint


def check(root):
    tags = [a+str(i) for a in 'BC' for i in range(1,7)]
    inputs = [root/'blind'/f'{k}.json' for k in FILES]
    targets = [root/tag/f'{file}.json' for tag in tags for file in
               ('generation','floor','started','routes','evaluation','usage')]
    lock(inputs+targets)
    data = {k:read(path) for k,path in zip(FILES,inputs)}
    p = Program(data)
    checks = {}
    for name in tags:
        folder = root/name
        assert read(folder/'started.json')['input_sha256']==validate(data)
        raw = read(folder/'generation.json')
        geo = {k:shape(v) for k,v in raw['geometry'].items()}
        computed = materialize(p,geo)
        saved = read(folder/'floor.json')
        assert fingerprint(computed)==fingerprint(saved)
        review = read(folder/'evaluation.json')
        assert fingerprint(saved['rooms_px'])==review['geometry_sha256']
        paths = read(folder/'routes.json')
        rooms = {k:metres(shape(v),p.mm/1000) for k,v in saved['rooms_px'].items()}
        seats = {k:union_all([box(*r) for r in t.get('accepted',[])]) for k,t in paths['waiting'].items()}
        for k,v in seats.items():
            assert rooms[k].buffer(1e-6).covers(v)
            assert abs(v.area-.72*len(paths['waiting'][k].get('accepted',[])))<1e-6
        legs = 0
        margins = []
        collisions = []
        for trip in paths['scenarios']:
            if not trip['verified']:
                assert trip['length_m'] is None
                continue
            total = 0
            for leg in trip['parts']:
                k = leg['space_id']
                line = LineString(leg['points_m'])
                safe = rooms[k]
                assert (line-safe).length<1e-6
                axis = LineString(leg['points_m'][1:-1])
                clear = safe.boundary.distance(axis)
                assert clear>=.60-1e-6
                margins.append(clear)
                if k in seats and not seats[k].is_empty and line.distance(seats[k])<.60-1e-6:
                    collisions.append((k,trip['goal']))
                total += line.length
                legs += 1
            assert abs(total-trip['length_m'])<1e-6
        if not review['hard']:
            assert not collisions and len(rooms)==len(p.area)
            assert review['tested']+len(review['unknown'])==len(rooms)
            assert all((rooms[k].boundary.buffer(1e-6).covers(LineString(o['segment_m'])))
                       for o in saved['doors'] for k in (o['from_id'],o['to_id']) if k)
            assert sum(t['pairs'] for t in paths['waiting'].values())==62
        checks[name] = dict(doors_reproduced=True,legs=legs,min_disc_radius_m=min(margins,default=None),
                            chair_conflicts=collisions,geometry=review['geometry_sha256'])
        print(name,legs,len(collisions),flush=True)
    save(root/'verification.json',checks)


if __name__=='__main__':
    check(ACCEPTANCE/sys.argv[1])
