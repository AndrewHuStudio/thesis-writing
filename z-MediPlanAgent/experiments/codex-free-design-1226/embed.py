"""A common decimetre CP-SAT model. No columns of rooms or fixed circulation geometry."""
from itertools import combinations
from math import ceil, floor
from random import Random
import networkx as nx
from ortools.sat.python import cp_model as cp
from shapely import box,union_all

from layout_engine.orthogonal import dimensions, contact, separate, FACES, refine_voids, fill_cycle
from layout_engine.coordination_graph import shared_wall
from layout_engine.site import domain
from layout_engine.traffic import OPENINGS
from layout_engine.boundaries import enclosure, cavities
from layout_engine.yard_fit import feedback
from layout_engine.floor_policy import axis_limit


def solve_positions(p,g,sizes,seed,budget,history):
    topology=nx.Graph()
    for edge in g["relations"]:
        if edge["type"] in OPENINGS|{"wall"}:
            topology.add_edge(edge["a"],edge["b"])
    leaves={k for k in sizes if topology.degree(k)==1 and k in p["rooms"]}
    whole_graph,all_sizes=g,sizes
    sizes={k:s for k,s in sizes.items() if k not in leaves}
    g=g|dict(relations=[e for e in g["relations"] if not leaves.intersection((e["a"],e["b"]))])
    domain_shape=domain(p)
    if not domain_shape.equals(box(*domain_shape.bounds)):
        raise ValueError("Local CP trial accepts a rectangular buildable region only")
    bounds=domain_shape.bounds
    lengths=[floor((bounds[i+2]-bounds[i]-.4)*10) for i in (0,1)]
    model=cp.CpModel()
    rng=Random(seed)
    boxes, dims, net, cost = {}, {}, {}, []
    intervals=[[],[]]
    axes=[model.new_int_var(1,n,"hull") for n in lengths]
    step=5
    def grid(lo,hi,name):
        x=model.new_int_var(ceil(lo/step),floor(hi/step),name)
        return step*x
    for k,s in sizes.items():
        r=boxes[k]=[grid(0,n,k) for n in lengths*2]
        wh=dims[k]=[]
        for i,n in enumerate(lengths):
            w=grid(ceil(s["short"]*10)+2,min(n,ceil(10*s["cap"]/s["short"])+2),k)
            wh.append(w)
            intervals[i].append(model.new_interval_var(r[i],w,r[i+2],k))
            model.add(r[i+2]<=axes[i])
        extra=dimensions(model,k,s|dict(area=s["area"]+.16),*wh)
        demand=sum(p["rooms"][q]["short"]+.6 if q in leaves else 3.0 for q in topology[k])
        model.add(2*sum(wh)>=ceil(10*demand))
        net[k]=extra+ceil(100*(s["area"]+.16)-1e-7)
        if k in p["rooms"]:
            err=model.new_int_var(0,ceil(100*s["cap"]),"programme")
            model.add_abs_equality(err,net[k]-round(s["programme_target"]*100))
            cost.append(err)
            prior=history.get("types",{}).get(s["kind"])
            if prior:
                long=model.new_int_var(1,max(lengths),"long")
                model.add_max_equality(long,wh)
                deviation=model.new_int_var(0,max(lengths)*1000,"shape")
                model.add_abs_equality(deviation,10*long-round(10*prior["aspect"])*(sum(wh)-long))
                cost.append(deviation)
        else:
            cost.append(extra)
    for i in (0,1):
        model.add_min_equality(0,[r[i] for r in boxes.values()])
    model.add(sum(net[k]+2*sum(dims[k])-4 for k in sizes)<=axis_limit(p)-
              sum(ceil(100*p["rooms"][k]["area"]) for k in leaves))
    doors, exposed, choices = set(), {}, {}
    for e in g["relations"]:
        if e["type"] not in OPENINGS:
            continue
        a,b=e["a"],e["b"]
        if e["type"]!="interface":
            choices[a,b]=contact(model,e,boxes,{},lengths,{},[],1)[0]
            doors.add(frozenset((a,b)))
            continue
        i=FACES.index(e["face"])
        j=1-i%2
        r=boxes[a]
        u=model.new_int_var(0,lengths[j],"gate")
        margin=ceil(5*e["width"])+4
        model.add(u>=r[j]+margin)
        model.add(u<=r[j+2]-margin)
        exposed[e["id"]]=(u,i)
        for key,t in boxes.items():
            if key!=a:
                behind=t[i]>=r[i] if i<2 else t[i]<=r[i]
                separate(model,[behind,t[j]>=u+margin,t[j+2]<=u-margin])
        err=model.new_int_var(0,2*lengths[j],"gate offset")
        model.add_abs_equality(err,2*u-r[j]-r[j+2])
        cost.append(err*3)
    for e in g["relations"]:
        pair=frozenset((e["a"],e["b"]))
        if e["type"]=="wall" and pair not in doors:
            shared_wall(model,e,boxes)
            doors.add(pair)
    for a,b in combinations(boxes,2):
        if frozenset((a,b)) in doors:
            continue
        x,y=boxes[a],boxes[b]
        dirs=[]
        for i in (0,1):
            for t,u in ((x,y),(y,x)):
                flag=model.new_bool_var("clear")
                model.add_linear_expression_in_domain(u[i]-t[i+2],cp.Domain.from_intervals(
                    [[0,0],[25,lengths[i]]])).only_enforce_if(flag)
                dirs.append(flag)
        model.add_bool_or(dirs)
    # Restrict only short contact cycles with a possible central void.
    adj=nx.Graph()
    adj.add_edges_from(sorted(pair) for pair in sorted(doors,key=sorted))
    at={e["b"]:[(v-domain_shape.centroid.coords[0][j])/max(lengths)*10 for j,v in
                 enumerate(p["source_contract"]["entrances"][e["b"][1:]]["point"])]
        for e in g["relations"] if e["type"]=="interface"}
    net_graph=adj.copy()
    net_graph.add_edges_from((e["a"],e["b"]) for e in g["relations"] if e["type"]=="interface")
    xy=nx.spring_layout(net_graph,seed=seed,pos=at,fixed=list(at),iterations=80,k=.18)
    # Use the force equilibrium solely to order free contact-face decisions.
    core=nx.core_number(adj)
    ordered=[]
    for a,b in sorted(choices,key=lambda e:-sum(core[k] for k in e)):
        delta=xy[b]-xy[a]
        priority=[-delta[0],-delta[1],delta[0],delta[1]]
        ordered.extend(t[0] for t in sorted(choices[a,b],key=lambda t:-priority[t[3]]))
    model.add_decision_strategy(ordered,cp.CHOOSE_FIRST,cp.SELECT_MAX_VALUE)
    for cycle in nx.minimum_cycle_basis(adj):
        if 4<=len(cycle)<=6:
            triangulate(model,boxes,cycle)
    model.minimize(sum(cost)+sum(q*rng.randint(37,59) for q in axes))
    records=[]
    left=budget
    detail=False
    while left>.015:
        solver=cp.CpSolver()
        solver.parameters.num_search_workers=1
        solver.parameters.random_seed=seed
        solver.parameters.linearization_level=0
        solver.parameters.cp_model_probing_level=0
        solver.parameters.use_phase_saving=True
        solver.parameters.symmetry_level=0
        solver.parameters.stop_after_first_solution=False
        solver.parameters.search_branching=cp.AUTOMATIC_SEARCH
        solver.parameters.max_deterministic_time=min(left,budget*(.35 if detail else .2))
        state=solver.solve(model)
        used=solver.response_proto.deterministic_time
        left-=used
        rec=dict(status=solver.status_name(state),time=used,branches=solver.num_branches,detail=detail)
        records.append(rec)
        if state==cp.MODEL_INVALID:
            raise ValueError(model.validate())
        if state not in (cp.OPTIMAL,cp.FEASIBLE):
            break
        cells={k:[solver.value(x) for x in r] for k,r in boxes.items()}
        offset=[round((bounds[i]+bounds[i+2]-max(r[i+2] for r in cells.values())/10)*5) for i in (0,1)]
        rects={k:[(x+offset[i%2])/10 for i,x in enumerate(r)] for k,r in cells.items()}
        gates={key:[(solver.value(u)+offset[1-i%2])/10,i] for key,(u,i) in exposed.items()}
        pos=dict(boxes=rects,gates=gates,gate_anchor_tolerance=0)
        env=enclosure(dict(boxes=rects,pitch=7.8,doors=[]))
        rec.update(objective=solver.objective_value,gaps=env["unassigned_m2"],rects=rects)
        if not detail:
            detail=True
            for a,b in combinations(boxes,2):
                for i in (0,1):
                    for key,other in [(a,b),(b,a)]:
                        if cells[key][i+2]<=cells[other][i]:
                            model.add(boxes[key][i+2]<=boxes[other][i])
            for k in sorted(leaves):
                s=all_sizes[k]
                r=boxes[k]=[grid(0,n,k) for n in lengths*2]
                wh=dims[k]=[]
                for i,n in enumerate(lengths):
                    w=grid(ceil(s["short"]*10)+2,min(n,ceil(10*s["cap"]/s["short"])+2),k)
                    wh.append(w)
                    model.add(r[i]+w==r[i+2])
                    model.add(r[i+2]<=axes[i])
                extra=dimensions(model,k,s|dict(area=s["area"]+.16),*wh)
                net[k]=extra+ceil(100*(s["area"]+.16)-1e-7)
                err=model.new_int_var(0,ceil(100*s["cap"]),"programme")
                model.add_abs_equality(err,net[k]-round(s["programme_target"]*100))
                cost.append(err)
                for e in whole_graph["relations"]:
                    if e["type"] in OPENINGS and k in [e["a"],e["b"]]:
                        contact(model,e,boxes,{},lengths,{},[],1)
                    if e["type"]=="interface":
                        u,i=exposed[e["id"]]
                        j=1-i%2
                        margin=ceil(5*e["width"])+4
                        behind=r[i]>=boxes[e["a"]][i] if i<2 else r[i]<=boxes[e["a"]][i]
                        separate(model,[behind,r[j]>=u+margin,r[j+2]<=u-margin])
                for a,t in boxes.items():
                    if a==k or topology.has_edge(a,k):
                        continue
                    separate(model,[r[2]<=t[0],t[2]<=r[0],r[3]<=t[1],t[3]<=r[1]])
            model.add(sum(net[k]+2*sum(dims[k])-4 for k in all_sizes)<=axis_limit(p))
            model.minimize(sum(cost)+sum(q*rng.randint(37,59) for q in axes))
            sizes=all_sizes
            continue
        from polish import repair
        if left>.1:
            finished,metrics=repair(p,whole_graph,sizes,rects,seed,min(.4,left-.1))
            rec["metric"]=metrics
            left-=sum(t["time"] for t in metrics)+.1
            if finished:
                return finished,records
        if not env["voids"]:
            return pos,records
        changes=refine_voids(model,boxes,pos)
        conflicts=feedback(g,dict(state={k:[round(v*10) for v in r] for k,r in rects.items()}),env)
        for a,b,i in conflicts:
            ra,rb=boxes[a],boxes[b]
            j=1-i
            separate(model,[rb[i]<=ra[i+2],rb[i]>=ra[i+2]+max(15,cells[b][i]-cells[a][i+2]+5),
                            ra[j]>=rb[j+2],rb[j]>=ra[j+2]])
        rec.update(closed=changes,refined=conflicts)
        if not changes and not conflicts:
            break
        model.clear_hints()
        for v in range(len(model.proto.variables)):
            if v<len(solver.response_proto.solution):
                model.add_hint(model.get_int_var_from_proto_index(v),solver.response_proto.solution[v])
    return None,records


def triangulate(m,boxes,cycle):
    # A chord between touching rectangles is a witness for a filled contact loop.
    # Share intervals across alternative triangulations.
    active={}
    def span(i,j):
        if j-i<=1:
            return 1
        if (i,j) in active:
            return active[i,j]
        var=active[i,j]=m.new_bool_var("filled")
        a,b=boxes[cycle[i]],boxes[cycle[j]]
        for dim in (0,1):
            for x,y in ((a,b),(b,a)):
                m.add(x[dim]<=y[dim+2]).only_enforce_if(var)
        for_jump=[]
        for mid in range(i+1,j):
            flag=m.new_bool_var("triangle")
            for_jump.append(flag)
            m.add_implication(flag,span(i,mid))
            m.add_implication(flag,span(mid,j))
        m.add(sum(for_jump)==var)
        return var
    m.add(span(0,len(cycle)-1)==1)
