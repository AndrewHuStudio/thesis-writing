"""Derive interfaces and eligible organisation families before generating any plan."""
from collections import Counter
from itertools import pairwise
from math import sqrt

import networkx as nx
from ortools.sat.python import cp_model
from shapely import box, get_parts, union_all
from shapely.affinity import affine_transform
from shapely.geometry import shape

from experiments.layout02f import Program
from tools.layout_embedding import formal_graph
from tools.layout_generation import mm_polygon

SEED = 2029


def partition(weights, capacities):
    """Whole groups in two connected regions. Capacity excludes cores, but not future corridors."""
    model = cp_model.CpModel()
    west = [model.new_bool_var(k) for k in weights]
    a, b = capacities
    total = sum(weights.values())
    load = sum(x*w for x, w in zip(west, weights.values()))
    model.add(load <= a)
    model.add(total-load <= b)
    model.add(sum(west) >= 1)
    model.add(sum(west) < len(west))
    delta = model.new_int_var(0, total*(a+b), 'imbalance')
    model.add_abs_equality(delta, load*(a+b)-a*total)
    model.minimize(delta)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = SEED
    status = solver.solve(model)
    out = dict(status=solver.status_name(status), capacity_dm2=capacities, demand_dm2=weights)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        out['assignment'] = {k:int(not solver.value(v)) for k,v in zip(weights,west)}
        out['loads_dm2'] = [solver.value(load),total-solver.value(load)]
    return out


def analyse(inp, mask):
    topo = inp['spatial_topology']
    graph = formal_graph(topo)
    kinds = {s['id']:s['semantics']['type'] for s in topo['instances']}
    area = {r['id']:r['unit_net_m2']['value'] or 0 for r in inp['design_brief']['rooms']}
    targets = {s['id']:area.get(s['room_id'],0) for s in topo['instances']}
    anchors = {v['id']:v['point'] for v in inp['site']['entrance_anchors']}
    spine = {k for k in kinds if kinds[k]=='corridor'}
    feeds = set.union(*(set(graph[k]) for k in anchors))
    flows = {r['id']:r['kind'] for r in topo['circulation']}
    use = {k:Counter() for k in graph}
    for r in topo['instance_plan']['circulation']:
        for k in r['route']:
            use[k][flows[r['flow_id']]] += 1
    # Merge equal-interface, equal-type siblings only if they share a formal group.
    ids = {s['id']:s['group_id'] for s in topo['instances']}
    buckets = {}
    for cc in nx.connected_components(graph.subgraph(set(graph)-spine-set(anchors))):
        ports = tuple(sorted(set(nx.node_boundary(graph,cc)) & spine))
        key = ports,tuple(sorted({ids[k] for k in cc})),tuple(sorted(kinds[k] for k in cc))
        buckets.setdefault(key,[]).extend(cc)
    shell,floor,court = (shape(mask[k]) for k in ('shell','floor','court'))
    cores = union_all([shape(v) for v in mask['cores']])
    land = union_all([mm_polygon(v['polygon']) for v in inp['site']['buildable_areas']])
    inside = land.covers(affine_transform(shell,mask['to_site_mm']))
    holes = sorted(get_parts(court),key=lambda g:g.centroid.x) if not court.is_empty else []
    slants = [list((u,v)) for u,v in pairwise(shell.exterior.coords) if u[0]!=v[0] and u[1]!=v[1]]
    groups = []
    for (ports,_,_),members in sorted(buckets.items()):
        load = sum((use[k] for k in sorted(members)),Counter())
        span = sqrt(max(targets[k] for k in members))
        edge = 'interior'
        if holes and load['patient'] and (len(ports)>1 or len(members)>1) and court.length>span*1000:
            edge = 'court'
        elif len(ports)==1 and (ports[0] in feeds or load['patient']) and shell.length>span*1000:
            edge = 'facade'
        groups.append(dict(ids=sorted(members),ports=ports,visits=load,target_m2=sum(targets[k] for k in members),
                           priority=len(ports)>1 or len(members)>1,edge_preference=edge))
    paired = len(feeds)==2 and feeds<=spine and any(use[k]['staff'] for k in feeds)
    p = Program(inp) if paired else None
    through = {} if not p else {g.branch:sorted([g.gate,*sum(g.bundles,[])]) for g in p.groups}
    split = None
    if len(through)>=2 and (len(holes)>=2 or not cores.is_empty):
        if not holes:
            floor = affine_transform(floor,mask['to_site_mm'])
            cores = affine_transform(cores,mask['to_site_mm'])
        x,y,u,v = floor.bounds
        mid = ((holes[0].bounds[2]+holes[-1].bounds[0])/2 if len(holes)>=2 else cores.centroid.x)
        regions = [floor & box(x,y,mid,v),floor & box(mid,y,u,v)]
        split = partition({k:round(sum(targets[i] for i in members)*100) for k,members in through.items()},
                          [int(max(g.area for g in get_parts(poly))/10000) for poly in regions])
        split['cut_mm'] = mid
    has_banks = bool(split and split.get('assignment') and len(through)==2 and not holes)
    shared = len(feeds)==1 and bool(holes) and any(len(g['ports'])>=2 for g in groups)
    # Screening expresses actual implementation limits. No implicit fallback that merges hubs.
    rules = {
        'street': (False,'shared spine would conflate required interfaces' if len(spine)>1 else 'no adapter'),
        'dual': (has_banks,'two through groups and opposed core spans required'),
        'court': (shared,'requires court, common approach and shared clinical interfaces'),
        'wings': (has_banks,'requires two independent core-side slots for construction'),
        'mixed': (shared or has_banks,'requires compatible end bays or turning banks')}
    eligible = [k for k,(ok,_) in rules.items() if ok and inside and sum(targets.values())<=floor.area/1e6]
    return dict(interfaces={k:dict(visits=use[k],neighbors=sorted(graph[k])) for k in sorted(spine)},
                entrances={k:dict(point=v,visits=use[k],feeds=sorted(graph[k]),
                                  second_hop=sorted(nx.single_source_shortest_path_length(graph,k,2)))
                           for k,v in anchors.items()},groups=groups,through=through,partition=split,
                mask=dict(floor_m2=floor.area/1e6,core_m2=cores.area/1e6,court_m2=court.area/1e6,
                          slants=slants,courts=len(holes),inside=inside,target_m2=sum(targets.values())),
                eligible=eligible,excluded={k:('site or area' if ok else why)
                                            for k,(ok,why) in rules.items() if k not in eligible},
                partition_only=bool(split and holes),paired=paired)
