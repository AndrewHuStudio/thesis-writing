"""Reported routes start at recorded gates and stop on the public side of a counter."""
from itertools import combinations, pairwise
from statistics import mean

import networkx as nx
from shapely import LineString,box,union_all
from experiments.layout02hf_paths import Navigation,entries
from experiments.layout02d_use import waiting_test


def targets(p):
    public = {k for k,s in p.spaces.items() if s['type'] in ('entrance','vestibule','hall','corridor')}|p.hubs
    approaches = {r['entrance_type']:[] for r in p.edges if r['type']=='entrance'}
    for r in p.edges:
        if r['type']=='entrance':
            approaches[r['entrance_type']].append(r['target'])
    reception = {}
    for e in p.edges:
        if e['type']!='service':
            continue
        a,b = e['source'],e['target']
        if (a in public)!=(b in public):
            recipient,stop = (b,a) if a in public else (a,b)
            reception[recipient]=(stop,e['id'])
    central = max(sorted(p.hubs),key=lambda k:len(p.graph[k])*p.area[k])
    for r in p.edges:
        if r['type']=='entrance':
            yield 'entry',r['target'],central,central,None,public
    for goal,s in sorted(p.spaces.items()):
        if s['type'] in ('consultation','treatment','examination'):
            label = 'patient'
        elif s['type'] in ('registration','triage','pharmacy','pharmacy_counter'):
            label = 'public_service'
        else:
            continue
        entry = dict(inpatient_support='inpatient',pediatric='pediatric').get(s['scope'],'outpatient')
        stop,window = reception.get(goal,(goal,None))
        for start in approaches.get(entry,[]):
            yield label,start,goal,stop,window,public


def evaluate(p,rooms,plan,reference,old,excluded):
    gates = {}
    ports = {k:[] for k in rooms}
    service = {}
    for r in plan['relations']:
        a,b = r['source'],r['target']
        if r['kind']=='service':
            service[r['relation']] = r['witnesses']
        elif r['kind'] in ('entrance','access'):
            gates[a,b] = gates[b,a] = r['witnesses']
            for k in [a,b]:
                if k in ports:
                    ports[k].extend(r['witnesses'])
    nav = {k:Navigation(poly) for k,poly in rooms.items() if k in p.hubs or
           p.spaces[k]['type'] in ('vestibule','entrance','hall','corridor')}
    graph = p.graph.copy()
    graph.remove_edges_from([(r['source'],r['target']) for r in p.edges if r['id'] in excluded])
    traces = []
    for label,start,goal,end,window,domain in targets(p):
        view = graph.subgraph(domain|{end})
        route = nx.shortest_path(view,start,end) if nx.has_path(view,start,end) else []
        t = dict(kind=label,start=start,goal=goal,stop=end,window=window,route=route,
                 reason=None,verified=False,parts=[],length_m=None)
        traces.append(t)
        if not route or reference:
            t['reason'] = 'no public-only path' if not route else 'only observed points, no width'
            continue
        previous = gates.get((None,start),[])
        for i,k in enumerate(route):
            if i==len(route)-1 and window is None:
                break
            choices = []
            later = gates.get((k,route[i+1]),[]) if i+1<len(route) else service[window]
            for a in previous:
                for b in later:
                    if k in nav and (points:=nav[k].path(entries(a,k),entries(b,k))):
                        choices.append((LineString(points).length,a,b,points))
            if not choices:
                t['reason'] = 'blocked in '+k
                break
            length,a,b,points = min(choices,key=lambda x:x[0])
            previous = [b]
            t['parts'].append(dict(space_id=k,points_m=points,length_m=length,via=[a['relation'],b['relation']]))
        if not t['reason']:
            t.update(verified=True,length_m=sum(s['length_m'] for s in t['parts']))
    seating = {}
    for k,poly in rooms.items():
        s = p.spaces[k]
        if '候' not in s['name'] or k not in p.hubs:
            continue
        if reference or not ports[k] or not old['backbone'].get(k,{'continuous':True})['continuous']:
            seating[k] = dict(tested=False,reason='no complete portal evidence')
            continue
        # Check all original, outpatient and service paths. Also protect the service face.
        keep = [dict(**{**t,'kind':'patient'}) for t in old['scenarios']+traces if t['verified']]
        windows = [v for values in service.values() for v in values if k in (v['from_id'],v['to_id'])]
        samples = ports[k]+windows
        attempt = waiting_test(k,poly,dict(circulation=keep,openings=samples))
        trial = attempt['seats']
        free = poly-union_all([box(*s) for s in trial])
        after = Navigation(free)
        failed = [[a['relation'],b['relation']] for a,b in combinations(samples,2)
                  if not after.path(entries(a,k),entries(b,k))]
        seating[k] = dict(tested=True,trial=trial,accepted=[] if failed else trial,blocked=failed,
                          pairs=len(samples)*(len(samples)-1)//2,service_faces=len(windows))
    return dict(scenarios=traces,waiting=seating,backbone=old['backbone'],
                confirmed_staff=None,confirmed_patient=None,clean_soiled=None,outside=None)


def summarize(traces):
    out = {}
    for label in ['entry','patient','public_service']:
        group = [t for t in traces if t['kind']==label]
        lengths = [q['length_m'] for q in group if q['verified']]
        out[label+'_n'] = len(lengths)
        out[label+'_total'] = len(group)
        out[label+'_m'] = mean(lengths) if lengths else None
    return out
