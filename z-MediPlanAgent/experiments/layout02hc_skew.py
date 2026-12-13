"""Paired clinic bands in the free spans of a skew envelope. Integer millimetres."""
from itertools import pairwise, product
from math import ceil, dist, gcd

from shapely import LineString, Point, Polygon, box
from shapely.affinity import affine_transform, translate
from shapely.geometry import shape

from experiments.layout02hb_wings import unit, insert, joined, assemble
from tools.layout_geometry.routes import inner_portal, visible_path


def orientation(p, mask):
    """Quarter turns keep the original pixel-to-mm vertices and all core edges intact."""
    x, y, u, v = p.land.bounds
    frame = box(x, y, u, v) - p.land
    if frame.area:
        u = frame.bounds[0]
    for rot in [(1, 0, 0, 1), (0, -1, 1, 0), (0, 1, -1, 0), (-1, 0, 0, -1)]:
        shell = affine_transform(shape(mask['shell']), [*rot, 0, 0])
        a, b, c, d = shell.bounds
        dx = round((u + x - a - c) / 2)
        dy = round((v + y - b - d) / 2)
        if p.land.covers(translate(shell, dx, dy)):
            return dict(mask, to_site_mm=[*rot, dx, dy])
    raise ValueError('no quarter turn inside this site')


def in_frame(m, source):
    return affine_transform(shape(source), m['to_site_mm'])


def vestibules(shell, start, stop, rail_y, site, anchor, above):
    """Integer lattice points along a real sloping facade; require two jambs and a clear landing."""
    for a, b in pairwise(shell.exterior.coords):
        (x, y), (u, v) = sorted([tuple(map(int, a)), tuple(map(int, b))])
        n = gcd(u-x, v-y)
        if n < 3 or u <= start or x >= stop or u-x < abs(v-y):
            continue
        step = (u-x)//n, (v-y)//n
        def at(j):
            return x+j*step[0], y+j*step[1]
        lo, hi = ceil(1200/dist((0, 0), step)), int(1700/dist((0, 0), step))
        for stride, j in product(range(lo, hi+1), range(n)):
            if j+stride > n:
                continue
            for pad in [ceil(450 / step[0]), ceil(800 / step[0])]:
                if j < pad or j+stride+pad > n:
                    continue
                l, r = at(j-pad), at(j+stride+pad)
                if l[0] < start or r[0] > stop:
                    continue
                offsets = [(rail_y-t[1])*(1 if above else -1) for t in [l, r]]
                if min(offsets) < 1500 or max(offsets) > 5500:
                    continue
                seg = [at(j), at(j+stride)]
                cell = Polygon([l, *seg, r, (r[0], rail_y), (l[0], rail_y)])
                if not shell.covers(cell) or not shell.boundary.covers(LineString(seg)):
                    continue
                metres = [[i/1000, k/1000] for i, k in seg]
                room = Polygon([(i/1000, k/1000) for i, k in cell.exterior.coords])
                line = LineString(metres)
                midpoint = line.interpolate(.5, normalized=True).coords[0]
                if not (site-room).covers(Point(midpoint)):
                    continue
                outdoor = site - Polygon([(i/1000, k/1000) for i, k in shell.exterior.coords])
                if not inner_portal(room, metres, .603) or not inner_portal(room, metres, .6):
                    continue
                path = visible_path(outdoor, anchor, midpoint)
                if path:
                    yield LineString(path).length, cell, metres


def sections(p, m, depth, aisle, spine, apron, rear, front):
    """A transverse work rail, two facing pairs of banks, a public return below the core."""
    if len(p.groups) != 2 or len(p.front) != 3 or len(p.rear) != 2:
        return 'programme'
    shell = in_frame(m, m['shell'])
    cores = [in_frame(m, c) for c in m['cores']]
    if not cores:
        return 'no central reserve'
    x, y, u, v = map(int, shell.bounds)
    left = int(min(c.bounds[0] for c in cores))
    right = int(max(c.bounds[2] for c in cores))
    toe = int(max(c.bounds[3] for c in cores))
    upper = max(int(b) for a,b in shell.exterior.coords if b < y+(v-y)*.09)
    top = upper+spine+50
    cells, ends, limits = {}, [], []
    for side, group in enumerate(p.groups):
        parts, width, cost = unit(p, group, depth, aisle)
        if cost[0]:
            return 'equipment span'
        edge = right+50 if side else left-width-50
        insert(cells, parts, (1, 0, 0, -1, edge, top+depth))
        limits.append((edge, edge+width))
        ends.append(tuple(map(int, cells[group.branch].bounds)))
    if any(not shell.covers(g) for g in cells.values()):
        return 'clinic vs skew'
    # Shared service rooms stack along the short return. Solve their depths from their areas.
    inner = limits[1][1]
    offset = inner+spine
    end = top+spine
    for key in p.rear:
        h = round(p.a[key]/rear)
        cells[key] = box(offset, end, offset+rear, end+h)
        end += h
    if any(not shell.covers(cells[k]) for k in p.rear):
        return 'rear depth'
    base = toe+apron
    curb = base+spine
    pos = x+round((v-y)*.069)
    for key, run in zip(sorted(p.front, key=p.a.get, reverse=True), front, strict=True):
        h = round(p.a[key]/run)
        cells[key] = box(pos, curb, pos+run, curb+h)
        pos += run
    if any(not shell.covers(cells[k]) for k in p.front):
        return 'public depth'
    site = Polygon(p.inp['site']['boundary']['polygon']['exterior'])
    segments = {}
    for hub, a, b, level, above in [
            (p.work, offset, offset+rear, top, True),
            (p.main, pos, limits[1][1], curb, False)]:
        door, = p.entries[hub]
        anchor = tuple(t/1000 for t in p.anchors[door])
        doors = list(vestibules(shell, a, b, level, site, anchor, above))
        if not doors:
            return 'unseated '+hub
        _, cells[door], segments[door] = min(doors, key=lambda z: (z[0], -z[1].area))
    wi = cells[p.entries[p.work][0]].bounds
    pi = cells[p.entries[p.main][0]].bounds
    cells[p.work] = joined(box(ends[0][0]-100, top-spine, offset, top),
                           box(inner, top, offset, end-spine),box(offset,top,wi[2],top+spine))
    # Terminate the public rail against the actual angled entrance, outside the protected toes.
    origin = cells[max(p.front, key=p.a.get)].bounds[0]
    arms = []
    for j, k in enumerate(p.groups):
        lo, hi = limits[j]
        a = lo if j else hi-2*spine
        arms.append(box(a, top+depth, a+2*spine, base))
    cells[p.main] = joined(*arms, box(origin, base, pi[2], curb))
    return cells, segments, dict(banks=limits, core=[left, right, toe], top=top, curb=curb)


def candidate(p, m, args):
    result = sections(p, m, *args)
    if isinstance(result, str):
        return result
    cells, segments, details = result
    a, b, c, d, dx, dy = m['to_site_mm']
    inv = [a,c,b,d,-a*dx-c*dy,-b*dx-d*dy]
    source = {k:affine_transform(g, inv) for k,g in cells.items()}
    result = assemble(p, m, (source, {k:2 for k in segments}, details))
    if isinstance(result, str):
        return result
    layout, meta = result
    for d in layout['openings']:
        if d['to_id'] is None:
            d['segment'] = segments[d['from_id']]
    return layout, meta


def variants():
    return product([14400,14600,14800], [1350,1450], [1350,1500,1650], [50,200],
                   [3650,3900,4150], [(5300,4100,4200),(5000,4500,4400)])
