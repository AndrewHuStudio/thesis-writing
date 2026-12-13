"""Post-study door-only intervention. Keep primary scores unchanged."""
from copy import deepcopy
from itertools import product
import sys

from shapely import LineString, box
from experiments.layout02g_verify import ACCEPTANCE, read, save, inspect, geometry, space_test
from experiments.layout02g_cases import SELECT
from tools.layout_geometry.routes import visible_path


def proposals(wall,current):
    base=LineString(current)
    yield current
    if wall.geom_type!='LineString':
        return
    for t in (1.5,wall.length-1.5,wall.length/2):
        seg=[list(wall.interpolate(t+i).coords[0]) for i in (-1,1)]
        if not LineString(seg).equals(base):
            yield seg


def shift(d,rec):
    out=deepcopy(rec)
    p=geometry(out)
    baseline=inspect(d,out)
    changes={}
    doors=out['metrics']['doors']
    for k,val in baseline['blocks'].items():
        if val:
            continue
        keys=[i for i,r in enumerate(doors) if k in (r['a'],r['b'])]
        choices=[]
        for i in keys:
            r=doors[i]
            if r['b'] is None:
                choices.append([r['segment']])
                continue
            wall=p[r['a']].boundary & p[r['b']].boundary
            choices.append(list(proposals(wall,r['segment'])))
        best=None
        before=inspect(d,out)
        for option in product(*choices):
            lines=[LineString(v) for v in option]
            block=space_test(p[k],lines)
            if not block:
                continue
            free=p[k]-box(*block)
            nodes=[v.centroid.coords[0] for v in lines]
            if any(not visible_path(free,nodes[0],q) for q in nodes[1:]):
                continue
            trial=deepcopy(out)
            move=0
            for i,v,line in zip(keys,option,lines):
                move+=line.centroid.distance(LineString(doors[i]['segment']).centroid)
                trial['metrics']['doors'][i]['segment']=v
            if best and move>=best[0]:
                continue
            # Changing a shared opening must not displace a neighbour's witness.
            after=inspect(d,trial)
            if any(b and not after['blocks'][j] for j,b in before['blocks'].items()):
                continue
            best=move,option
        if best:
            changes[k]=best[0]
            for i,seg in zip(keys,best[1]):
                doors[i]['segment']=seg
    return dict(before=baseline,after=inspect(d,out),changes=changes,plan=out)


def run(root):
    for i in SELECT:
        path=root/i/'full'
        comp=read(path/'comparison.json')
        if not comp['winner']:
            continue
        data=read(path/'program.json')
        rec=shift(data,comp['trials'][comp['winner']])
        save(path/'doors.json',rec)
        if rec['after']['fit']<rec['after']['tested']:
            from experiments.layout02g_embed import solve
            from experiments.layout02g_repair import evaluate
            prior=read(root/'stats.json')['train']['types']
            plan=solve(data,prior,True,rec['plan']['boxes'],1,True,True)
            if 'boxes' in plan:
                plan['metrics']=evaluate(data,plan,prior,True)
                save(path/'resize.json',shift(data,plan))
            else:
                save(path/'resize.json',plan)
        print(i,rec['changes'],rec['before']['fit'],rec['after']['fit'])


if __name__=='__main__':
    run(ACCEPTANCE/sys.argv[1])
