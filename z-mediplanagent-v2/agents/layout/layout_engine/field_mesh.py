"""Whole-site cell domains for an explicitly requested offline circulation study."""
from fractions import Fraction
from math import ceil, floor
from itertools import product

from services.geometry.fabric import footprint, outside_door
from services.geometry.geometry import box_test, corners, walls
from .domains import neighbors


def fringe(cells):
    return {p for a in cells for p in neighbors(a)} - cells


def connected(cells):
    if not cells:
        return False
    unseen = set(cells)
    todo = [unseen.pop()]
    while todo:
        for cell in neighbors(todo.pop()):
            if cell in unseen:
                unseen.remove(cell)
                todo.append(cell)
    return not unseen


def distances(cells, seeds):
    distance = dict.fromkeys(seeds, 0)
    todo = list(seeds)
    for p in todo:
        for q in neighbors(p):
            if q in cells and q not in distance:
                distance[q] = distance[p]+1
                todo.append(q)
    return distance


def mesh(problem, pitch, phase):
    """Balance residual bay width between the two limits of this trial."""
    bounds, ranges = [], []
    for k in (0,1):
        dim = [p[k] for p in problem.buildable]
        land = [p[k] for p in problem.redline]
        pad = (problem.column_size+1)//2
        left, right = ceil(min(dim))+pad, floor(max(dim))-pad
        a,b = pitch
        if (phase+k) % 2:
            a,b = b,a
        step = a+b
        n = max(1, (right-left)*2//step)
        residual = right-left-(n//2*step + (a if n%2 else 0))
        start = left+residual//2
        low = floor(Fraction(min(land)-start,step))*2
        high = ceil(Fraction(max(land)-start,step))*2
        if high-low > 2000:
            raise ValueError("mesh_budget")
        bounds.append({i:start+i//2*step+(a if i%2 else 0) for i in range(low,high+1)})
        ranges.append(range(low,high))
    if len(ranges[0])*len(ranges[1]) > 50000:
        raise ValueError("mesh_budget")
    xs,ys = bounds
    land_test = box_test(problem.redline)
    boxes = {}
    usable = set()
    for x,y in product(*ranges):
        box = xs[x],ys[y],xs[x+1],ys[y+1]
        if land_test(box):
            boxes[x,y] = box
            if problem.covers_box(box) and all(problem.covers_box(footprint(p,problem.column_size))
                                               for p in corners(box)):
                usable.add((x,y))
    return boxes, usable


def shape(domain, count, phase):
    """Grow a connected occupied field. No circulation or group boundaries are set here."""
    if len(domain) < count:
        raise ValueError("field_capacity")
    i,j = zip(*domain)
    center = sum(i)/len(i),sum(j)/len(j)
    sizes = max(i)-min(i)+1, max(j)-min(j)+1

    def rank(cell):
        return (sum(((v-c)/s)**2 for v,c,s in zip(cell,center,sizes)),
                cell[phase%2],cell[1-phase%2])
    todo = {min(domain,key=rank)}
    body = set()
    while len(body) < count:
        if not todo:
            raise ValueError("disconnected_site")
        p = min(todo,key=rank)
        todo.remove(p)
        body.add(p)
        todo.update(set(neighbors(p)) & domain - body)
    return body


def exterior_patch(boxes, occupied, available, target, phase):
    """Grow a connected exterior use toward its area reference on an unequal mesh."""
    patch=set()
    actual=0
    def size(cell):
        x,y,r,t=boxes[cell]
        return (r-x)*(t-y)/1e6
    while actual<target:
        eligible=fringe(patch or occupied) & available
        if not eligible:
            if not patch:
                raise ValueError("exterior_capacity")
            break
        def priority(p):
            return (len(set(neighbors(p)) & patch), len(set(neighbors(p)) & occupied),
                    -abs(target-actual-size(p)),p[phase%2],p[1-phase%2])
        # Once close to the target a narrow cell may give a better fit than a full bay.
        closest=min(eligible,key=lambda p:(abs(target-actual-size(p)),p))
        cell=closest if actual+size(closest)>=target else max(
            (p for p in eligible if actual+size(p)<=target),key=priority)
        if patch and abs(target-actual-size(cell))>=abs(target-actual):
            break
        patch.add(cell)
        available.remove(cell)
        actual+=size(cell)
    return patch


def outdoor(problem, boxes, usable, target, pitch, phase, *, default_area=None, compose_envelope=False):
    unit = ((sum(pitch)/2)/1000)**2
    requirements = {}
    references_m2 = {}
    for i,spec in enumerate(problem.outdoor):
        for j in range(spec["count"]):
            references = [r for r in problem.outdoor_references if spec["kind"] in r["kinds"]]
            area = unit if default_area is None else default_area
            if references:
                ref = references[0]
                owners = sum(r["count"] for r in problem.outdoor if r["kind"] in ref["kinds"])
                area = ref["area_m2"]/owners
            requirements[i,j] = max(1,round(area/unit))
            references_m2[i,j] = area
    courts = {k for k in requirements if problem.outdoor[k[0]]["kind"]=="courtyard"}
    count = max(len(problem.rooms),round(target/unit)) + sum(requirements[k] for k in courts)
    if compose_envelope:
        from .massing import compose
        occupied = compose(usable, boxes, count, phase, tuple(e["source"] for e in problem.entries))
    else:
        occupied = shape(usable,count,phase)
    indoor = occupied.copy()
    assigned = {}
    for key in requirements:
        if key not in courts:
            continue
        edge = {p for p in indoor if set(neighbors(p))-indoor}
        depth = distances(indoor,edge)
        options = {p for p in indoor if depth[p] > 0}
        patch = set()
        for _ in range(requirements[key]):
            eligible = options if not patch else fringe(patch) & options
            if not eligible:
                raise ValueError("courtyard_capacity")
            p = max(eligible,key=lambda p:(depth[p],p[phase%2],p[1-phase%2]))
            patch.add(p)
            options.remove(p)
        indoor -= patch
        assigned[key] = patch
    if not connected(indoor):
        raise ValueError("court_separates_floor")
    available = boxes.keys()-occupied
    for key in requirements:
        if key in courts:
            continue
        if default_area is not None:
            assigned[key]=exterior_patch(boxes,occupied,available,references_m2[key],phase)
            continue
        patch = set()
        for _ in range(requirements[key]):
            eligible = fringe(patch or occupied) & available
            if not eligible:
                raise ValueError("exterior_capacity")
            cell = max(eligible,key=lambda p:(len(set(neighbors(p)) & occupied),
                                             len(set(neighbors(p)) & patch),p[phase%2],p[1-phase%2]))
            patch.add(cell)
            available.remove(cell)
        assigned[key] = patch
    return indoor, assigned, occupied


def arrivals(problem, boxes, indoor, envelope, phase, dimensions=None):
    """Use the approach direction and actual unobstructed facade. No exterior length metric."""
    edge = {p for p in indoor if set(neighbors(p))-envelope}
    blocks = {p:boxes[p] for p in envelope}
    posts = [footprint(p,problem.column_size) for p in {q for b in blocks.values() for q in corners(b)}]
    result = {}
    for entry in problem.entries:
        source = entry["source"]
        def alignment(cell):
            x,y,r,t = boxes[cell]
            dx,dy = abs(2*source[0]-x-r),abs(2*source[1]-y-t)
            conflicts = 0
            if dimensions:
                for name,p in result.items():
                    distance=max(abs(x+r-boxes[p][0]-boxes[p][2]),abs(y+t-boxes[p][1]-boxes[p][3]))
                    conflicts += int(distance < dimensions[name][0]+dimensions[entry["room"]][0])
            return (conflicts,min(dx,dy)/max(1,dx,dy),cell[phase%2],cell[1-phase%2])

        for cell in sorted(edge,key=alignment):
            box = boxes[cell]
            sides = [(w,-1 if box[1-w[0]]==w[1] else 1) for w in walls(box)]
            def obstacles(wall,middle):
                return (b for k,b in blocks.items() if k!=cell)
            if next(outside_door(source,sides,obstacles,posts,problem.redline,()),None):
                result[entry["room"]] = cell
                edge.remove(cell)
                break
        else:
            raise ValueError("no_exposed_entrance")
    return result
