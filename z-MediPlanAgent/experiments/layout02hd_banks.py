"""Core-relative allocation in the site coordinate system. Units are integer mm."""
from math import ceil, floor, sqrt

from shapely import box, LineString, Polygon, union_all
from shapely.affinity import affine_transform
from experiments.layout02hc_skew import in_frame, vestibules
from experiments.layout02hb_wings import unit, insert, joined, assemble


def spans(shell, cores, top, bottom):
    """Intersect free X intervals over the entire requested depth, not a centroid scan."""
    x,_,u,_ = shell.bounds
    slab = box(x,top,u,bottom)
    gaps = slab-(shell-union_all(cores))
    from shapely import get_parts
    projected = sorted([p.bounds[0],p.bounds[2]] for p in get_parts(gaps) if p.area)
    start = x
    slots = []
    for l,r in [*projected,(u,u)]:
        if l-start >= 1200:
            slots.append([ceil(start),floor(l)])
        start = max(start,r)
    return slots


def entrance(p, shell, hub, start, stop, level, above):
    site = Polygon(p.inp['site']['boundary']['polygon']['exterior'])
    door, = p.entries[hub]
    anchor = tuple(t/1000 for t in p.anchors[door])
    choices = vestibules(shell,start,stop,level,site,anchor,above)
    return min(choices,key=lambda z:(z[0],-z[1].area),default=None)


def fit_banks(p, groups, shell, cores, top, base, rail):
    # Derive the shallowest equipment-compatible depth on the standard 100 mm grid.
    minimum = max(sum(p.a[k] for b in g.bundles for k in b)+p.a[g.gate] for g in groups)
    for depth in range(ceil(sqrt(minimum)/100)*100,base-top-rail+1,100):
        slots = spans(shell,cores,top,top+depth)
        if len(slots)<2:
            continue
        blocks = [unit(p,g,depth,rail) for g in groups]
        if all(cost[0]==0 and width+80<=r-l for (_,width,cost),(l,r) in zip(blocks,slots)):
            return depth,slots,blocks
    return None


