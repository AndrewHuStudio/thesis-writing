"""Second pass on fixed separating directions, with a service-bank fallback."""
from itertools import combinations
from math import sqrt
from statistics import mean
import sys

import networkx as nx
from shapely import box, union_all
from experiments.layout02g_cases import ACCEPTANCE, SELECT, save, read, analyze, CLINIC
from experiments.layout02g_embed import solve, domain


def seams(m,rooms,g,hint,side):
    if not hint:
        # High load star: pack peers by projected frontage and order each bank.
        hub=max(g,key=g.degree.__getitem__)
        banks=[[],[]]
        spans=[0,0]
        for k in sorted(g[hub],key=lambda k:(-g.degree(k),k)):
            i=int(spans[0]>spans[1])
            r,h=rooms[k],rooms[hub]
            if banks[i]:
                m.add(rooms[banks[i][-1]].right<=r.x)
            m.add((r.top==h.y) if i else (r.y==h.top))
            banks[i].append(k)
            spans[i]+=1
        return []
    costs=[]
    for a,b in combinations(rooms,2):
        # Preserve the longer projected interface. Charge for short breaks, even
        # between rooms that should share a partition without an opening.
        x,y,w,h=hint[a]
        u,v,s,t=hint[b]
        directions=[(u-x-w,rooms[b].x-rooms[a].right),(x-u-s,rooms[a].x-rooms[b].right),
                    (v-y-h,rooms[b].y-rooms[a].top),(y-v-t,rooms[a].y-rooms[b].top)]
        gap,delta=max(directions,key=lambda item:item[0])
        m.add(delta>=0)
        if gap<=4 and sum(d>=0 for d,_ in directions)==1:
            costs.append(4*delta)
    return costs


def evaluate(d,record,prior,improved):
    boxes=record.get('boxes')
    if not boxes:
        return {}
    g=nx.Graph()
    g.add_nodes_from(d['types'])
    g.add_edges_from(d['edges'])
    polys={k:box(x,y,x+w,y+h) for k,(x,y,w,h) in boxes.items()}
    floor=union_all(list(polys.values()))
    s=analyze(polys,d['types'],g)
    losses=[]
    for k,v in s['rooms'].items():
        lo,mid,hi=prior.get(v['type'],{}).get('aspect',[1,1.45,2])
        losses.append(max(0,lo-v['aspect'],v['aspect']-hi))
    walls=[]
    for a,b in d['edges']:
        line=polys[a].boundary & polys[b].boundary
        assert line.length>=3
        f=.5
        if improved:
            k=next((k for k in (a,b) if d['types'][k] in CLINIC),a)
            ref=prior.get(d['types'][k],{}).get('corner') or [.2,.2,.2]
            ends=list(line.coords)
            near=min(range(2),key=lambda j:min((ends[j][0]-x)**2+(ends[j][1]-y)**2
                                              for x,y in polys[k].exterior.coords))
            f=min(.5,max(1.5,ref[1]*sqrt(polys[k].area))/line.length)
            if near:
                f=1-f
        walls.append(dict(a=a,b=b,segment=[list(line.interpolate(f*line.length+i).coords[0]) for i in (-1,1)]))
    w,h=floor.bounds[2:]
    for k in sorted({v for _,v in d['entries']}):
        ids=[i for i,v in d['entries'] if v==k]
        x,y,u,v=polys[k].bounds
        from shapely import LineString
        sides=[[(x,y),(x,v)],[(x,y),(u,y)],[(x,v),(u,v)],[(u,y),(u,v)]]
        wall=max((LineString(t) for t,ok in zip(sides,[x==0,y==0,v==h,u==w]) if ok),key=lambda l:l.length)
        for j,i in enumerate(ids):
            mid=wall.length*(j+.5)/len(ids)
            walls.append(dict(a=k,b=None,id=i,segment=[list(wall.interpolate(mid+z).coords[0]) for z in (-1,1)]))
    s.update(doors=walls,loss=mean(losses),perimeter=floor.length,
             area_error=mean(abs(p.area/d['areas'][k]-1) for k,p in polys.items()),
             clinical_outer=sum(v['exterior']>0 for v in s['rooms'].values() if v['type'] in CLINIC))
    # Used only for design selection. Report each component separately.
    s['cost']=s['loss']+1-s['fill']+5*s['enclosed']+.03*s['perimeter']/sqrt(floor.area)
    return s


def finish(root,split):
    prior=read(root/'stats.json')['train']['types']
    for i,part in SELECT.items():
        if part!=split:
            continue
        for p in sorted((root/i).glob('*/program.json')):
            dest=p.parent
            d=read(p)
            trials={}
            for name in ['B','C']:
                rec=read(dest/(name+'.json'))
                trials[name]=rec|dict(metrics=evaluate(d,rec,prior,name!='B'))
            for name in ['B','C']:
                hint=trials[name].get('boxes')
                if not hint and (name=='C' or len(d['types'])>35):
                    continue
                rec=solve(d,prior,True,hint,1,True)
                trials[name+'2']=rec|dict(metrics=evaluate(d,rec,prior,True))
            feasible={k:v['metrics']['cost'] for k,v in trials.items() if k!='B' and v['metrics']}
            winner=min(feasible,key=feasible.get) if feasible else None
            save(dest/'comparison.json',dict(winner=winner,trials=trials))
            print(i,dest.name,winner,[(k,round(v['metrics']['cost'],2)) for k,v in trials.items() if v['metrics']],flush=True)


if __name__=='__main__':
    finish(ACCEPTANCE/sys.argv[1],sys.argv[2])
