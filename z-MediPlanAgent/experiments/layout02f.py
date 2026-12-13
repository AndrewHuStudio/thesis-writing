"""Offline paired-interface decomposition. All construction coordinates are integer mm."""
from functools import lru_cache
from itertools import combinations
from math import dist, sqrt
from random import Random

from shapely import Polygon, box, union_all
from shapely.affinity import affine_transform, translate

from tools.layout_embedding import assemble_layout, formal_graph
from tools.layout_generation import classify, mm_polygon

NAMES = {"street": "单侧医院街", "lobby": "中段分流厅", "court": "分院采光庭", "cross": "横厅分诊",
         "axis": "双侧内街", "staff": "内勤外诊", "nodes": "错列多厅", "wings": "偏置分翼"}


def options(n):
    if n == 2:
        return ["street", "lobby", "court", "axis", "staff", "cross"]
    if n < 8:
        return ["street", "lobby", "court", "axis", "staff", "nodes", "cross"]
    return ["axis", "staff", "court", "nodes", "wings", "cross"]


def split(items, weights, ratio=.5):
    """Balance two sets of frontages while retaining whole rooms/groups."""
    total = sum(weights)
    subsets = (idx for n in range(1, len(items)) for idx in combinations(range(len(items)), n))
    ids = min(subsets, key=lambda idx: (abs(sum(weights[i] for i in idx)-ratio*total), idx))
    return [[x for i, x in enumerate(items) if (i in ids) == side] for side in (True, False)]


def mismatch(kind, a, b):
    small, large = sorted([a, b])
    test = {"consultation": (3350, 4200), "nurse_station": (3000, 3500),
            "treatment": (3500, 4200), "examination": (2800, 3300),
            "imaging": (3500, 5050)}.get(kind, (2200, 2600))
    joint = {"treatment": (3500,6150), "consultation": (4200,3350)}.get(kind, (0,0))
    return max(0, test[0]-small, test[1]-large, joint[0]-a, joint[1]-b), max(0, large/small-1.6)


@lru_cache(maxsize=512)
def divide(profile, wait, depth):
    """Solve L + A_wait/(A_leaf/L + b) = depth then balance two banks."""
    total = sum(a for group in profile for _, a in group)
    aisle = 2400
    coeff = total+wait-aisle*depth
    run = round(2*depth*total/(sqrt(coeff**2+4*aisle*depth*total)+coeff))
    areas = [sum(a for _, a in group) for group in profile]
    # Equal-area and equal-type bundles are interchangeable in this numerical subproblem.
    def trials():
        seen = set()
        for mask in range(1, 1 << (len(profile)-1)):
            idx = tuple(i for i in range(len(profile)) if mask >> i & 1)
            key = tuple(sorted(profile[i] for i in idx))
            if key in seen:
                continue
            seen.add(key)
            left = sum(areas[i] for i in idx)
            sides = (round(left/run), round((total-left)/run))
            tests = [mismatch(kind, sides[int(i not in idx)], a/sides[int(i not in idx)])
                     for i, bundle in enumerate(profile) for kind, a in bundle]
            err = sum(t[0] for t in tests)
            shape = sum(t[1] for t in tests)+abs(sides[0]-sides[1])/2500
            yield (err, shape), idx, sides
    penalty, indices, widths = min(trials())
    return penalty, indices, widths, run, sum(widths)+aisle


