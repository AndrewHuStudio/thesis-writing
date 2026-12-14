"""Derived indoor diagnostics only. No routing through cores or assumed staff entrances."""
from itertools import pairwise,combinations
from math import dist
from statistics import mean
import networkx as nx
from shapely import LineString, Point, Polygon, box, union_all, get_parts, constrained_delaunay_triangles

from experiments.layout02hf_portals import approach
from experiments.layout02d_use import waiting_test


def entries(row,k):
    if row.get('purpose')=='point_only':
        return row['side_trials_m'].get(k)
    return row['segment_m']


def inset(poly,seg):
    return approach(poly,seg,.611) if seg else None


class Navigation:
    """One safe triangulation of the occupied-clear region, reused across portal pairs."""
    def __init__(self,poly):
        self.poly = poly
        # Offset such that even the chords at reflex corners leave a 0.6 m radius.
        self.regions = list(get_parts(poly.buffer(-.610,quad_segs=5)))
        self.graph = None
        self.cache = {}

    def component(self,q):
        if q:
            for i,p in enumerate(self.regions):
                if p.covers(Point(q)):
                    return i
        return None

    def prepare(self):
        self.graph = nx.Graph()
        self.triangles = []
        edges = {}
        for region in self.regions:
            for t in get_parts(constrained_delaunay_triangles(region)):
                n = len(self.triangles)
                self.triangles.append(t)
                self.graph.add_node(n)
                for a,b in pairwise(t.exterior.coords):
                    edge = tuple(sorted([a,b]))
                    if edge in edges:
                        j = edges[edge]
                        self.graph.add_edge(n,j,mid=((a[0]+b[0])/2,(a[1]+b[1])/2),
                                            weight=t.centroid.distance(self.triangles[j].centroid))
                    edges[edge] = n

    def path(self,first,last):
        a,b = inset(self.poly,first),inset(self.poly,last)
        reg = self.component(a)
        if reg is None or reg!=self.component(b):
            return None
        if (a,b) in self.cache:
            return self.cache[a,b]
        surface = self.regions[reg]
        result = [a]
        if not surface.covers(LineString([a,b])):
            if self.graph is None:
                self.prepare()
            u,v = [next(i for i,g in enumerate(self.triangles) if g.covers(Point(q))) for q in (a,b)]
            chain = nx.shortest_path(self.graph,u,v,weight='weight')
            mids = [self.graph[i][j]['mid'] for i,j in pairwise(chain)]
            for target in [*mids,b]:
                if not surface.covers(LineString([result[-1],target])):
                    result.append(prev)
                prev = target
        result.append(b)
        line = LineString(result)
        if not self.poly.covers(line) or self.poly.boundary.distance(line)<.60-1e-6:
            return None
        pts = [tuple(LineString(first).centroid.coords[0]),*result,tuple(LineString(last).centroid.coords[0])]
        self.cache[a,b] = pts
        return pts


def scenarios(p):
    hub = p.roles['centre']
    start, = p.roles['entrance_peers'][hub]
    scenarios = []
    for k,row in sorted(p.spaces.items()):
        kind = row['type']
        if kind in ('consultation','treatment','examination'):
            label = 'patient'
        elif kind in ('registration','triage','pharmacy_counter','pharmacy'):
            label = 'public_service'
        else:
            continue
        # Public-service trips to a recorded counter stop on the user's side.
        counter = next((e for e in p.edges if e['type']=='service' and e['target']==k),None)
        end = counter['source'] if counter else k
        allowed = {j for j,v in p.spaces.items() if v['type'] in ('entrance','vestibule','hall','corridor')}
        graph = p.graph.subgraph(allowed|{end})
        route = nx.shortest_path(graph,start,end) if nx.has_path(graph,start,end) else []
        scenarios.append(dict(kind=label,goal=k,route=route,counter=counter['id'] if counter else None,
                              source='derived public approach from largest hall entrance'))
    return scenarios


def evaluate_paths(p,rooms,plan,reference=False):
    adjacency = {}
    portals = {k:[] for k in rooms}
    services = {}
    for r in plan['relations']:
        a,b = r['source'],r['target']
        if r['kind']=='service':
            services[r['relation']] = r['witnesses']
            continue
        if r['kind'] not in ('access','entrance'):
            continue
        adjacency[a,b] = adjacency[b,a] = r['witnesses']
        for k in (a,b):
            if k in rooms:
                portals[k].extend(r['witnesses'])
    transit = {k for k,v in p.spaces.items() if v['type'] in ('entrance','hall','corridor','vestibule')}
    nav = {k:Navigation(rooms[k]) for k in transit if k in rooms}
    def test(k,navigator):
        indices = [navigator.component(inset(navigator.poly,entries(w,k))) for w in portals[k]]
        return dict(portals=len(indices),unreachable=indices.count(None),
                    continuous=bool(indices) and None not in indices and len(set(indices))==1,
                    components=len(navigator.regions))
    coverage = {k:test(k,g) for k,g in nav.items()}
    traces = []
    for scenario in scenarios(p):
        route = scenario['route']
        trips = []
        why = None
        if not route:
            why = 'no public-only topology path'
        elif reference:
            why = 'source does not supply continuous portal geometry or door widths'
        else:
            previous = None
            for i,key in enumerate(route):
                if i==len(route)-1 and not scenario['counter']:
                    break
                first = adjacency.get((None,key),[]) if not i else [previous]
                last = (adjacency.get((key,route[i+1]),[]) if i<len(route)-1
                        else services.get(scenario['counter'],[]))
                candidates = []
                for a in first:
                    for b in last:
                        if key in nav and (path:=nav[key].path(entries(a,key),entries(b,key))):
                            candidates.append((LineString(path).length,a,b,path))
                if not candidates:
                    why = 'no verified transition in '+key
                    break
                length,a,previous,points = min(candidates,key=lambda t:t[0])
                trips.append(dict(space_id=key,points_m=points,length_m=length,
                                  via=[a['relation'],previous['relation']]))
        traces.append(dict(**scenario,verified=not why,reason=why,parts=trips,
                           length_m=None if why else sum(q['length_m'] for q in trips)))
    seating = {}
    for k,poly in rooms.items():
        if not (p.spaces[k]['type']=='hall' and '候' in p.spaces[k]['name']):
            continue
        if reference or not coverage[k]['continuous']:
            seating[k] = dict(tested=False,reason='insufficient continuous openings')
            continue
        audit = dict(circulation=traces,openings=portals[k])
        attempt = waiting_test(k,poly,audit)
        seats = attempt['seats']
        free = poly-union_all([box(*s) for s in seats])
        after = Navigation(free)
        blocked = []
        for a,b in combinations(portals[k],2):
            if not after.path(entries(a,k),entries(b,k)):
                blocked.append([a['relation'],b['relation']])
        seating[k] = dict(tested=True,trial=seats,blocked=blocked,accepted=seats if not blocked else [],
                          pairs=len(portals[k])*(len(portals[k])-1)//2)
    return dict(scenarios=traces,backbone=coverage,waiting=seating,
                confirmed_staff=None,confirmed_patient=None,clean_soiled=None,outside=None)
