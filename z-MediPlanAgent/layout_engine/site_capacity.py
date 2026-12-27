"""Movable site-wide capacity partition, a design-time guide not a floor plan.
All functional regions compete for actual parcel cells and receiving frontage.
Original exact room and role constraints remain authoritative for admission.
"""
from collections import defaultdict,Counter
from itertools import product
from math import ceil,floor,sqrt
from time import perf_counter
from shapely.geometry import box,Point
from ortools.sat.python import cp_model as cp
from .site import domain,anchors,approach_face
from .floor_concept import owner
from .traffic import OPENINGS
from .coordination_graph import rotations

DIRS=((-1,0),(0,-1),(1,0),(0,1))

def norm(cells):
    x=min(a for a,b in cells);y=min(b for a,b in cells)
    return frozenset((a-x,b-y)for a,b in cells)

def shape_variants(n,max_n):
    """Connected actual cell sets, not fixed block slots. Allow bars, rectangles,
    staggered end bays and L-shaped regions; shape/position chosen jointly."""
    seen=set()
    for size in range(n,max_n+1):
        for w in range(1,max(2,ceil(sqrt(size)*1.8)+1)):
            h=ceil(size/w)
            if w>size:continue
            for cells in ([(i%w,i//w)for i in range(size)],[(i//w,i%w)for i in range(size)]):
                for xsign,ysign in product((-1,1),repeat=2):
                    s=norm([(a*xsign,b*ysign)for a,b in cells]);seen.add(s)
    return sorted(seen,key=lambda s:(len(s),max(max(x for x,y in s),max(y for x,y in s)),sorted(s)))

def raster(cells,tick):
    # Use positive-area coverage of actual member boxes, never fill an empty concavity.
    z=set()
    for a,b,c,d in cells.values():
        for x in range(floor(a/tick),ceil(c/tick)):
            for y in range(floor(b/tick),ceil(d/tick)):
                if min(c,(x+1)*tick)>max(a,x*tick)+1e-7 and min(d,(y+1)*tick)>max(b,y*tick)+1e-7:z.add((x,y))
    return norm(z)

def receiver_spans(g,pool):
    """A receiver must physically span the *separation* of actual door intervals,
    not only the sum of door widths. Compute a necessary tangent bound from
    each verified regional pose, retaining the least over available offers.
    """
    from .orthogonal import FACES
    bounds={}
    for u,offers in pool.items():
        candidates=defaultdict(list)
        for row in offers:
            if row['result']['status']!='verified':continue
            boxes=row['result']['plan']['boxes'];groups=defaultdict(list)
            for e in row['graph']['relations']:
                if e['type']!='interface' or e['id']not in row['ports']:continue
                target=e['b'][1:]
                if target not in g['nodes']:continue
                v=owner(g,target);face=FACES.index(row['ports'][e['id']]);j=1-face%2;z=boxes[e['a']]
                margin=(ceil(ceil(10*e.get('width',1.1))/2)+3)/10
                groups[v,face].append((z[j],z[j+2],margin,e['id']))
            by=defaultdict(list)
            for (v,f),intervals in groups.items():
                span=max(max(2*m for lo,hi,m,eid in intervals),max(lo+2*m for lo,hi,m,eid in intervals)-min(hi-2*m for lo,hi,m,eid in intervals))
                by[v].append(dict(face=FACES[f],span_m=round(span,6),ports=[x[3]for x in intervals]))
            for v,faces in by.items():candidates[v].append(dict(span_m=max(x['span_m']for x in faces),faces=faces))
        for v,options in candidates.items():
            k=tuple(sorted((u,v)));best=min(options,key=lambda x:x['span_m']);old=bounds.get(k)
            if old is None or best['span_m']>old['span_m']:bounds[k]=best|dict(source=u,receiver=v)
    return bounds

def demand_contract(g,sizes,pool,tick):
    nodes=defaultdict(list)
    for k in g['nodes']:nodes[owner(g,k)].append(k)
    required=defaultdict(dict);gates=defaultdict(list)
    for e in g['relations']:
        if e['level']!='must' or e['type'] not in OPENINGS|{'wall'}:continue
        a,b=owner(g,e['a']),owner(g,e['b'])
        if e['type']=='interface':gates[a].append(e);continue
        if a==b:continue
        pair=tuple(sorted((a,b)));end=tuple(sorted((e['a'],e['b'])))
        required[pair][end]=max(required[pair].get(end,0),e.get('width',1.2))
    span_bounds=receiver_spans(g,pool)
    links={k:dict(width_m=sum(v.values()),cells=max(1,ceil(sum(v.values())/tick-1e-7)),distinct_endpoints=len(v),
                  continuous_cells=max(1,ceil(span_bounds.get(k,{}).get('span_m',0)/tick-1e-7)),receiving_span=span_bounds.get(k))for k,v in required.items()}
    demand={}
    for u,ids in nodes.items():
        if u in pool:
            areas=[sum((v[2]-v[0])*(v[3]-v[1])for v in row['result']['plan']['boxes'].values())for row in pool[u]]
            area=min(areas);target=area
        else:
            # A design-before planning lower bound; not an exact room dimension.
            area=sum(sizes[k]['area']+.4*sqrt(sizes[k]['area'])+.04 for k in ids)
            target=max(area,sum(sizes[k].get('programme_target',sizes[k]['area'])for k in ids))
        n=max(1,ceil(area/(tick*tick)-1e-7))
        edge_load=sum(v['width_m']for pair,v in links.items()if u in pair)
        # The number of independent neighbours is a topological frontage demand.
        count=sum(u in pair for pair in links)
        # Each bay has up to four exposed faces, but same-unit adjacencies consume
        # two faces. For a connected n-cell polyomino, at most 2n+2 outer faces.
        n=max(n,ceil((count-2)/2),max((v['continuous_cells']for pair,v in links.items()if u in pair),default=1))
        demand[u]=dict(members=sorted(ids),min_m2=area,target_m2=target,min_cells=n,frontage_m=edge_load,incident_links=count,rigid=u in pool)
    return nodes,demand,links,gates

def constructive(cells,placements,links,gates,gate_cells,gate_rays,demand,*,seed,limit=1800,seconds=3):
    """Bounded graph-frontier packing. Every accepted solution independently
    satisfies all capacity cells, shared edges and approach rays. Failure is not proof.
    """
    from random import Random
    rng=Random(seed);start=perf_counter();coords=sorted(cells);idx={c:i for i,c in enumerate(coords)}
    def mask(z):return sum(1<<idx[c]for c in z)
    allmask=mask(cells);near={c:[(c[0]+dx,c[1]+dy)for dx,dy in DIRS]for c in cells}
    adj=defaultdict(dict)
    for (a,b),sp in links.items():adj[a][b]=sp;adj[b][a]=sp
    options={}
    for u,rows in placements.items():
        os=[]
        for i,z in enumerate(rows):
            m=mask(z);side=tuple(mask({(c[0]+dx,c[1]+dy)for c in z if (c[0]+dx,c[1]+dy) in cells})for dx,dy in DIRS)
            boundary=(side[0]|side[1]|side[2]|side[3])&~m
            gate_opts=[]
            for e in gates.get(u,()):
                key=e['id'];gate_opts.append([(key,c,mask(gate_rays[key][c]))for c in z&gate_cells[key]if not(set(gate_rays[key][c])&z)])
            choices=[]
            for group in product(*gate_opts):
                ray=0
                for _,c,b in group:ray|=b
                choices.append((ray,group))
            if not choices:continue
            # Compact occupied area is a soft ranking; reserve more exposed frontage
            # to high-demand receivers. Real gate rays remain explicit constraints.
            cx=sum(x for x,y in z)/len(z);cy=sum(y for x,y in z)/len(z)
            center=(cx,cy);exposed=boundary.bit_count()
            os.append((i,m,side,boundary,choices,center,exposed))
        options[u]=os
    best={};best_depth=0;attempts=0;trace=[];assigned={};blocked=0;selected_gates={}
    def contact(a,b):return sum((v&b[1]).bit_count()for v in a[2])
    def run(a,b):
        best=0
        for side,near_mask in enumerate(a[2]):
            occupied=near_mask&b[1];by=defaultdict(list);j=1-side%2
            while occupied:
                bit=occupied&-occupied;occupied-=bit;c=coords[bit.bit_length()-1];by[c[side%2]].append(c[j])
            for column in by.values():
                cnt=0;previous=None
                for v in sorted(column):
                    cnt=cnt+1 if previous is not None and v==previous+1 else 1;previous=v;best=max(best,cnt)
        return best
    def deficit(a,b,sp):
        if not sp:return 0
        return max(0,sp['cells']-contact(a,b))+ (max(0,sp['continuous_cells']-run(a,b))if sp['continuous_cells']>1 else 0)
    def feasible(u,occupied,reserved):
        rows=[];next_count=sum(v not in assigned for v in adj[u]);known=[(v,n)for v,n in adj[u].items()if v in assigned]
        for opt in options[u]:
            i,z,sides,boundary,choices,c,exposed=opt
            if z&(occupied|reserved):continue
            if any(deficit(opt,assigned[v],sp)for v,sp in known):continue
            free=boundary&~(occupied|reserved)
            # Each distinct remaining neighbouring region needs a unique adjacent
            # cell (different regions cannot occupy the same cell).
            if free.bit_count()<next_count:continue
            ray_opts=[(ray,group)for ray,group in choices if not(ray&occupied)]
            if not ray_opts:continue
            ray,group=min(ray_opts,key=lambda x:x[0].bit_count())
            # Favor frontage supply and central accessible locations; vary tie order
            # deterministically by the run seed. No historical placement enters.
            score=(max(0,next_count+2-free.bit_count()),len(rows)*0, (z.bit_count()-demand[u]['min_cells'])*.7 -free.bit_count()*.12 +ray.bit_count()*.08, rng.random())
            rows.append((score,opt,ray,group))
        return rows
    def visit(occupied,reserved):
        nonlocal best,best_depth,attempts,blocked
        if len(assigned)>best_depth:best=dict(assigned);best_depth=len(assigned)
        if len(assigned)==len(options):return True
        if attempts>=limit or perf_counter()-start>seconds*.45:return False
        pending=[u for u in options if u not in assigned and (not assigned or set(adj[u])&set(assigned))]
        if not pending:pending=[u for u in options if u not in assigned]
        # Begin with the highest-connectivity/gate receiver. Then use fail-first
        # among its actual adjacent remaining regions to avoid a 199th-room failure.
        if not assigned:pending=[max(pending,key=lambda u:(len(adj[u]),bool(gates.get(u)),demand[u]['min_cells'],u))]
        candidates=[]
        for u in pending:
            rows=feasible(u,occupied,reserved)
            if not rows:blocked+=1;return False
            candidates.append((len(rows),-sum(v in assigned for v in adj[u]),-len(adj[u]),u,rows))
        _,_,_,u,rows=min(candidates,key=lambda r:r[:4]);rows.sort(key=lambda r:r[0])
        for _,opt,ray,group in rows[:min(len(rows),28)]:
            attempts+=1;assigned[u]=opt;selected_gates[u]=group
            if visit(occupied|opt[1],reserved|ray):return True
            assigned.pop(u,None);selected_gates.pop(u,None)
            if attempts>=limit or perf_counter()-start>seconds*.45:break
        return False
    def raymask(group):
        v=0
        for _,_,r in group:v|=r
        return v
    ok=visit(0,0)
    lns=[];best_cost=None
    if not ok:
        # Reuse the current-run feasible prefix, then jointly repair overlaps and
        # missing frontage obligations rather than discarding all assigned regions.
        assigned=dict(best);selected_gates={u:opt[4][0][1]for u,opt in assigned.items()}
        def context(u):
            occ=ray=0
            for v,opt in assigned.items():
                if v==u:continue
                occ|=opt[1];ray|=raymask(selected_gates.get(v,()))
            return occ,ray
        def cost(u,opt,group,occ,ray):
            overlap=(opt[1]&occ).bit_count();blocked=(opt[1]&ray).bit_count()+(raymask(group)&occ).bit_count()
            missing=sum(deficit(opt,assigned[v],sp)for v,sp in adj[u].items()if v in assigned and v!=u)
            return overlap*10+missing*14+blocked*9, overlap,missing,blocked
        def choose(u,noise=0):
            occ,ray=context(u);candidate=None;rank=None
            for opt in options[u]:
                for _,group in opt[4]:
                    v=cost(u,opt,group,occ,ray);key=(v[0]+noise*rng.random(),opt[1].bit_count(),rng.random())
                    if rank is None or key<rank:rank=key;candidate=(opt,group)
            return candidate
        for u in sorted(set(options)-set(assigned),key=lambda u:(-len(adj[u]),-demand[u]['min_cells'],u)):
            opt,group=choose(u);assigned[u]=opt;selected_gates[u]=group
        def violations():
            return {u:cost(u,opt,selected_gates[u],*context(u))for u,opt in assigned.items()}
        def coupled_pair(u,v):
            saved={k:(assigned.pop(k),selected_gates.pop(k))for k in (u,v)}
            def candidates(k):
                occ,ray=context(k);rr=[]
                for opt in options[k]:
                    for _,group in opt[4]:
                        val=cost(k,opt,group,occ,ray)[0];rr.append((val,rng.random(),opt,group))
                rr.sort(key=lambda z:z[:2]);first=rr[:55];limit=rr[0][0]+14
                diverse=[z for z in rr[55:]if z[0]<=limit];rng.shuffle(diverse)
                return first+diverse[:25]
            a,b=candidates(u),candidates(v);best_pair=None;rank=None
            required=adj[u].get(v)
            for ca,_,xa,ga in a:
                ra=raymask(ga)
                for cb,_,xb,gb in b:
                    rb=raymask(gb);pen=ca+cb+20*(xa[1]&xb[1]).bit_count()+28*deficit(xa,xb,required)+18*((xa[1]&rb).bit_count()+(xb[1]&ra).bit_count())
                    key=(pen,xa[1].bit_count()+xb[1].bit_count())
                    if rank is None or key<rank:rank=key;best_pair=(xa,ga,xb,gb)
            xa,ga,xb,gb=best_pair;assigned[u]=xa;selected_gates[u]=ga;assigned[v]=xb;selected_gates[v]=gb
            return saved,rank[0]
        best_full=dict(assigned);best_full_gates=dict(selected_gates);best_cost=10**9
        for k in range(160):
            scores=violations();total=sum(v[0]for v in scores.values())
            if total<best_cost:
                best_cost=total;best_full=dict(assigned);best_full_gates=dict(selected_gates);lns.append(dict(iteration=k,penalty=total,overlap=sum(v[1]for v in scores.values()),missing=sum(v[2]for v in scores.values()),approach=sum(v[3]for v in scores.values())))
            if total==0:ok=True;break
            if perf_counter()-start>seconds:break
            if k%4==0 and total<=140:
                from itertools import combinations
                conflicts=[]
                for u,v in combinations(sorted(assigned),2):
                    a,b=assigned[u],assigned[v];missing=deficit(a,b,adj[u].get(v));clash=(a[1]&b[1]).bit_count();approach=(a[1]&raymask(selected_gates[v])).bit_count()+(b[1]&raymask(selected_gates[u])).bit_count()
                    if missing or clash or approach:conflicts.append((-(14*missing+10*clash+9*approach),u,v))
                if conflicts:
                    _,u,v=sorted(conflicts)[(k//4)%len(conflicts)];saved,_=coupled_pair(u,v)
                    if sum(z[0]for z in violations().values())<=total:continue
                    for key,(opt,group)in saved.items():assigned[key]=opt;selected_gates[key]=group
            bad=[u for u,v in sorted(scores.items(),key=lambda kv:-kv[1][0])if v[0]>0]
            u=bad[k%min(3,len(bad))];opt,group=choose(u,noise=0 if k%5 else 8);assigned[u]=opt;selected_gates[u]=group
        if not ok:assigned=best_full;selected_gates=best_full_gates
    # Persist actual near-feasible capacity positions separately from admitted
    # results; exact collision and approach defects remain visible.
    from itertools import combinations
    conflicts=[]
    for u,v in combinations(sorted(assigned),2):
        a,b=assigned[u],assigned[v];missing=deficit(a,b,adj[u].get(v));overlap=(a[1]&b[1]).bit_count()
        approach=(a[1]&raymask(selected_gates.get(v,()))).bit_count()+(b[1]&raymask(selected_gates.get(u,()))).bit_count()
        if missing or overlap or approach:conflicts.append(dict(a=u,b=v,missing=missing,overlap=overlap,approach=approach))
    return dict(status='FEASIBLE'if ok else 'UNKNOWN',attempts=attempts,best_depth=best_depth,blocked=blocked,seconds=perf_counter()-start,
                indices={k:v[0]for k,v in assigned.items()}if ok else {},best_indices={k:v[0]for k,v in assigned.items()},
                lns=lns,best_penalty=best_cost,conflicts=conflicts,
                gates={key:dict(cell=c,clear_ray=[z for z in coords if ray&(1<<idx[z])])for group in selected_gates.values()for key,c,ray in group})

def solve_capacity(p,g,sizes,pool,pitch,*,budget,seed,phase=0,workers=1):
    return _allocate(p,g,sizes,pool,pitch,budget=budget,seed=seed,phase=phase,workers=workers)


def _allocate(p,g,sizes,pool,pitch,*,budget,seed,phase=0,workers=1,guide_only=False):
    start=perf_counter();land=domain(p);X,Y,U,V=land.bounds
    # Column reference pitch defines grid spacing but no preselected building slots.
    tick=float(pitch);origin=[X,Y]
    cells={(i,j)for i in range(floor((U-X)/tick))for j in range(floor((V-Y)/tick))if land.covers(box(X+i*tick,Y+j*tick,X+(i+1)*tick,Y+(j+1)*tick))}
    nodes,demand,links,gates=demand_contract(g,sizes,pool,tick)
    # A coarse full-bay partition intentionally over-reserves small spaces; fine
    # dimensions may move across capacity boundaries. Coarse failure is conditional.
    report=dict(version='site-capacity/1',pitch=tick,origin=origin,site_cells=sorted(cells),site_area=land.area,
                demand=demand,links=[dict(a=a,b=b,**v)for (a,b),v in links.items()],phase=phase)
    if sum(q['min_cells']for q in demand.values())>len(cells):return report|dict(status='CAPACITY_GRID_TOO_COARSE',seconds=perf_counter()-start)
    gate_cells={};gate_rays={};points=anchors(p)
    for u,edges in gates.items():
        for e in edges:
            k=e['b'][1:];face=approach_face(p,k);dx,dy=DIRS[face];axis=face%2;cross=1-axis;t=points[k][cross]
            # The building can set back from the parcel: allow all inward cells
            # along the actual gate approach direction, and keep the exterior ray free.
            outside=list(cells)
            def distance(c):
                centre=origin[cross]+(c[cross]+.5)*tick
                return abs(centre-t)
            # Use real lateral anchor proximity and the actual outward side.
            # More than one cell is available; this is not a fixed entrance slot.
            close={c for c in outside if distance(c)<=tick*1.25+1e-7}
            if not close:close=set(sorted(outside,key=lambda c:(distance(c),c))[:3])
            gate_cells[e['id']]=close
            rays={}
            for c in close:
                ray=[];z=(c[0]+dx,c[1]+dy)
                while 0<=z[0]<ceil((U-X)/tick) and 0<=z[1]<ceil((V-Y)/tick):
                    if z in cells:ray.append(z)
                    z=(z[0]+dx,z[1]+dy)
                rays[c]=ray
            gate_rays[e['id']]=rays
    placements={};cell_lists=defaultdict(list);adj_cache={}
    for u,spec in demand.items():
        n=spec['min_cells'];target=ceil(spec['target_m2']/(tick*tick))
        max_n=max(n,min(n+2,target+1))
        if u not in pool:
            # A controlled/public spine can span several bays while using only a
            # fraction of each bay's reserved area. Length is derived from the size
            # range and the minimum clear width; no arbitrary one-cell corridor.
            short=min(sizes[k]['short'] for k in nodes[u]);cap=sum(sizes[k]['cap'] for k in nodes[u])
            length_cap=ceil(cap/(short*tick))
            max_n=max(max_n,min(length_cap,max(n+4,ceil(spec['target_m2']/(short*tick))+2,8)))
        # Bounded alternatives reflect flexible region capacity, not exact room area.
        shapes=shape_variants(n,max_n)
        if u in pool:
            examples={raster(c,tick*10)for row in pool[u]for c,f in rotations(row)}
            shapes=sorted(set(shapes)|{x for x in examples if n<=len(x)<=max_n+2},key=lambda s:(len(s),sorted(s)))
        # For very large regions preserve diverse aspect/shape families with small
        # capacity drift; no shape is declared necessary for final feasibility.
        if len(shapes)>80:
            # Keep the extreme bars and L alternatives at *each* candidate capacity.
            bands=defaultdict(list)
            for shape in shapes:bands[len(shape)].append(shape)
            chosen=[]
            for k,rows in bands.items():
                ordered=sorted(rows,key=lambda s:(max(max(x for x,y in s),max(y for x,y in s)),sorted(s)))
                chosen.extend(ordered[:4]+ordered[-8:])
            shapes=sorted(set(chosen),key=lambda s:(len(s),sorted(s)))
        opts=[];seen=set()
        for shape in shapes:
            for base in sorted(cells):
                z=frozenset((base[0]+a,base[1]+b)for a,b in shape)
                if not z<=cells or z in seen:continue
                if any(not any(not (set(gate_rays[e['id']][c])&z) for c in z&gate_cells[e['id']])for e in gates.get(u,())):continue
                boundary={c for c in z if any((c[0]+dx,c[1]+dy)not in z for dx,dy in DIRS)}
                exposed=sum((c[0]+dx,c[1]+dy)not in z for c in boundary for dx,dy in DIRS)
                if exposed<spec['incident_links']:continue
                seen.add(z);opts.append(z)
        if not opts:return report|dict(status='CAPACITY_NO_PLACEMENT',unit=u,seconds=perf_counter()-start)
        placements[u]=opts
        report.setdefault('placements',{})[u]=len(opts)
    proposal=constructive(cells,placements,links,gates,gate_cells,gate_rays,demand,seed=seed)
    report['construction']=proposal
    focus={k for e in proposal.get('conflicts',[])for k in (e['a'],e['b'])}
    # A full-bay search can spend the entire floor budget in CP presolve alone.
    # If the conflict exceeds the existing neighbourhood, spend the remaining
    # budget directly on real room dimensions. A stand-alone capacity query
    # still gets the full model. Never certify a conflicting proposal.
    if guide_only and len(focus)>6:
        near={k:sorted(placements[k][i])for k,i in proposal['best_indices'].items()}
        return report|dict(status='UNKNOWN',deterministic=0,seconds=perf_counter()-start,
                           deferred='conflicts beyond local repair',near_capacity_assigned=near)
    m=cp.CpModel();select={};bits={};cell_occ=defaultdict(list);owns={}
    for u,opts in placements.items():
        q=select[u]=m.new_int_var(0,len(opts)-1,'placement/'+u)
        bs=[m.new_bool_var(f'place/{u}/{i}')for i in range(len(opts))];bits[u]=bs;m.add_exactly_one(bs)
        m.add(q==sum(i*b for i,b in enumerate(bs)))
        if u in proposal['best_indices']:
            chosen=proposal['best_indices'][u];m.add_hint(q,chosen)
            for i,v in enumerate(bs):m.add_hint(v,int(i==chosen))
        owned=defaultdict(list)
        for i,z in enumerate(opts):
            for c in z:owned[c].append(bs[i])
        for c,ps in owned.items():
            v=m.new_bool_var('owned/'+u+'/'+str(c));m.add(v==sum(ps));owns[u,c]=v;cell_occ[c].append(v)
    occupied={}
    for c,bs in cell_occ.items():
        v=occupied[c]=m.new_bool_var('occupied/'+str(c));m.add(v==sum(bs))
    gate_choices={}
    for u,edges in gates.items():
        for e in edges:
            key=e['id'];choices=[];exposed=defaultdict(list)
            for i,z in enumerate(placements[u]):
                for c in z&gate_cells[key]:
                    ray=gate_rays[key][c]
                    if not(set(ray)&z):exposed[c].append(bits[u][i])
            for c,ps in exposed.items():
                ray=gate_rays[key][c];v=m.new_bool_var('approach/'+key+'/'+str(c));m.add(sum(ps)>=v)
                for rc in ray:
                    if rc in occupied:m.add(occupied[rc]==0).only_enforce_if(v)
                choices.append((v,c,ray))
            if not choices:return report|dict(status='CAPACITY_GATE_EMPTY',gate=key,seconds=perf_counter()-start)
            m.add_exactly_one([v for v,c,ray in choices]);gate_choices[key]=choices
    # The occupancy indicators are shared across all contact obligations. Avoid
    # enormous absolute-placement pair tables; a receiving edge exists iff both
    # adjacent cells belong to the required pair. CP can jointly select every unit.
    for (u,v),spec in links.items():
        flags=[];directed={}
        for c in cells:
            if (u,c)not in owns:continue
            for dx,dy in DIRS:
                n=(c[0]+dx,c[1]+dy)
                if (v,n)not in owns:continue
                b=m.new_bool_var('contact/'+u+'/'+v+'/'+str(c)+'/'+str(n));m.add_implication(b,owns[u,c]);m.add_implication(b,owns[v,n]);flags.append(b);directed[c,(dx,dy)]=b
        report.setdefault('potential_contact_edges',{})[u+'|'+v]=len(flags)
        if len(flags)<spec['cells']:return report|dict(status='CAPACITY_INTERFACE_EMPTY',pair=[u,v],seconds=perf_counter()-start)
        m.add(sum(flags)>=spec['cells'])
        if spec['continuous_cells']>1:
            runs=[];length=spec['continuous_cells']
            for (c,direction),flag in directed.items():
                tangent=(0,1)if direction[0]else (1,0)
                seq=[directed.get(((c[0]+i*tangent[0],c[1]+i*tangent[1]),direction))for i in range(length)]
                if any(x is None for x in seq):continue
                b=m.new_bool_var('run/'+u+'/'+v+'/'+str(c)+'/'+str(direction));m.add_bool_and(seq).only_enforce_if(b);runs.append(b)
            if not runs:return report|dict(status='CAPACITY_CONTINUOUS_FRONTAGE_EMPTY',pair=[u,v],seconds=perf_counter()-start)
            m.add_bool_or(runs)
    def measure_link(a,b,sp):
        count=sum((x+dx,y+dy)in b for x,y in a for dx,dy in DIRS);longest=0
        for d in DIRS:
            normal=0 if d[0] else 1;j=1-normal;rows=defaultdict(list)
            for c in a:
                if (c[0]+d[0],c[1]+d[1])in b:rows[c[normal]].append(c[j])
            for vv in rows.values():
                run=0;last=None
                for z in sorted(vv):run=run+1 if last is not None and z==last+1 else 1;last=z;longest=max(longest,run)
        assert count>=sp['cells'] and longest>=sp['continuous_cells']
        return count*tick,longest*tick
    if proposal['status']=='FEASIBLE':
        chosen={u:placements[u][i]for u,i in proposal['indices'].items()}
        assert len(chosen)==len(demand) and sum(map(len,chosen.values()))==len(set().union(*chosen.values()))
        used=set().union(*chosen.values());measured=[]
        for (u,v),sp in links.items():
            contact_m,continuous_m=measure_link(chosen[u],chosen[v],sp)
            measured.append(dict(a=u,b=v,required_m=sp['width_m'],contact_m=contact_m,continuous_m=continuous_m,required_continuous_m=sp.get('receiving_span',{}).get('span_m',0)if sp.get('receiving_span')else 0))
        for key,w in proposal['gates'].items():assert not(set(w['clear_ray'])&used)
        return report|dict(status='FEASIBLE_CONSTRUCTIVE',deterministic=0,seconds=perf_counter()-start,assigned={k:sorted(v)for k,v in chosen.items()},
                           interface_witness=measured,reserved_area_m2=sum(map(len,chosen.values()))*tick*tick,gate_witness=proposal['gates'])
    report['near_capacity_assigned']={k:sorted(placements[k][i])for k,i in proposal['best_indices'].items()}
    stages=[];remaining=budget
    if focus and len(focus)<=6 and len(proposal['best_indices'])==len(placements):
        # The actual conflicting units and their most relevant receiving neighbours
        # may move together. Everyone else is a same-run conditional incumbent,
        # not an immutable architectural constraint. Full model budget remains.
        direct=sorted({v for u in focus for a,b in links for v in ((b,)if a==u else (a,)if b==u else ()) if v not in focus},key=lambda v:(-demand[v]['incident_links'],v))
        focus|=set(direct[:max(0,6-len(focus))]);trial=m.clone()
        for u,i in proposal['best_indices'].items():
            if u not in focus:trial.add(select[u]==i)
        s=cp.CpSolver();s.parameters.num_search_workers=workers;s.parameters.random_seed=seed;s.parameters.max_deterministic_time=budget*.65
        status=s.solve(trial);used=s.response_proto.deterministic_time;remaining-=used
        stages.append(dict(stage='conflict_neighbourhood',focus=sorted(focus),status=s.status_name(status),deterministic=used))
    else:status=cp.UNKNOWN
    if status not in (cp.OPTIMAL,cp.FEASIBLE) and remaining>0:
        s=cp.CpSolver();s.parameters.num_search_workers=workers;s.parameters.random_seed=seed;s.parameters.max_deterministic_time=remaining
        status=s.solve(m);used=s.response_proto.deterministic_time;remaining-=used
        stages.append(dict(stage='unrestricted',status=s.status_name(status),deterministic=used))
    report.update(status=s.status_name(status),deterministic=sum(x['deterministic']for x in stages),seconds=perf_counter()-start,search=stages)
    if status not in (cp.OPTIMAL,cp.FEASIBLE):return report
    selected={u:placements[u][s.value(q)]for u,q in select.items()}
    assert all(len(z)>=demand[u]['min_cells'] for u,z in selected.items())
    assert sum(map(len,selected.values()))==len(set().union(*selected.values()))
    measured=[]
    for (u,v),spec in links.items():
        contact_m,continuous_m=measure_link(selected[u],selected[v],spec);measured.append(dict(a=u,b=v,required_m=spec['width_m'],contact_m=contact_m,continuous_m=continuous_m,required_continuous_m=spec.get('receiving_span',{}).get('span_m',0)if spec.get('receiving_span')else 0))
    return report|dict(assigned={k:sorted(v)for k,v in selected.items()},interface_witness=measured,
                        reserved_area_m2=sum(map(len,selected.values()))*tick*tick,
                        gate_witness={key:dict(cell=c,clear_ray=ray)for key,choices in gate_choices.items()for v,c,ray in choices if s.value(v)})