class Program:
    def __init__(self, inp):
        self.inp = inp
        self.graph = formal_graph(inp["spatial_topology"])
        self.info = {v["id"]: v for v in inp["spatial_topology"]["instances"]}
        self.kind = {i: v["semantics"]["type"] for i, v in self.info.items()}
        area = {r["id"]: round(1e6*r["unit_net_m2"]["value"]) for r in inp["design_brief"]["rooms"]
                if r["unit_net_m2"]["value"] is not None}
        self.a = {k: area[v["room_id"]] for k, v in self.info.items() if v["room_id"] in area}
        site = inp["site"]
        self.anchors = {v["id"]: tuple(round(t*1000) for t in v["point"]) for v in site["entrance_anchors"]}
        self.land = union_all([mm_polygon(v["polygon"]) for v in site["buildable_areas"]])
        hops = {i: set(self.graph[i]) for i in self.info}
        hubs = set.union(*(hops[x] for x in self.anchors))
        if len(hubs) != 2 or any(self.kind[x] != "corridor" for x in hubs):
            raise ValueError("requires two distinct entrance corridors")
        self.main, self.work = sorted(hubs, key=lambda i: (-sum(self.kind[j]=="hall" for j in hops[i]), i))
        self.entries = {}
        for hub in (self.main, self.work):
            self.entries[hub] = sorted(hops[hub] & self.anchors.keys(), key=lambda k: self.anchors[k])
        if len(self.entries[self.main]) != 1 or len(self.entries[self.work]) not in (1, 2):
            raise ValueError("unhandled entry fanout")
        cs = classify(hops, self.info, [self.main, self.work], set(self.anchors))
        self.groups = [g for g in cs if g.zone=="through"]
        if any(not g.gate for g in self.groups) or any(g.branch and g.zone!="through" for g in cs):
            raise ValueError("requires gated through groups and singleton perimeter services")
        self.front, self.rear = [[g.bundles[0][0] for g in cs if g.zone==z] for z in ("front", "back")]
        self.n = len(self.groups)
        self.profiles = {g.branch: tuple(tuple((self.kind[i], self.a[i]) for i in bundle)
                                        for bundle in g.bundles) for g in self.groups}

    def section(self, group, depth):
        return divide(self.profiles[group.branch], self.a[group.gate], depth)

    def banks(self, mode):
        if mode in ("street", "lobby") or mode=="court" and self.n<8:
            return [self.groups]
        weights = [sum(a for bun in self.profiles[g.branch] for _, a in bun) for g in self.groups]
        if mode=="wings":
            # Separate technical investigations from the clinical wings.
            groups = [[g for g in self.groups if any(self.kind[k]=="consultation"
                       for bundle in g.bundles for k in bundle)==is_clinic] for is_clinic in (True, False)]
            if all(groups):
                return groups
        return split(self.groups, weights, .5)

    def unit(self, g, depth, rng):
        penalty, idx, (w1, w2), run, width = self.section(g, depth)
        apron = depth-run
        data = {g.gate: (0, 0, width, apron), g.branch: (w1, apron, width-w2, depth)}
        priority = {"nurse_station": -2, "consultation": -1, "sterile_supply": 1, "waste_handling": 2}
        for left, x1, x2 in ((True, 0, w1), (False, width-w2, width)):
            bundles = [b for i, b in enumerate(g.bundles) if (i in idx)==left]
            bundles.sort(key=lambda b: (min(priority.get(self.kind[k], 0) for k in b), rng.random()))
            keys = [k for b in bundles for k in b]
            total, acc, y = sum(self.a[k] for k in keys), 0, apron
            for k in keys:
                acc += self.a[k]
                next_y = apron+round(acc*run/total)
                data[k] = (x1, y, x2, next_y)
                y = next_y
        if rng.random()<.5:
            data = {k:(width-s,v,width-u,t) for k,(u,v,s,t) in data.items()}
        return data, width, penalty


def strip(rooms, area, depth):
    return [(k, round(area[k]/depth)) for k in rooms]


def span(items):
    return sum(w for _, w in items)


def pack_strip(result, items, x, y, depth, vertical=False):
    for i, w in items:
        if vertical:
            result[i] = box(x, y, x+depth, y+w)
            y += w
        else:
            result[i] = box(x, y, x+w, y+depth)
            x += w


