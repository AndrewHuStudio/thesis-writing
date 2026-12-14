"""Interface evidence before routing. No service edge or contact-only shortcut in the walk graph."""
from itertools import combinations
import networkx as nx
from shapely import LineString,box,union_all
from experiments.layout02hf_paths import Navigation,entries
from experiments.layout02d_use import waiting_test
from experiments.layout02hh_evidence import service_end


from experiments.layout02hf_paths import inset


def scenarios(p,graph):
    gates=[r for r in p.edges if r['type']=='entrance']
    for row in gates:
        choices=p.sort(set(graph[row['target']]) & p.hubs)
        goal=choices[0] if choices else None
        yield 'entry',row,goal,goal,None
    for k,s in sorted(p.spaces.items()):
        windows=[e for e in p.edges if e['type']=='service' and k in (e['source'],e['target'])
                 and k!=service_end(p,e)]
        if s['type'] in ('consultation','treatment','examination'):
            kind='patient'
        elif windows or s['type'] in ('registration','triage','pharmacy','pharmacy_counter'):
            kind='public_service'
        else:
            continue
        family=s['scope'].split('_')[0]
        choices=[e for e in gates if e['entrance_type']==family]
        if not choices:
            choices=[e for e in gates if e['entrance_type']=='outpatient']
        for entry in choices:
            for win in windows or [None]:
                yield kind,entry,k,service_end(p,win) if win else k,win['id'] if win else None


def walk(p,plan,rooms,reference):
    prior=dict(backbone={},scenarios=[])
    for k,s in p.spaces.items():
        if k not in rooms or s['type'] not in ('entrance','hall','corridor','vestibule') and k not in p.hubs:
            continue
        nav=Navigation(rooms[k])
        checks=[]
        for r in plan['relations']:
            if r['kind']=='service' or k not in [r['source'],r['target']]:
                continue
            checks.extend([dict(id=r['relation'],component=nav.component(inset(rooms[k],entries(w,k))))
                           for w in r['witnesses']] or [dict(id=r['relation'],component=None)])
        groups={t['component'] for t in checks}
        prior['backbone'][k]=dict(checks=checks,continuous=None if reference else
                                  len(groups)==1 and None not in groups)
    graph=nx.Graph()
    graph.add_nodes_from(p.spaces)
    portals={}
    windows={}
    for e in plan['relations']:
        a,b=e['source'],e['target']
        if e['kind']=='service':
            windows[e['relation']]=e['witnesses']
        elif e['kind']=='entrance':
            portals[None,e['relation']]=e['witnesses']
        elif e['evidence'] in ('located','open continuity'):
            graph.add_edge(a,b)
            portals[a,b]=portals[b,a]=e['witnesses']
    nav={k:Navigation(rooms[k]) for k in p.relays if k in rooms}
    paths=[]
    for typ,gate,k,t,window in scenarios(p,graph):
        s=gate["target"]
        domain=graph.subgraph(p.hubs|{s,t})
        path=nx.shortest_path(domain,s,t) if t and nx.has_path(domain,s,t) else []
        rec=dict(kind=typ,gate=gate["id"],start=s,goal=k,stop=t,window=window,route=path,parts=[],
                 verified=False,reason=None,length_m=None)
        paths.append(rec)
        if not path or reference:
            rec['reason']='no evidenced public path' if not path else 'point evidence only'
            continue
        prev=portals[None,gate["id"]]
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
    for k in sorted(rooms):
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
