"""Refine a solved contact ordering in decimetres, moving every wall together."""
from math import ceil
from itertools import combinations
from random import Random
from shapely import Polygon,box as polygon,union_all
from ortools.sat.python import cp_model as cp
from layout_engine.site import domain
from layout_engine.boundaries import enclosure,cavities
from layout_engine.orthogonal import dimensions,FACES,separate
from layout_engine.traffic import OPENINGS
from layout_engine.floor_policy import axis_limit
from layout_engine.packing import Conflict
from portals import resolve


def repair(p,g,sizes,rects,seed,budget,priority=None):
    m=cp.CpModel()
    bounds=domain(p).bounds
    rng=Random(seed)
    cells={k:[round(v*10) for v in r] for k,r in rects.items()}
    vs={}
    cost=[]
    totals=[]
    for k,r in cells.items():
        s=sizes[k]
        b=vs[k]=[]
        for i,v in enumerate(r):
            x=m.new_int_var(round(bounds[i%2]*10)+2,round(bounds[i%2+2]*10)-2,k)
            b.append(x)
            delta=m.new_int_var(0,2000,"move")
            m.add_abs_equality(delta,x-v)
            cost.append(delta*rng.randint(10,20))
            m.add_hint(x,v)
        w,h=[m.new_int_var(1,1000,"dimension") for _ in (0,1)]
        m.add(w==b[2]-b[0])
        m.add(h==b[3]-b[1])
        extra=dimensions(m,k,s|dict(area=s["area"]+.13),w,h)
        area=extra+ceil(100*(s["area"]+.13)-1e-7)
        totals.append(area+2*(w+h)-4)
        if k in p["rooms"]:
            err=m.new_int_var(0,100000,"target")
            m.add_abs_equality(err,area-round(100*s["programme_target"]))
            cost.append(err)
        else:
            cost.append(extra)
    measured=enclosure(dict(boxes=rects,pitch=7.8))
    shell_limit=axis_limit(p)
    if measured["shell_m2"]>p["gross"][1]:
        shell_limit=min(shell_limit,int(100*(p["gross"][1]-measured["shell_m2"]+measured["axis_m2"]-.5)))
    m.add(sum(totals)<=shell_limit)
    widths={}
    for e in g["relations"]:
        a,b=e["a"],e["b"]
        if e["type"]=="interface":
            i=FACES.index(e["face"])
            j=1-i%2
            u=m.new_int_var(0,round(bounds[j+2]*10),"entrance")
            pad=ceil(e["width"]*5)+4
            m.add(u>=vs[a][j]+pad)
            m.add(u<=vs[a][j+2]-pad)
            for k,r in vs.items():
                if k!=a:
                    behind=r[i]>=vs[a][i] if i<2 else r[i]<=vs[a][i]
                    separate(m,[behind,r[j]>=u+pad,r[j+2]<=u-pad])
            continue
        if e["type"] in OPENINGS|{"wall"}:
            pair=frozenset((a,b))
            widths[pair]=max(widths.get(pair,0),ceil(e["width"]*10)+(0 if e["type"]=="wall" else 8))
    holes=list(cavities(union_all([polygon(*r) for r in rects.values()])))
    rim={k for k,r in rects.items() if any(polygon(*r).distance(h)<.001 for h in holes)}
    for a,b in combinations(cells,2):
        directions=[(cells[y][i]-cells[x][i+2],i,x,y) for x,y in [(a,b),(b,a)] for i in (0,1)]
        gap,i,x,y=max(directions)
        u,v=vs[x],vs[y]
        span=widths.get(frozenset((x,y)))
        j=1-i
        if span:
            m.add(u[i+2]==v[i])
            m.add(u[j+2]-v[j]>=span)
            m.add(v[j+2]-u[j]>=span)
            m.add(u[j+2]-u[j]>=span)
            m.add(v[j+2]-v[j]>=span)
        else:
            if x in rim and y in rim:
                separate(m,[u[i+2]<=v[i],u[j+2]<=v[j],v[j+2]<=u[j]])
                continue
            m.add(u[i+2]<=v[i])
            if gap==0 and sorted(d[0] for d in directions)[-2]<-5:
                m.add(u[i+2]==v[i])
    if priority:
        cost.extend(priority(m,vs,g))
    m.minimize(sum(cost))
    info=[]
    shapes=rects
    left=budget
    for _ in range(4):
        env=enclosure(dict(boxes=shapes,pitch=7.8))
        closed=list(cavities(union_all([polygon(*r) for r in shapes.values()])))
        for gap in env["voids"]:
            region=Polygon(gap["outline"],gap["holes"])
            interior=any(h.intersection(region).area>.001 for h in closed)
            touch=[k for k in shapes if polygon(*shapes[k]).intersection(region.boundary).length>.01]
            for a,b in combinations(touch,2):
                for i in (0,1):
                    j=1-i
                    for x,y in [(a,b),(b,a)]:
                        r,t=shapes[x],shapes[y]
                        lo,hi=max(r[j],t[j]),min(r[j+2],t[j+2])
                        if r[i+2]>=t[i] or lo>=hi:
                            continue
                        pocket=polygon(r[2],lo,t[0],hi) if i==0 else polygon(lo,r[3],hi,t[1])
                        if pocket.intersection(region).area<.01:
                            continue
                        u,v=vs[x],vs[y]
                        options=[v[i]<=u[i+2],v[j]>=u[j+2],u[j]>=v[j+2]]
                        if not interior:
                            options.append(v[i]-u[i+2]>=max(30,round(10*(t[i]-r[i+2]))+10))
                        separate(m,options)
        solver=cp.CpSolver()
        solver.parameters.random_seed=seed
        solver.parameters.num_search_workers=1
        solver.parameters.max_deterministic_time=min(.10,left)
        solver.parameters.linearization_level=1
        state=solver.solve(m)
        used=solver.response_proto.deterministic_time
        left-=used
        rec=dict(status=solver.status_name(state),time=used)
        info.append(rec)
        if state not in (cp.OPTIMAL,cp.FEASIBLE):
            break
        shapes={k:[solver.value(x)/10 for x in b] for k,b in vs.items()}
        env=enclosure(dict(boxes=shapes,pitch=7.8))
        rec.update(gaps=env["unassigned_m2"],rects=shapes)
        if env["shell_m2"]>p["gross"][1] and left>.01:
            rec["gross_excess"]=env["shell_m2"]-p["gross"][1]
            wall=env["shell_m2"]-env["axis_m2"]
            m.add(sum(totals)<=int(100*(p["gross"][1]-wall-.5)))
            continue
        if not env["voids"]:
            try:
                return resolve(g,dict(boxes=shapes,gates={},gate_anchor_tolerance=0)),info
            except Conflict as exc:
                rec["aperture"]=str(exc)
                break
        if left<.01:
            break
    return None,info