def compose(p, mode, depth, rng):
    banks = p.banks(mode)
    rev, double = mode=="staff", len(banks)==2
    inner, outer = (p.work, p.main) if rev else (p.main, p.work)
    main, work = (3600 if p.n<8 else 4400), 2400
    spine, cap = (work, main) if rev else (main, work)
    plan, doors, courts = {}, {}, []
    trace, costs, halls = [], [], []
    rails, ends = [], []
    for row, bank in enumerate(banks):
        sign = -1 if row else 1
        base = -spine if row else 0
        x = 0
        for pos, g in enumerate(bank):
            gap = mode=="court" and pos>0 and (p.n==2 or pos%2==1)
            if gap:
                clear = max(6000, round(depth*.3))
                courts.append(box(x-clear, base, x, base+sign*depth))
                x -= clear
            extra = 0
            if mode=="lobby" and pos==len(bank)//2:
                extra = 2600
            if mode=="nodes" and pos%2==row:
                extra = 2300
            data, width, cost = p.unit(g, depth-extra, rng)
            costs.append(cost)
            if extra:
                halls.append(box(x-width, base, x, base+sign*extra))
            def offset(y):
                return base+sign*(depth-y if rev else extra+y)
            for k, (u,v,s,t) in data.items():
                plan[k] = box(x-width+u, offset(v), x-width+s, offset(t))
            x -= width
            trace.append(dict(branch=g.branch, side=row, depth=depth-extra, width=width, node=extra))
        ends.append(x)
        y = base+sign*depth
        rails.append(box(x, y, 0, y+sign*cap))
    # Service faces feed back into rail length and entrance orientation.
    in_rooms, out_rooms = (p.rear, p.front) if rev else (p.front, p.rear)
    in_entry, *other = p.entries[inner][::-1]
    out_entry, *side = p.entries[outer][::-1]
    fd = 4800 if p.n<8 else 6000
    bd = 4000 if p.n<8 else 4900
    if double:
        rails.append(box(0, -spine-depth-cap, cap, depth+cap))
        ind, outd = (bd, fd) if rev else (fd, bd)
        halves = split(in_rooms, [p.a[i] for i in in_rooms])
        faces = [strip(ids, p.a, ind) for ids in halves]
        x = min(end-span(face) for end,face in zip(ends,faces))
        for i, face in enumerate(faces):
            pack_strip(plan, face, x, 0 if not i else -spine, ind if not i else -ind)
        if mode=="cross":
            for key in in_rooms:
                del plan[key]
            ind = max(ind, round(max(sum(p.a[k] for k in ids) for ids in halves)/depth)+2)
            faces = [strip(ids, p.a, ind) for ids in halves]
            x = min(ends)-main
            halls.append(box(x,-spine-span(faces[1]),x+main,span(faces[0])))
            pack_strip(plan, faces[0], x-ind, 0, ind, True)
            pack_strip(plan, faces[1], x-ind, -spine-span(faces[1]), ind, True)
            plan[in_entry], doors[in_entry] = box(x-ind, -spine, x, 0), 0
        elif other:
            x -= 2800
            plan[other[0]], doors[other[0]] = box(x, 0, x+2800, 2600), 3
        if mode!="cross":
            plan[in_entry], doors[in_entry] = box(x-2300, -spine, x, 0), 0
        # Keep staff support attached to the return leg, flanking its door.
        halves = split(out_rooms, [p.a[i] for i in out_rooms])
        faces = [strip(ids, p.a, outd) for ids in halves]
        if max(map(span, faces)) > depth+cap:
            outd = max(outd, round(max(sum(p.a[k] for k in ids) for ids in halves)/(depth+cap))+2)
            faces = [strip(ids, p.a, outd) for ids in halves]
        pack_strip(plan, faces[0], cap, 0, outd, True)
        pack_strip(plan, faces[1], cap, -spine-span(faces[1]), outd, True)
        plan[out_entry], doors[out_entry] = box(cap,-spine,cap+outd,0), 1
        if side:
            plan[side[0]], doors[side[0]] = box(ends[0]-2600, depth, ends[0], depth+cap), 0
    else:
        if p.n==2 and mode=="court":
            fd, bd = 4100, 3500
        front, rear = strip(in_rooms, p.a, fd), strip(out_rooms, p.a, bd)
        x = min(ends[0], -span(front)-(3300 if mode=="lobby" else 0))
        if mode=="lobby":
            center = plan[bank[len(bank)//2].gate].centroid.x
            halves = split(in_rooms, [p.a[i] for i in in_rooms])
            low, high = [strip(ids,p.a,fd) for ids in halves]
            start = max(x+span(low), min(-3300-span(high), round(center)-1650))
            pack_strip(plan, low, start-span(low), -spine, -fd)
            pack_strip(plan, high, start+3300, -spine, -fd)
            plan[in_entry], doors[in_entry] = box(start,-spine-fd,start+3300,-spine), 2
        else:
            pack_strip(plan, front, x, -spine, -fd)
            plan[in_entry], doors[in_entry] = box(x-2600,-spine,x,0), 0
        if span(rear)>-ends[0]:
            raise ValueError("rear support exceeds total branch frontage")
        pack_strip(plan, rear, (ends[0]-span(rear))//2, depth+cap, bd)
        plan[out_entry], doors[out_entry] = box(0, depth, 2600, depth+cap), 1
        if side:
            plan[side[0]], doors[side[0]] = box(ends[0]-2600,depth,ends[0],depth+cap), 0
    plan[inner] = union_all([box(x, -spine, 0, 0), *halls]).simplify(0)
    plan[outer] = union_all(rails).simplify(0)
    assert set(plan)==set(p.info) and not any(s.interiors for s in plan.values())
    rec = dict(units=trace, depth=depth, inner=inner, outer=outer, shaft_widths_mm=[main,work,2400],
               clinical_shortfall_mm=sum(t[0] for t in costs), shape_penalty=sum(t[1] for t in costs))
    return plan, doors, courts, rec


def siting(p, plan, doors):
    land = p.land
    west, south, east, north = land.bounds
    shell = union_all(list(plan.values()))
    if shell.geom_type!="Polygon":
        raise ValueError("disconnected floor")
    shell = Polygon(shell.exterior).simplify(0)
    for matrix, codes in [((1,0,0,1), (0,1,2,3)), ((-1,0,0,1),(1,0,2,3)),
                          ((0,1,1,0),(2,3,0,1)), ((0,-1,1,0),(2,3,1,0)),
                          ((0,1,-1,0),(3,2,0,1)), ((0,-1,-1,0),(3,2,1,0))]:
        h = affine_transform(shell, (*matrix,0,0))
        a,b,c,d = h.bounds
        if c-a>east-west or d-b>north-south:
            continue
        points = {}
        for k, side in doors.items():
            l,v,r,t = affine_transform(plan[k], (*matrix,0,0)).bounds
            points[k] = [(l,(v+t)/2),(r,(v+t)/2),((l+r)/2,v),((l+r)/2,t)][codes[side]]
        def probes(lo, hi, axis):
            ideal = sum(p.anchors[k][axis]-q[axis] for k,q in points.items())/len(points)
            return sorted({round(lo),round(hi),round((lo+hi)/2),round(min(hi,max(lo,ideal)))})
        for dx in probes(west-a,east-c,0):
            for dy in probes(south-b,north-d,1):
                if land.covers(translate(h, dx, dy)):
                    length = sum(dist(p.anchors[k],(u+dx,v+dy)) for k,(u,v) in points.items())
                    yield length, (*matrix,dx,dy), {k:codes[s] for k,s in doors.items()}


def generate(inp, mode, seed):
    divide.cache_clear()
    p = Program(inp)
    if mode not in options(p.n):
        raise ValueError("unsupported strategy for this group count")
    trials, best = [], None
    # Vary the depth of the entire bank. An unbuildable or ill-proportioned run
    # changes branch depths, widths, gate dimensions and both primary rails.
    mean = sum(a for profile in p.profiles.values() for bundle in profile for _,a in bundle)/p.n
    for depth in range(round(mean/12000/250)*250+2500, round(mean/7300)+6500, 250):
        plan, doors, courts, rec = compose(p,mode,depth,Random(seed))
        fits = list(siting(p,plan,doors))
        trials.append([depth, len(fits), rec["clinical_shortfall_mm"],rec["shape_penalty"]])
        if not fits:
            continue
        approach, transform, sides = min(fits)
        objective = (rec["clinical_shortfall_mm"], round(rec["shape_penalty"],1), approach)
        if best is None or objective<best[0]:
            best = objective, plan, courts, rec, transform, sides
    report = dict(strategy=mode, seed=seed, workers=1, trials=trials, hubs=[p.main,p.work])
    if not best:
        return None, report | {"status":"no_siting"}
    _, plan, courts, rec, transform, sides = best
    shapes = {k: affine_transform(poly,transform) for k,poly in plan.items()}
    layout, missing = assemble_layout(inp,p.info,p.graph,shapes,sides,1200)
    reserved = [[v/1000 for v in affine_transform(c,transform).bounds] for c in courts]
    return layout, report | rec | dict(reserved=reserved, transform=transform, unplaced=missing,
                                       status="incomplete" if missing else "generated")
