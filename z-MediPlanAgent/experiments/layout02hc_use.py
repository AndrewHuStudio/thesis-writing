"""Supplementary witnesses only. The 02F and 02H-B scores are immutable."""
from copy import deepcopy
from itertools import combinations, product
from math import dist

from ortools.sat.python import cp_model
from shapely import LineString, Point, Polygon, box, get_parts, union_all
from experiments.layout02h_review import local
from experiments.layout02hb_check import seat_pass
from tools.layout_geometry.routes import inner_portal, clear_path


def wall_rows(poly, doors, audit, key):
    """Start at each actual return, not only the envelope. Verify seat-front centres."""
    paths = [LineString(part['points_m']) for route in audit['circulation'] if route['kind']=='patient'
             for part in route['parts'] if part['space_id']==key and len(part['points_m'])>1]
    reserve = union_all([union_all(paths).buffer(.6),
                         *[LineString(d['segment_m']).buffer(.9) for d in doors]])
    best = dict(seats=[], stands=[])
    outer = poly.buffer(1e-7)
    x,y,u,v = poly.bounds
    for (i,j), axis, side, along in product(list(poly.exterior.coords)[:-1], (0,1), (-1,1), (-1,1)):
        def xy(t,z):
            return (i+along*t,j+side*z) if not axis else (i+side*z,j+along*t)
        row = []
        for a in range(int(max(u-x,v-y)/.6)+1):
            t = a*.6
            seat = box(*xy(t,0),*xy(t+.6,1.2))
            stand = Point(xy(t+.3,1.84))
            if not outer.covers(seat) or (seat & reserve).area>1e-8:
                continue
            if poly.contains(stand) and poly.boundary.distance(stand)>=.602:
                row.append((seat,stand))
        if len(row)<=len(best['seats']):
            continue
        free = poly-union_all([g for g,_ in row])
        starts = [inner_portal(free,d['segment_m'],.603) for d in doors]
        if not all(starts):
            continue
        for component in get_parts(free.buffer(-.602)):
            if not all(component.covers(Point(q)) for q in starts):
                continue
            kept = [(g.bounds,list(a.coords[0])) for g,a in row if component.covers(a)]
            seats = [g for g,_ in kept]
            if len(seats)>len(best['seats']) and not seat_pass(poly,doors,seats):
                best = dict(seats=seats, stands=[a for _,a in kept])
    return best


def project(layout, m, station=False):
    """Align opposing treatment doors on common available faces. Retain every formal pair."""
    out = deepcopy(layout)
    flat = local(out,m)
    rooms = {r['id']:Polygon(r['polygon']['exterior']) for r in flat['spaces']}
    shifted = {}
    for k, poly in rooms.items():
        doors = [d for d in flat['openings'] if k in (d['from_id'],d['to_id'])]
        if k.startswith('brief:treatment:'):
            walls = [(poly.boundary & rooms[d['to_id']].boundary).bounds for d in doors]
            lo = max(z[1] for z in walls)+.05
            hi = min(z[3] for z in walls)-.05
            if hi-lo < 1.2:
                continue
            start = lo if lo-poly.bounds[1] < poly.bounds[3]-hi else hi-1.2
            for d, wall in zip(doors, walls):
                shifted[d['id']] = [[wall[0],start],[wall[0], start+1.2]]
        if station and k.startswith('brief:nurse:'):
            d, = doors
            _,_,u,v = poly.bounds
            shifted[d['id']] = [[u,v-1.23],[u,v-.03]]
    a,b = m['to_site_mm'][4:]
    for d in out['openings']:
        if d['id'] in shifted:
            d['segment'] = [[(a-round(y*1000))/1000,(b+round(x*1000))/1000]
                            for x,y in shifted[d['id']]]
    return out


