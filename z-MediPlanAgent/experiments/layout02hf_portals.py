"""Noded shared faces. Conceptual adjacency and service interface witnesses are never doors."""
from itertools import pairwise
from math import dist
from shapely import Point, LineString, Polygon, box, get_parts, line_merge, union_all
from shapely.geometry import shape, mapping
from shapely.affinity import scale
from experiments.layout02f_use import clinical


def node(cells):
    # A projected sloping edge may have an extra vertex at a T-junction after grid rounding.
    # Insert that vertex on the opposite face. Recheck the drift instead of buffering rooms.
    points = {p for g in cells.values() for ring in [g.exterior,*g.interiors] for p in ring.coords}
    def split(ring):
        out = []
        for a,b in pairwise(ring.coords):
            out.append(a)
            if a[0]==b[0] or a[1]==b[1]:
                continue
            edge = LineString([a,b])
            x,y,u,v = edge.bounds
            hits = [p for p in points if x<p[0]<u and y<p[1]<v and edge.distance(Point(p))<.00002]
            out.extend(sorted(hits,key=lambda p:dist(a,p)))
        return out
    result = {k:Polygon(split(g.exterior),[split(h) for h in g.interiors]) for k,g in cells.items()}
    assert all(g.is_valid and g.hausdorff_distance(cells[k])<.000021 for k,g in result.items())
    return result


def straight(geometry):
    """Maximal straight portions, separating genuine changes in direction."""
    lines = []
    for g in get_parts(line_merge(geometry)):
        if g.geom_type!='LineString' or g.is_empty:
            continue
        pts = list(g.coords)
        a = pts[0]
        for b,c in pairwise(pts[1:]):
            if LineString([a,c]).distance(Point(b))>1e-7:
                lines.append(LineString([a,b]))
                a = b
        lines.append(LineString([a,pts[-1]]))
    return sorted(lines,key=lambda g:-g.length)


def segment(edge,where,width):
    return [list(edge.interpolate(where+i*width/2).coords[0]) for i in (-1,1)]


def approach(poly,seg,rad=.6):
    # For oblique faces the midpoint can differ by a few floating point ulps.
    (x,y),(u,v) = seg
    w = dist(*seg)
    for sign in (1,-1):
        pt = ((x+u)/2+sign*(v-y)*(rad+.002)/w,(y+v)/2+sign*(x-u)*(rad+.002)/w)
        if poly.covers(Point(pt)) and poly.boundary.distance(Point(pt))>=rad-1e-6:
            if (LineString([((x+u)/2,(y+v)/2),pt])-poly).length<1e-6:
                return pt
    return None


def metres(poly,factor):
    return scale(poly,factor,factor,origin=(0,0))


def preferred(p,k,g,wall,identifier):
    if p.spaces[k]['type']!='consultation' or len(p.graph[k])!=1 or not g.equals(g.envelope):
        return None
    # 02F defines furniture on a millimetre grid. Project the desired centre back to the true face.
    rect = box(*(round(u,3) for u in g.bounds))
    seg = [[round(v,3) for v in pt] for pt in [wall.coords[0],wall.coords[-1]]]
    trial = clinical(rect,[dict(id=identifier,segment=seg)],'consultation',True)
    if trial:
        centre = LineString(trial['openings'][identifier]).centroid
        at = wall.project(centre)
        if .6<=at<=wall.length-.6:
            return segment(wall,at,1.2)
    return None


