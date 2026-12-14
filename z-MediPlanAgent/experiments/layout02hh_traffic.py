"""Interface evidence before routing. No service edge or contact-only shortcut in the walk graph."""
from itertools import combinations
import networkx as nx
from shapely import LineString,box,union_all
from experiments.layout02hf_paths import Navigation,entries
from experiments.layout02d_use import waiting_test
from experiments.layout02hh_evidence import service_end


def scenarios(p,graph):
    entrances={r['entrance_type']:r['target'] for r in p.edges if r['type']=='entrance'}
    # Only a local transfer from each wall to the next linked public node, including staff doors.
    for e in p.edges:
        if e['type']=='entrance':
            start=e['target']
            choices=p.sort(set(graph[start]) & p.hubs)
            dest=choices[0] if choices else None
            yield 'entry',start,dest,dest,None
    for k,s in sorted(p.spaces.items()):
        family='emergency_entrance' if s['scope']=='emergency' else 'main_entrance'
        if s['type'] in ('consultation','treatment','examination'):
            yield 'patient',entrances[family],k,k,None
        if s['type'] in ('registration','triage','pharmacy','pharmacy_counter'):
            windows=[e for e in p.edges if e['type']=='service' and k in (e['source'],e['target'])]
            if not windows:
                yield 'public_service',entrances[family],k,k,None
            for e in windows:
                yield 'public_service',entrances[family],k,service_end(p,e),e['id']


def walk(p,plan,rooms,prior,reference):
    graph=nx.Graph()
    graph.add_nodes_from(p.spaces)
    portals={}
    windows={}
    for e in plan['relations']:
        a,b=e['source'],e['target']
        if e['kind']=='service':
            windows[e['relation']]=e['witnesses']
        elif e['kind']=='entrance':
            portals[None,b]=e['witnesses']
        elif e['evidence'] in ('located','open continuity'):
            graph.add_edge(a,b)
            portals[a,b]=portals[b,a]=e['witnesses']
    nav={k:Navigation(rooms[k]) for k in p.relays if k in rooms}
    paths=[]
    for typ,s,k,t,window in scenarios(p,graph):
        domain=graph.subgraph(p.hubs|{s,t})
        path=nx.shortest_path(domain,s,t) if t and nx.has_path(domain,s,t) else []
        rec=dict(kind=typ,start=s,goal=k,stop=t,window=window,route=path,parts=[],
                 verified=False,reason=None,length_m=None)
        paths.append(rec)
        if not path or reference:
            rec['reason']='no evidenced public path' if not path else 'point evidence only'
            continue
        prev=portals[None,s]
        for i,node in enumerate(path):
            if i==len(path)-1 and not window:
                break
            after=portals[node,path[i+1]] if i<len(path)-1 else windows[window]
            options=[]
            for a in prev:
                for b in after:
                    if node in nav and (q:=nav[node].path(entries(a,node),entries(b,node))):
                        options.append((LineString(q).length,a,b,q))
            if not options:
                rec['reason']='blocked in '+node
                break
            length,a,b,q=min(options,key=lambda z:z[0])
            rec['parts'].append(dict(space_id=node,via=[a['relation'],b['relation']],points_m=q,length_m=length))
            prev=[b]
        if not rec['reason'] and rec['parts']:
            rec.update(verified=True,length_m=sum(v['length_m'] for v in rec['parts']))
    wait={}
    protected=[dict(**(t|{'kind':'patient'})) for t in paths+prior['scenarios'] if t['verified']]
    for k in rooms:
        if k not in p.hubs or '候' not in p.spaces[k]['name']:
            continue
        if reference or not prior['backbone'].get(k,{}).get('continuous'):
            wait[k]=dict(tested=False,reason='incomplete interface or continuity')
            continue
        items=[w for e in plan['relations'] if k in [e['source'],e['target']] for w in e['witnesses']]
        seats=waiting_test(k,rooms[k],dict(circulation=protected,openings=items))['seats']
        nav_after=Navigation(rooms[k]-union_all([box(*s) for s in seats]))
        breaks=[[a['relation'],b['relation']] for a,b in combinations(items,2)
                if not nav_after.path(entries(a,k),entries(b,k))]
        wait[k]=dict(tested=True,trial=seats,accepted=[] if breaks else seats,blocked=breaks,
                     pairs=len(items)*(len(items)-1)//2)
    return dict(scenarios=paths,backbone=prior['backbone'],waiting=wait,
                confirmed_staff=None,confirmed_patient=None,clean_soiled=None,outside=None)
