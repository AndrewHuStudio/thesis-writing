"""Refine a same-run capacity partition into exact existing geometry.
Grid reservation is a soft proposal; invalid projected windows are not global proof.
"""
from math import sqrt,ceil,floor
from shapely import box,union_all
from shapely.affinity import translate
from .coordination_graph import rotations,coordinate
from .floor_concept import owner
from .traffic import OPENINGS
from .site import anchors,approach_face
from .site_capacity import _allocate


def _receiver_hint(p, g, sizes, key, rect):
    """Resize only a deficient soft hint. No side or dimension is fixed in CP."""
    from .orthogonal import FACES
    from .site import domain

    neighbours = {}
    gates = [[] for _ in FACES]
    for e in g["relations"]:
        if e["level"] != "must" or key not in (e["a"], e["b"]):
            continue
        kind = e["type"]
        if kind not in OPENINGS | {"wall"}:
            continue
        width = e.get("width", 1.8 if kind == "open" else 1.2 if kind == "wall" else 1.1)
        if kind == "interface":
            anchor = e["b"][1:]
            i = approach_face(p, anchor)
            margin = ceil(width*5) + (11 if e.get("primary") or anchor == "main" else 6)
            gates[i].append((10*anchors(p)[anchor][1-i%2], margin))
            continue
        other = e["b"] if key == e["a"] else e["a"]
        row = neighbours.setdefault(other, dict(wall=0, cuts={}, face=None))
        if kind == "wall":
            row["wall"] = max(row["wall"], ceil(width*10-1e-7))
        else:
            row["cuts"][e["id"]] = ceil(width*10)
        if e.get("face") in tuple(FACES):
            row["face"] = (FACES.index(e["face"]) + (0 if key == e["a"] else 2)) % 4
    if not neighbours:
        return rect
    required = []
    fixed = [0]*4
    for row in neighbours.values():
        cuts = list(row["cuts"].values())
        span = row["wall"]
        if cuts:
            span = max(span, 2*ceil(max(cuts)/2)+6, sum(cuts)+len(cuts)-1+5)
        required.append(span)
        if row["face"] is not None:
            fixed[row["face"]] += span
    outside = [2*max(m for _,m in edge)+40*(len(edge)-1) if edge else 0 for edge in gates]
    overlap = min(required)
    depth = max(overlap, min(ceil(10*sizes[k]["short"]-1e-7)+2 for k in neighbours))

    def fits(w, h):
        # Only the two end neighbours on a side can project beyond its ends.
        free = [length-gate for length, gate in zip((h,w,h,w), outside)]
        if sum(free) < sum(required) or any(a < b for a,b in zip(free, fixed)):
            return False
        return sum(min(2, a//overlap) + max(0, a-2*overlap)//depth for a in free) >= len(required)

    x, y, u, v = rect
    w, h = u-x, v-y
    if fits(w, h):
        return rect
    spec = sizes[key]
    short = ceil(spec["short"]*10-1e-7)+2
    ratio = round(spec.get("aspect", 2.35)*100)
    low = ceil(100*(spec["area"]+1)-1e-7)
    high = floor(100*spec["cap"]+1e-7)
    bounds = domain(p).bounds
    limits = [floor(10*(bounds[j+2]-bounds[j])) for j in (0,1)]
    best = None
    for a in range(short, min(limits[0], 2+high//(short-2))+1):
        lo = max(short, 2+ceil(low/(a-2)), 2+ceil((a-2)*100/ratio))
        hi = min(limits[1], 2+high//(a-2), 2+(a-2)*ratio//100)
        if lo > hi or not fits(a, hi):
            continue
        while lo < hi:
            mid = (lo+hi)//2
            if fits(a, mid):
                hi = mid
            else:
                lo = mid+1
        b = max(lo, min(h, limits[1], 2+high//(a-2), 2+(a-2)*ratio//100))
        score = (abs(a-w)+abs(b-h), abs((a-2)*(b-2)-(w-2)*(h-2)), a, b)
        if best is None or score < best:
            best = score
    if best is None:
        return rect
    lengths = best[-2:]
    origin = []
    for j,length in enumerate(lengths):
        centre = (rect[j]+rect[j+2]-length)/2
        for i in (1-j,3-j):
            for t,margin in gates[i]:
                centre = max(t+margin-length, min(centre, t-margin))
        origin.append(max(ceil(10*bounds[j]), min(round(centre), floor(10*bounds[j+2])-length)))
    return origin + [a+b for a,b in zip(origin, lengths)]


def guide_from_capacity(p,g,sizes,pool,capacity):
    tick=capacity['pitch'];ox,oy=capacity['origin'];assigned=capacity['assigned']
    regions={u:union_all([box(ox+x*tick,oy+y*tick,ox+(x+1)*tick,oy+(y+1)*tick)for x,y in cells])for u,cells in assigned.items()}
    centers={u:(r.centroid.x,r.centroid.y)for u,r in regions.items()};hint={};windows={};selected={}
    for u,r in regions.items():
        cx,cy=centers[u];lo,bot,hi,top=r.bounds
        # Only use windows in a disposable conditional solve. Actual geometry may
        # move into parts of adjacent nominal reservations if unrestricted solve needs it.
        windows[u]=[round(10*(lo-tick)),round(10*(bot-tick)),round(10*(hi+tick)),round(10*(top+tick))]
        if u in pool:
            best=None;i=0
            for row in pool[u]:
                if row['result']['status']!='verified':continue
                for cells,faces in rotations(row):
                    shape=union_all([box(*(x/10 for x in z))for z in cells.values()]);a,b,c,d=shape.bounds
                    width,height=c-a,d-b
                    # Align the actual occupied-cell shape, not its enclosing rectangle.
                    shifts=[(cx-(a+c)/2,cy-(b+d)/2),(lo-a,bot-b),(hi-c,top-d),(lo-a,cy-(b+d)/2),(cx-(a+c)/2,bot-b)]
                    for x,y in shifts:
                        z=translate(shape,xoff=x,yoff=y);inside=z.intersection(r).area/max(z.area,1e-9)
                        compatible=0;total=0
                        for e in g['relations']:
                            if e['level']!='must' or e['type'] not in OPENINGS|{'wall'}or e['id']not in faces:continue
                            a0,b0=owner(g,e['a']),owner(g,e['b']);other=b0 if a0==u else a0
                            if other not in centers:continue
                            total+=1;f=faces[e['id']];direction=centers[other][f%2]-centers[u][f%2]
                            if (direction>=0)==(f>=2):compatible+=1
                        score=(inside+(compatible/max(1,total))*.5,inside,-abs(x-cx),-i)
                        if best is None or score>best[0]:best=(score,x,y,i,width,height)
                    i+=1
            if best is None:raise ValueError('no real capacity offer '+u)
            score,x,y,i,width,height=best;hint[u]=[round(x*10),round(y*10),i];selected[u]=dict(inside_fraction=score[1],pose=i,area_m2=round(width*height,2))
        else:
            spec=sizes[u];short=spec['short'];target=max(spec['area']+1,min(spec.get('programme_target',spec['area']+1),spec['cap']))
            ratio=max(.2,min(5,(hi-lo)/max(.01,top-bot)));w=max(short,sqrt(target*ratio));h=max(short,target/w)
            if w*h>spec['cap']:w=max(short,sqrt(spec['cap']));h=max(short,spec['cap']/w)
            w+=.2;h+=.2;x=cx-w/2;y=cy-h/2
            # Preserve actual projected entrance lateral alignment in the hint.
            for e in g['relations']:
                if e['type']=='interface' and owner(g,e['a'])==u:
                    f=approach_face(p,e['b'][1:]);j=1-f%2;t=anchors(p)[e['b'][1:]][j]
                    if j==0:x=max(lo-w*.3,min(hi-w*.7,t-w/2))
                    else:y=max(bot-h*.3,min(top-h*.7,t-h/2))
            raw=[round(x*10),round(y*10),round((x+w)*10),round((y+h)*10)]
            hint[u]=_receiver_hint(p,g,sizes,u,raw)
    return hint,windows,selected


def directional_projection(g,pool,capacity,compat,hint):
    """Choose a conditional set of actual port poses from witnessed neighbour sides.
    It is never used to prove the unrestricted floor infeasible.
    """
    from .orthogonal import FACES
    from .site_capacity import DIRS
    cells={u:set(map(tuple,z))for u,z in capacity['assigned'].items()};sides={}
    for e in g['relations']:
        if e['level']!='must'or e['type']not in OPENINGS|{'wall'}or e['b'].startswith('@'):continue
        u,v=owner(g,e['a']),owner(g,e['b'])
        if u==v:continue
        z,t=cells[u],cells[v];counts=[sum((x+dx,y+dy)in t for x,y in z)for dx,dy in DIRS]
        sides[e['id']]=[i for i,x in enumerate(counts)if x]
    domains={};fixed={};quality={}
    for u,offers in pool.items():
        poses=[f for row in offers if row['result']['status']=='verified'for c,f in rotations(row)]
        options=[]
        for i in compat['domains'][u]:
            f=poses[i];score=0;total=0
            for e in g['relations']:
                if e['id']not in f or e['id']not in sides or not sides[e['id']]:continue
                a,b=owner(g,e['a']),owner(g,e['b']);expected=sides[e['id']]if a==u else [(x+2)%4 for x in sides[e['id']]]
                score+=f[e['id']]in expected;total+=1
            options.append((score,i==hint.get(u,[None])[-1],i,total))
        if not options:continue
        score,_,best,total=max(options);signature=poses[best]
        domains[u]=[i for i in compat['domains'][u]if poses[i]==signature]
        fixed[u]=signature;quality[u]=dict(matched=score,ports=total,allowed=len(domains[u]),selected=best)
    edges=[];directed=0
    for e in g['relations']:
        if e['level']!='must'or e['type']not in OPENINGS or e['type']=='interface' or e['id']not in sides:
            edges.append(e);continue
        u,v=owner(g,e['a']),owner(g,e['b']);a=fixed.get(u,{}).get(e['id']);b=fixed.get(v,{}).get(e['id'])
        if a is not None and b is not None and a!=(b+2)%4:
            # Contradictory rigid orientations must remain movable globally.
            return g,compat['domains'],dict(status='conflicting_pose_direction',quality=quality)
        direction=a if a is not None else (b+2)%4 if b is not None else max(sides[e['id']])if sides[e['id']] else None
        if direction is None or e.get('face')and e['face']!=FACES[direction]:edges.append(e);continue
        edges.append(e|dict(face=FACES[direction]));directed+=1
    return g|dict(relations=edges),compat['domains']|domains,dict(status='conditional',directed_edges=directed,quality=quality)

def release_projection(g,projected,domains,compat,core):
    """Release only provisional side/orientation guidance incident to a real
    conditional conflict. Original medical relations, widths and roles unchanged."""
    focus={owner(g,k)for e in core for k in (e['a'],e['b'])if not k.startswith('@')}
    originals={e['id']:e for e in g['relations']};edges=[];changed=[]
    for e in projected['relations']:
        if owner(g,e['a'])in focus or owner(g,e['b'])in focus:
            o=originals[e['id']];edges.append(o)
            if o!=e:changed.append(e['id'])
        else:edges.append(e)
    return g|dict(relations=edges),domains|{u:compat['domains'][u]for u in focus if u in compat['domains']},dict(focus=sorted(focus),released_directions=changed)

def refine(p,g,sizes,pool,compat,pitch,*,budget,seed,phase=0):
    return _refine(p,g,sizes,pool,compat,pitch,budget=budget,seed=seed,phase=phase)


def _refine(p,g,sizes,pool,compat,pitch,*,budget,seed,phase=0,guards=None,concept=None):
    # Keep the original macro share: reserve 40% for all-region capacity allocation;
    # use the rest for actual metric synthesis. No history poses enter.
    cap_budget=.40*budget
    capacity=_allocate(p,g,sizes,pool,pitch,budget=cap_budget,seed=seed,phase=phase,guide_only=True)
    result=dict(capacity=capacity,events=[],early_guards=guards is not None)
    left=max(0,budget-capacity.get('deterministic',0))
    from .receiver_projection import repair_scope

    def metric(hint=None):
        trial=coordinate(p,g,sizes,pool,exact=True,budget=left,seed=seed,report_time=True,
                         compact_occupancy=True,hint=hint,gate_anchor_tolerance=pitch,constrain=guards,
                         pose_domains=compat['domains'],pose_pairs=compat['pairs'])
        result['events'].append(dict(stage='unrestricted_metric',witness=trial))
        if 'state' not in trial and hint:
            result['repair_scope'] = repair_scope(g, pool, compat, hint)
        return trial|dict(capacity_refinement=result)
    if left<=0:return result|dict(status='CAPACITY_BUDGET')
    if 'assigned'not in capacity:
        # A coarse lattice may have no witness even when metric space is feasible.
        # A near-feasible partition is only a hint, and never admitted as capacity.
        source=capacity.get('near_capacity_assigned',{})
        if not source or source.keys()!=capacity['demand'].keys():
            return metric()
        # Near assignments can put required neighbours several bays apart or
        # obstruct a gate. Use only soft hints, never their windows or directions.
        hint,_,quality=guide_from_capacity(p,g,sizes,pool,capacity|dict(assigned=source))
        from .receiver_projection import gate_bounds, joint_hint

        hint, conflicts = gate_bounds(p, g, sizes, pitch, hint)
        result.update(hint_quality=quality, hint=hint, guide='soft_only', gate_conflicts=conflicts)
        joint = joint_hint(p, g, sizes, pool, pitch, seed=seed, budget=left / 4, concept=concept)
        if joint:
            trial = joint['witness']
            left -= trial.get('deterministic', left / 4)
            result['joint_receivers'] = joint
            if 'state' in trial:
                from .receiver_projection import attach_hints

                hint = hint | trial['state']
                before = repair_scope(g, pool, compat, hint)
                proposed, detail = attach_hints(p, g, sizes, pool, trial)
                candidate = hint | proposed
                after = repair_scope(g, pool, compat, candidate)
                detail.update(before=len(before['conflicts']), after=len(after['conflicts']))
                detail['used'] = detail['after'] < detail['before']
                if detail['used']:
                    hint = candidate
                result.update(guide='joint_receivers', hint=hint, attachment=detail)
        if left <= 0:
            return result | dict(status='CAPACITY_BUDGET')
        return metric(hint)
    witness=capacity
    hint,windows,quality=guide_from_capacity(p,g,sizes,pool,witness);result.update(hint_quality=quality,hint=hint,windows=windows)
    def bounds(m,rects):
        if guards is not None:
            guards(m,rects)
        for u,z in windows.items():
            if u not in rects:continue
            x=rects[u]
            m.add(x[0]>=z[0]);m.add(x[1]>=z[1]);m.add(x[2]<=z[2]);m.add(x[3]<=z[3])
    projection,poses,receipt=directional_projection(g,pool,witness,compat,hint);result['direction_projection']=receipt
    trial=coordinate(p,projection,sizes,pool,exact=True,budget=left*.6,seed=seed,report_time=True,
                     compact_occupancy=True,hint=hint,constrain=bounds,gate_anchor_tolerance=pitch,
                     pose_domains=poses,pose_pairs=compat['pairs'])
    result['events'].append(dict(stage='conditional_capacity_windows',witness=trial));left-=trial.get('deterministic',left*.6)
    if 'state' in trial:return trial|dict(capacity_refinement=result)
    if left<=0:return result|dict(status='CAPACITY_METRIC_'+trial['status'])
    return metric(hint)