def materialize(p,raw):
    px = node(raw)
    unit = p.mm/1000
    rooms = {k:metres(v,unit) for k,v in px.items()}
    walls = metres(p.shell,unit)
    doors,edges,failures = [],[],[]
    counter = {(e['source'],e['target']) for e in p.edges if e['type']=='service'}
    for r in sorted(p.edges,key=lambda t:t['type']=='service'):
        a,b = r['source'],r['target']
        external = r['type']=='entrance'
        record = dict(relation=r['id'],source=a,target=b,kind=r['type'],witnesses=[])
        edges.append(record)
        if b not in rooms or (not external and a not in rooms):
            failures.append([r['id'],'missing endpoint'])
            continue
        contact = rooms[b].boundary & (walls.boundary if external else rooms[a].boundary)
        lines = straight(contact)
        record['shared_m'] = contact.length
        points = r.get('evidence',[])
        if external:
            points = [r['id']]
        purpose = ('exterior' if external else 'door' if points else
                   'continuous' if r['type']=='access' else r['type'])
        # Interior portal locations are generated. Only multiplicity and identifiers came from the scan.
        busy = (a,b) in counter and r['type']=='access'
        for i,identifier in enumerate(points or [None]):
            width = .90 if purpose=='service' else 1.20
            choices = []
            for line in lines:
                if line.length<width-1e-7:
                    continue
                aim = (i+1)/(max(1,len(points))+1)
                if busy or purpose=='service':
                    aim = .27 if busy else .73
                tries = [aim,.5,.25,.75,.14,.86,.37,.63,.08,.92]
                if external:
                    pt = Point([j*unit for j in p.anchors[b]])
                    if line.distance(pt)>1e-6:
                        continue
                    tries = [line.project(pt)/line.length]
                for ratio in tries:
                    x = line.length*ratio
                    if x<width/2-1e-7 or x+width/2>line.length+1e-7:
                        continue
                    seg = segment(line,x,width)
                    if purpose=='door':
                        for k in (a,b):
                            suggested = preferred(p,k,rooms[k],line,identifier)
                            if suggested and line.buffer(1e-6).covers(LineString(suggested)):
                                seg = suggested
                    if any(LineString(seg).distance(LineString(w['segment_m']))<.05 for w in doors):
                        continue
                    if purpose=='service':
                        choices.append((0,-line.length,abs(ratio-aim),seg))
                    else:
                        bad = sum(not approach(rooms[k],seg) for k in (a,b) if k)
                        choices.append((bad,-line.length,abs(ratio-aim),seg))
            if not choices:
                failures.append([r['id'],'no supported '+purpose])
                continue
            bad,_,_,seg = min(choices)
            rec = dict(id=identifier,relation=r['id'],from_id=b if external else a,
                       to_id=None if external else b,purpose=purpose,segment_m=seg,
                       clear=not bad if purpose!='service' else None)
            record['witnesses'].append(rec)
            if identifier:
                doors.append(rec)
            if bad:
                failures.append([r['id'],'no approach'])
    return dict(rooms_px={k:mapping(g) for k,g in px.items()},doors=doors,
                relations=edges,issues=failures,unit_mm_per_px=p.mm)


def original(p,data,rooms):
    """A has dots, not width evidence. Snap a diagnostic trial to each side independently."""
    from experiments.layout02hf_audit import upright
    unit = p.mm/1000
    rows,doors = [],[]
    for r in data['relations']:
        a,b = r['source'],r['target']
        external = r['type']=='entrance'
        evidence = [r] if external else r.get('openings',[])
        contact = rooms[b].boundary & (rooms[a].boundary if a else p.shell.boundary)
        entry = dict(relation=r['id'],source=a,target=b,kind=r['type'],witnesses=[],
                     shared_m=contact.length*unit)
        rows.append(entry)
        for o in evidence:
            pt = Point(upright(o['position_px']))
            ends = {}
            for k in (a,b):
                if not k:
                    continue
                options = []
                for wall in straight(rooms[k].boundary):
                    w = 1.2/unit
                    if wall.length>=w:
                        at = max(w/2,min(wall.length-w/2,wall.project(pt)))
                        options.append((wall.interpolate(at).distance(pt),segment(wall,at,w)))
                if options:
                    offset,seg = min(options)
                    if offset<=16:
                        ends[k] = [[x*unit,y*unit] for x,y in seg]
            rec = dict(id=o['id'],relation=r['id'],from_id=b if external else a,
                       to_id=None if external else b,purpose='point_only',
                       observed_px=list(pt.coords[0]),side_trials_m=ends)
            entry['witnesses'].append(rec)
            doors.append(rec)
    return dict(rooms_px={k:mapping(g) for k,g in rooms.items()},doors=doors,
                relations=rows,issues=[],unit_mm_per_px=p.mm)