def packing(w, h, lane_y, side):
    """Reserve a bed with bilateral workspaces and one counter with a washbasin and trolley.
    Bed foot clearance may share the cross aisle sequentially. All solid blocks are disjoint.
    """
    model = cp_model.CpModel()
    def rect(a,b,name):
        x = model.new_int_var(0, w-a, name+'_x')
        y = model.new_int_var(0, h-b, name+'_y')
        return x,y,x+a,y+b
    bed = rect(3302,2108,'treatment')
    service = rect(*((1450,2450) if side else (2450,1450)), 'service')
    model.add((service[0] if side else service[1])==0)
    def disjoint(a,b):
        choices = [model.new_bool_var('separate') for _ in range(4)]
        for c,(j,k) in zip(choices,[(a[2],b[0]),(a[3],b[1]),(b[2],a[0]),(b[3],a[1])]):
            model.add(j<=k).only_enforce_if(c)
        model.add_bool_or(choices)
    lane = (0,lane_y,w,lane_y+1200)
    model.add(bed[3]+100<=lane_y)
    disjoint(bed,service)
    disjoint(lane,service)
    model.maximize(bed[1]-bed[0])
    s = cp_model.CpSolver()
    s.parameters.num_workers = 1
    s.parameters.random_seed = 2029
    status = s.solve(model)
    if status != cp_model.OPTIMAL:
        return None
    i,j = map(s.value,bed[:2])
    x,y = map(s.value,service[:2])
    def slab(a,b,c,d):
        return (x+b,y+a,x+d,y+c) if side else (x+a,y+b,x+c,y+d)
    items = dict(bed=(i+1200,j,i+2102,j+2108), worktop=slab(0,0,1150,600),
                 basin=slab(1150,0,1800,600), trolley=slab(1800,0,2450,600))
    zones = dict(left=(i,j,i+1200,j+2108), right=(i+2102,j,i+3302,j+2108),
                 operator=slab(0,600,2450,1450), lane=lane)
    return items,zones


def treatments(layout,m):
    flat = local(layout,m)
    records = {}
    for r in flat['spaces']:
        k = r['id']
        if not k.startswith('brief:treatment:'):
            continue
        g = Polygon(r['polygon']['exterior'])
        doors = [d['segment'] for d in flat['openings'] if k in (d['from_id'],d['to_id'])]
        bounds = [LineString(seg).bounds for seg in doors]
        rec = dict(doors=doors, measured_widths=[dist(*s) for s in doors], passed=False)
        records[k] = rec
        if len(bounds)!=2 or not g.equals(g.envelope) or bounds[0][1]!=bounds[1][1]:
            rec['reason']='not rectangular or doors staggered'
            continue
        x,y,u,v = g.bounds
        if sorted(q[0] for q in bounds)!=[x,u] or any(q[0]!=q[2] for q in bounds):
            rec['reason']='not opposing'
            continue
        start = bounds[0][1]
        flip = start-y < v-bounds[0][3]
        lane_y = round(1000*((v-bounds[0][3]) if flip else (start-y)))
        w,h = round((u-x)*1000),round((v-y)*1000)
        if min(w,h)<3302 or min(rec['measured_widths'])<1.2-1e-7:
            rec['reason']='span'
            continue
        for side in [False,True]:
            fit = packing(w,h,lane_y,side)
            if not fit:
                continue
            def xy(a,b):
                return round(x+a/1000,3),round(v-b/1000 if flip else y+b/1000,3)
            def transform(data):
                return {k:box(*xy(i,j),*xy(a,b)).bounds for k,(i,j,a,b) in data.items()}
            items,zones = map(transform,fit)
            pieces = [box(*q) for q in [*items.values(),*zones.values()]]
            assert all(g.buffer(1e-7).covers(p) for p in pieces)
            assert not any((a&b).area>1e-8 for a,b in combinations(pieces,2))
            free = g-union_all([box(*q) for q in items.values()])
            path = clear_path(free,*doors,1.2)
            if path:
                rec.update(passed=True, items=items, zones=zones, path=path)
                break
        if not rec['passed']:
            rec['reason']='no verified packing'
    return records
