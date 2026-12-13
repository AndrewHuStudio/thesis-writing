"""Outcomes not used to tune the search: own-source discrepancy and older plans."""
from statistics import mean,median
from math import log
import sys
import networkx as nx
from experiments.layout02g_cases import ACCEPTANCE, SELECT, analyze, read, save, shape, CLINIC
from experiments.layout02f_run import F
from experiments.layout02g_verify import inspect


def compare(root):
    cases=read(root/'cases.json')
    old=[]
    for path in sorted(F.glob('*/control/*/archive'))+sorted(F.glob('*/pilot/*/2026')):
        if not (path/'floor_layout.json').exists():
            continue
        plan=read(path/'floor_layout.json')
        types={s['id']:s['type'] for s in read(path/'audit.json')['spaces']}
        graph=nx.Graph()
        graph.add_nodes_from(types)
        graph.add_edges_from((s['from_id'],s['to_id']) for s in plan['openings'] if s['to_id'])
        s=analyze({r['id']:shape(r) for r in plan['spaces']},types,graph)
        old.append(dict(path=path.relative_to(F).as_posix(),**s))
    save(root/'history_metrics.json',old)
    rows=[]
    for i in SELECT:
        p=root/i/'full'
        comp=read(p/'comparison.json')
        if not comp['winner']:
            continue
        d=read(p/'program.json')
        case=cases[i]
        for k,t in [('B',comp['trials']['B']),('long',read(p/'long.json')),
                    ('C',comp['trials'][comp['winner']])]:
            if not t['metrics']:
                continue
            m=t['metrics']
            rooms=m['rooms']
            row=dict(sample=i,split=SELECT[i],method=k)
            for key in ('aspect','fill','solidity','compact','hall','corridor'):
                row[key]=abs(m[key]-case[key])
            for name,keys in [('all',list(rooms)),('clinical',[j for j in rooms if d['types'][j] in CLINIC])]:
                row[name]=mean(abs(log(rooms[j]['aspect']/case['rooms'][j]['aspect'])) for j in keys)
            rows.append(row)
        for name in ('doors','resize'):
            f=p/(name+'.json')
            if f.exists():
                w=read(f)
                assert inspect(d,w['plan'])==w['after']
    save(root/'paired.json',rows)
    for part in ('dev','hold','all'):
        for method in ['B','long','C']:
            chosen=[v for v in rows if v['method']==method and v['sample']!='57'
                    and (part=='all' or v['split']==part)]
            print(part,method,len(chosen),*[round(mean(t[k] for t in chosen),4)
                for k in ('all','clinical','aspect','fill','solidity','hall','corridor')])
    for n in [23,63,154]:
        rr=[r for r in old if r['n']==n and 'pilot' in r['path']]
        print(n,len(rr),*[round(median(r[k] for r in rr),4)
              for k in ('aspect','fill','hall','corridor','cycles','junctions','maximum')])
    for v in rows:
        if v['method']!='long':
            print(v['sample'],v['method'],round(v['all'],3),round(v['clinical'],3))


if __name__=='__main__':
    compare(ACCEPTANCE/sys.argv[1])
