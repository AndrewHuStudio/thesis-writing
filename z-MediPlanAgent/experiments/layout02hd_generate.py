"""Budgeted action generation. The schedule takes a structural description, never a case ID."""
from math import sqrt
from statistics import median
from shapely import LineString, Polygon, get_parts
from tools.layout_geometry.routes import inner_portal
from shapely import box, union_all
from experiments.layout02h_banks import joined, slice_at
from experiments.layout02hb_court import build, propose
from experiments.layout02hc_run import SELECT
from experiments.layout02hc_ends import terminal_bays
from experiments.layout02hc_use import project
from experiments.layout02hd_banks import layout_banks


def actions(data, fixed=None):
    options = data['eligible']
    if fixed and fixed not in options:
        raise ValueError('strategy unavailable on this graph or site')
    if not options:
        return []
    if data['paired']:
        # Compare inside returns, direct connections and a turned bank if the facade narrows.
        order = ['wings','dual','mixed'] if data['mask']['slants'] else ['dual','wings']
        order = [fixed] if fixed else [k for k in order if k in options]
        def variant(i):
            j = i//len(order)
            return dict(mode=order[i%len(order)],mirror=j%2==1,swap=j%2==0,
                        priority=j in (2,3),rail=1320 if j>=4 else 1350)
    else:
        if fixed:
            order = [(fixed,scale,0) for scale in (1.35,1.45,1.55,1.6,1.15,1.25)]
        else:
            order = [('mixed',1,0),('court',1.35,0),('mixed',1.35,.45),
                     ('court',1.45,0),('mixed',1.55,.85),('mixed',1.35,.85)]
        def variant(i):
            mode,scale,step = order[i]
            return dict(mode=mode,scale=scale,step=step,side=(mode=='mixed' and not step))
    return [variant(i) for i in range(6)]


def revise(jobs, index, history, paired):
    """Spend only an unexecuted slot. Never retry by growing the queue."""
    job = jobs[index]
    if not paired and index==3:
        if history[0].get('blocked') and history[1].get('seats',0)<history[2].get('seats',0)+1:
            return dict(job,mode='court',scale=1.6,side=False,step=0), 'blocked side plus lost seats: flatten end bay'
    if paired and index>=3:
        sample = history[index-3]
        if sample.get('reason') or sample.get('blocked'):
            good = [r for r in history[:3] if r.get('seats') and not r.get('blocked')]
            if good:
                target = max(good,key=lambda r:r['seats'])
                return dict(job,mode=target['mode'],rail=1320), 'failed interface: move to viable family'
        if job['mode']=='mixed' and sample.get('seats',0)<max(q.get('seats',0) for q in history):
            return dict(job,rail=1320), 'lost seats: recover frontage on turned bank'
    return job,'scheduled'


def release(hull, cells, areas, limit, run, width, shift):
    """Release a contiguous service, waiting and path zone. Use spare depth only up to the setback."""
    l,b = map(int,cells['toilet'].bounds[:2])
    a = int(cells['wait'].bounds[0])
    h = int(hull.bounds[3])
    available = (hull & box(a,b,limit,h))-cells['sample2']
    spare = available.area-areas['wait']-areas['toilet']-(l-a)*run
    x = l+round(max(0,spare/run)*shift)
    wc = box(x,b,x+width,b+round(areas['toilet']/width))
    link = joined(cells['patient_link'],box(a,b,x,b+run))
    zone = available-union_all([wc,link])
    if zone.area<areas['wait']:
        return 'waiting deficit'
    cut = slice_at(zone,areas['wait'],a,limit)
    hall = (zone & box(a,0,cut,h)).simplify(0)
    return dict(cells,wait=hall,patient_link=link,toilet=wc)


def align_transfer(layout,topo,services=()):
    """Slide a terminal service door towards its arrival and onward path on their shared hub."""
    rooms = {s['id']:Polygon(s['polygon']['exterior']) for s in layout['spaces']}
    doors = {frozenset([v['from_id'],v['to_id']]):v for v in layout['openings']}
    flows = {r['id']:r['kind'] for r in topo['circulation']}
    paths = [r['route'] for r in topo['instance_plan']['circulation'] if flows[r['flow_id']] in ('patient','staff')]
    edits = {}
    for k in sorted(set(services) or ({r[0] for r in paths}&{r[-1] for r in paths})):
        links = [pair for pair in doors if k in pair and None not in pair]
        if len(links)!=1 or None in links[0]:
            continue
        hub, = links[0]-{k}
        current = doors[links[0]]
        targets = [LineString(doors[frozenset(r[1:3])]['segment']).centroid for route in paths
                   for r in [route,route[::-1]] if len(r)>=3 and r[:2]==[k,hub]]
        line = LineString(current['segment'])
        wall = next((w for w in get_parts(rooms[k].boundary & rooms[hub].boundary)
                     if w.geom_type=='LineString' and w.covers(line)),None)
        if not targets or wall is None or wall.length<1.3:
            continue
        axis = int(wall.bounds[0]==wall.bounds[2])
        t = median(pt.coords[0][axis] for pt in targets)
        pad = .05+line.length/2
        delta = max(wall.bounds[axis]+pad,min(t,wall.bounds[axis+2]-pad))-line.centroid.coords[0][axis]
        seg = [list(pt) for pt in line.coords]
        for pt in seg:
            pt[axis] = round(pt[axis]+delta,3)
        if wall.covers(LineString(seg)) and all(inner_portal(rooms[q],seg,.602) for q in (k,hub)):
            edits[k] = [current['segment'],seg]
            current['segment'] = seg
    return edits


def layout_court(p,m,mode,scale,step,side):
    depth,old,leg,trim,_,rail,wing = SELECT
    width = round(sqrt(p.a['toilet'])*scale/50)*50
    if side:
        rooms = build(p,wing,depth,rail,2800,4200,5298,-1,'side')
    else:
        rooms = terminal_bays(p,*SELECT)
        if isinstance(rooms,str):
            return rooms
        cells = release(p.floor,{k:rooms[v] for k,v in p.keys.items()},p.a,p.edges[-3],leg,width,step)
        rooms = cells if isinstance(cells,str) else p.check(cells)
    if isinstance(rooms,str):
        return rooms
    layout = propose(p,rooms,m,-1)
    if layout is None:
        return 'no admissible portal'
    out = project(layout,m,True)
    return out,dict(transfer=align_transfer(out,p.inp['spatial_topology']),sections={k:rooms[p.keys[k]].bounds for k in
                      ['toilet','sample','sample2','patient_link','work_link','wait','diagnostic_wait']})


def construct(p,mask,data,args):
    if args['mode'] not in data['eligible']:
        return 'ineligible family'
    if data['paired']:
        result = layout_banks(p,mask,data,**args)
        if isinstance(result,str):
            return result
        layout,meta = result
        meta['transfer'] = align_transfer(layout,p.inp['spatial_topology'],[*p.front,*p.anchors])
        return layout,meta
    return layout_court(p,mask,**args)
