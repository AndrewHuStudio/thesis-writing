"""Dimensionless inversion. Same envelope, contact and area rules in B and C."""
from collections import Counter
from math import sqrt, ceil
import sys

import networkx as nx
from ortools.sat.python import cp_model
from tools.layout_embedding import create_room, contact_options, objective, bounding_perimeter
from experiments.layout02g_cases import ACCEPTANCE, read, save, SELECT


def domain(area, kind, prior, improved):
    ratio = 24 if kind=='corridor' else 6 if kind=='hall' else 3
    lo,mid,hi = prior.get(kind,{}).get('aspect',[1,1.45,2])
    sizes=[]
    for w in range(3,ceil(sqrt(area*ratio*1.06))+1):
        h=round(area/w)
        if h<3 or max(w,h)>ratio*min(w,h) or abs(w*h/area-1)>.06:
            continue
        ar=max(w,h)/min(w,h)
        deviation=max(0,lo-ar,ar-hi)
        cost=round(100*abs(w*h/area-1))
        if improved:
            cost+=round(12*deviation+2*abs(ar-mid))
        sizes.append((w,h,cost))
    return sizes


def solve(data, prior, improved=False, hint=None, limit=2, refine=False, reserve=False):
    graph=nx.Graph()
    types=data['types']
    graph.add_nodes_from(types)
    graph.add_edges_from(data['edges'])
    m=cp_model.CpModel()
    side=ceil(2.6*sqrt(sum(data['areas'].values())))
    rooms, xs, ys={},[],[]
    info={}
    record=dict(side=side,limit=limit,seed=2026,workers=1,method='C' if improved else 'B')
    for k,t in types.items():
        sizes=domain(data['areas'][k],t,prior,improved)
        if reserve and t in ('consultation','treatment','examination') and graph.degree(k)>1:
            sizes=[s for s in sizes if min(s[:2])>=.45*sqrt(s[0]*s[1])+2.5]
        if not sizes:
            return record|dict(status='empty_domain',key=k)
        info[k]=dict(semantics=dict(type=t),group_id=data['scopes'][k])
        r=rooms[k]=create_room(m,k,sizes,side,side)
        xs.append(m.new_interval_var(r.x,r.width,r.right,k))
        ys.append(m.new_interval_var(r.y,r.height,r.top,k))
        if hint:
            for var,value in zip((r.x,r.y,r.width,r.height),hint[k]):
                m.add_hint(var,value)
    m.add_no_overlap_2d(xs,ys)
    for a,b in graph.edges:
        m.add_exactly_one(contact_options(m,rooms[a],rooms[b],3,a+b))
    # Reserve a free outer face for each entrance target. Repeated ports share a face.
    east=m.new_int_var(1,side,'east')
    north=m.new_int_var(1,side,'north')
    for attr,extreme in [('x',0),('y',0)]:
        m.add_min_equality(extreme,[getattr(r,attr) for r in rooms.values()])
    m.add_max_equality(east,[r.right for r in rooms.values()])
    m.add_max_equality(north,[r.top for r in rooms.values()])
    for k,n in Counter(k for _,k in data['entries']).items():
        r=rooms[k]
        faces=[]
        for a,b,span in [(r.x,0,r.height),(r.y,0,r.width),(r.top,north,r.width),(r.right,east,r.height)]:
            flag=m.new_bool_var('edge')
            faces.append(flag)
            m.add(a==b).only_enforce_if(flag)
            m.add(span>=3*n).only_enforce_if(flag)
        m.add_exactly_one(faces)
    if not improved:
        objective(m,rooms,info,[],side,side,'compact')
    else:
        # Geometric service radius and compactness of same-use rooms around each distributor.
        costs=[4*(east+north),2*sum(r.penalty for r in rooms.values())]
        for k,t in types.items():
            if t not in ('hall','corridor'):
                continue
            for kind in sorted({types[j] for j in graph[k]}-{'hall','corridor'}):
                peers=[rooms[j] for j in graph[k] if types[j]==kind]
                if len(peers)>1:
                    costs.append(bounding_perimeter(m,peers,side,side,k+kind))
        if refine:
            from experiments.layout02g_repair import seams
            costs.extend(seams(m,rooms,graph,hint,side))
        m.minimize(sum(costs))
    s=cp_model.CpSolver()
    s.parameters.random_seed=2026
    s.parameters.num_search_workers=1
    s.parameters.max_deterministic_time=limit
    s.parameters.cp_model_presolve=refine
    s.parameters.linearization_level=0
    status=s.solve(m)
    record.update(status=s.status_name(status),seconds=s.wall_time,branches=s.num_branches,
                  bound=s.best_objective_bound,deterministic=s.response_proto.deterministic_time)
    if status in (cp_model.OPTIMAL,cp_model.FEASIBLE):
        record.update(boxes={k:[s.value(v) for v in (r.x,r.y,r.width,r.height)] for k,r in rooms.items()},
                      objective=s.objective_value)
    return record


def local(data):
    graph=nx.Graph(data['edges'])
    hub=max((i for i in graph if data['types'][i] in ('corridor','hall')),
            key=lambda k:(sum(data['types'][j] in ('consultation','examination','treatment','imaging')
                              for j in graph[k]),graph.degree(k),k))
    keys={hub,*graph[hub]}
    d={k:{i:v for i,v in data[k].items() if i in keys} for k in ('types','areas','scopes')}
    return dict(**d,hub=hub,entries=[e for e in data['entries'] if e[1] in keys],
                edges=[e for e in data['edges'] if set(e)<=keys],
                boundary=[e for e in data['edges'] if len(set(e)&keys)==1])


def run(root,split):
    prior=read(root/'stats.json')['train']['types']
    for i,part in SELECT.items():
        if part!=split:
            continue
        folder=root/i
        data=read(folder/'input.json')
        tasks=[('full',data)]
        if len(data['types'])>35:
            tasks.append(('local',local(data)))
        for name,d in tasks:
            dest=folder/name
            dest.mkdir()
            save(dest/'program.json',d)
            hint=None
            for arm in 'BC':
                result=solve(d,prior,arm=='C',hint,2 if len(d['types'])<40 else 1)
                save(dest/(arm+'.json'),result)
                hint=result.get('boxes')
                print(i,name,arm,result['status'],round(result.get('seconds',0),2),flush=True)


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1],sys.argv[2])