def layout_banks(p,m,analysis,mode,swap=False,mirror=False,priority=False,rail=1350):
    shell = in_frame(m,m['shell'])
    cores = [in_frame(m,c) for c in m['cores']]
    if not cores or len(p.groups)!=2:
        return 'paired interface or core missing'
    assignment = analysis['partition']['assignment']
    groups = sorted(p.groups,key=lambda g:assignment[g.branch],reverse=swap)
    x,y,u,v = map(int,shell.bounds)
    # Resolve the first rail against the near facade and the protected toe.
    levels = [int(j) for _,j in shell.exterior.coords if j < min(c.bounds[1] for c in cores)]
    if not levels:
        return 'no near facade'
    high = max(levels)+50
    top = high+rail
    base = round(max(c.bounds[3] for c in cores))+50
    curb = base+rail
    fit = fit_banks(p,groups,shell,cores,top,base,rail)
    if not fit:
        return 'no equipment-compatible pair in free spans'
    depth,slots,blocks = fit
    rooms,segments,arms = {},{},[]
    order = list(reversed(p.rear)) if priority else p.rear
    for i,(g,(cells,width,_)) in enumerate(zip(groups,blocks)):
        l,r = slots[i]
        edge = l+50 if i else r-width-50
        sign = -1 if mirror and i else 1
        if mode=='mixed' and i:
            continue
        insert(rooms,cells,(sign,0,0,-1,edge+(width if sign<0 else 0),top+depth))
        branch = rooms[g.branch]
        if mode=='dual':
            # Feed on the branch axis, independently of the other group.
            centre = branch.centroid.x-edge
            # Centre the public approach between two 600 mm seat modules.
            at = edge+300+600*round((centre-300)/600)
            a,b = at-rail//2,at+rail//2
        else:
            a = edge if i else edge+width-2*rail
            b = a+2*rail
        arms.append(box(a,top+depth,b,base))
    first = int(rooms[groups[0].branch].bounds[0])-100
    if mode!='mixed':
        inner = int(rooms[groups[1].gate].bounds[2])
        offset = inner+rail
        rear = round(sqrt(sum(p.a[k] for k in order)/len(order))*.93/100)*100
        end = top+rail
        for k in order:
            h = round(p.a[k]/rear)
            rooms[k] = box(offset,end,offset+rear,end+h)
            end += h
        wi = entrance(p,shell,p.work,offset,offset+rear,top,True)
        if not wi:
            return 'no staff landing'
        rooms[p.work] = joined(box(first,high,offset,top),box(inner,top,offset,end-rail),
                               box(offset,top,wi[1].bounds[2],top+rail))
    else:
        # Turn the far bank through 90 degrees, shifting only its waiting apron around the core.
        g = groups[1]
        cells,width,_ = blocks[1]
        wi = entrance(p,shell,p.work,edge,u,top,True)
        if not wi:
            return 'no transverse landing'
        wi_x,_,wi_u,_ = wi[1].bounds
        neck = round(max(c.bounds[2] for c in cores if c.bounds[1]<=top+4000))+50
        available = wi_x-neck-rail
        if available<=0:
            return 'rear pinch'
        band = ceil(sum(p.a[k] for k in order)/available/100)*100
        pos = neck+rail
        for k in order:
            d = round(p.a[k]/band)
            rooms[k] = box(pos,high,pos+d,high+band)
            pos += d
        ledge = high+band
        start = ledge+rail
        end = start+width
        cap = floor((shell & LineString([(x,end),(u,end)])).bounds[2])-100
        outer = floor((shell & LineString([(x,ledge),(u,ledge)])).bounds[2])-rail-50
        far = min(edge+depth,cap,outer)
        dx = edge+depth-far
        gate = cells.pop(g.gate)
        insert(rooms,cells,(0,1,-1 if mirror else 1,0,far-depth,end if mirror else start))
        toe = int(max(c.bounds[3] for c in cores if c.bounds[3]<end))+50
        if toe>=end-rail or gate.bounds[3]<=dx+rail:
            return 'insufficient apron'
        apron = far-depth+gate.bounds[3]
        extend = round((p.a[g.gate]-(apron-edge)*width)/(end-toe))
        rooms[g.gate] = joined(box(edge,start,apron,end),box(edge-extend,toe,edge,end))
        arms.append(box(edge,end,min(apron,edge+2*rail),base))
        rear_end = rooms[g.branch].bounds[3]+50
        rooms[p.work] = joined(box(first,high,neck+rail,top),box(neck,top,neck+rail,ledge),
                               box(neck,ledge,far+rail,start),box(wi_x,top,wi_u,ledge),
                               box(far,start,far+rail,rear_end))
    # Larger frontages need the deeper end. Break ties using actual patient visits.
    visits = {k:sum(k in r['route'] for r in p.inp['spatial_topology']['instance_plan']['circulation'])
              for k in p.front}
    services = sorted(p.front,key=lambda k:(-p.a[k],k))
    if priority:
        services[1:] = sorted(services[1:],key=lambda k:(visits[k],p.a[k]))
    origin = min(int(a) for a,b in shell.exterior.coords if b>=v-500)+200
    pos = origin
    for k in services:
        run = round(max(4050,min(5000,.84*sqrt(p.a[k])))/100)*100
        if priority and k==services[-1]:
            run += 300
        h = round(p.a[k]/run)
        rooms[k] = box(pos,curb,pos+run,curb+h)
        pos += run
    pi = entrance(p,shell,p.main,pos,u,curb,False)
    if not pi:
        return 'no public landing'
    stop = max(a.bounds[2] for a in [*arms,pi[1]])
    rooms[p.main] = joined(*arms,box(origin,base,stop,curb))
    for hub,choice in [(p.main,pi),(p.work,wi)]:
        door, = p.entries[hub]
        _,rooms[door],segments[door] = choice
    details = dict(free_spans=slots,depth=depth,top=top,curb=curb,services=services,
                   group_order=[g.branch for g in groups],public_arms=[g.bounds for g in arms])
    a,b,c,d,dx,dy = m['to_site_mm']
    source = {k:affine_transform(g,[a,c,b,d,-a*dx-c*dy,-b*dx-d*dy]) for k,g in rooms.items()}
    result = assemble(p,m,(source,{k:2 for k in segments},details))
    if isinstance(result,str):
        return result+': '+','.join(k for k,r in rooms.items() if not in_frame(m,m['floor']).covers(r))
    layout,meta = result
    for door in layout['openings']:
        if door['to_id'] is None:
            door['segment'] = segments[door['from_id']]
    return layout,meta
