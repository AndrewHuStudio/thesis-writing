"""Port-aware decomposition: real occupied cells, independent region witnesses, and conflict recombination.
A conditional region failure is not a global infeasibility certificate. Final admission uses the original full graph and constraints.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from itertools import combinations
from .coordination_graph import coordinate
from .floor_concept import owner
from .traffic import OPENINGS
from .skeleton_seed import overlap


def region_contract(g, units, *, merge_shared_receivers=True):
    """Connected clinical subgraphs allocated by their actual macro receiver IDs.
    No geographic slot, historical coordinate, or prescribed room orientation.
    """
    import networkx as nx
    first={k for k,v in g['nodes'].items() if v['group'] in ('public','back')}
    # Entrance-bearing local units are included in the macro witness, retaining their members.
    first |= {owner(g,e['a']) for e in g['relations'] if e['type']=='interface'}
    remaining=set(units)-first
    ng=nx.Graph();ng.add_nodes_from(remaining)
    exits=defaultdict(set);ports=defaultdict(list)
    for e in g['relations']:
        if e['level']!='must' or e['type'] not in OPENINGS|{'wall'}:continue
        a,b=owner(g,e['a']),owner(g,e['b'])
        if a in remaining and b in remaining and a!=b:ng.add_edge(a,b)
        for x,y in ((a,b),(b,a)):
            if x in remaining and y in first:
                exits[x].add(y);ports[x].append(dict(id=e['id'],receiver=y,kind=e['type'],width=e.get('width',1.1)))
    buckets=defaultdict(set)
    for group in nx.connected_components(ng):
        receivers=tuple(sorted(set().union(*(exits[k] for k in group))))
        # Keep distinct clinical components independent when multiple receivers are shared.
        key=(receivers, min(group)) if len(receivers)!=1 or not merge_shared_receivers else (receivers,'')
        buckets[key].update(group)
    regions=[]
    for i,(key,groups) in enumerate(sorted(buckets.items())):
        ids=sorted(groups);receivers=key[0]
        regions.append(dict(id=f'region/{i+1}',units=ids,receivers=list(receivers),members=sorted(k for u in ids for k in units[u]),
                            ports=[p for u in ids for p in ports[u]]))
    assert set().union(*(set(r['units']) for r in regions),set())==remaining
    return dict(version='partitioned-cells/1',skeleton=sorted(first),regions=regions,
                semantics='connected required clinical contacts; capacity and occupied-cell witness tested against the same-run skeleton')


def collisions(rows, units):
    errors=[]
    for (i,a),(j,b) in combinations(enumerate(rows),2):
        aa={k:v for k,v in a.get('boxes',{}).items() if k in units[i]}
        bb={k:v for k,v in b.get('boxes',{}).items() if k in units[j]}
        hits=[(k,l) for k,x in aa.items() for l,y in bb.items() if overlap(x,y)]
        if hits: errors.append(dict(regions=[i,j],rooms=hits[:30],count=len(hits)))
    return errors


def assemble(p,g,sizes,units,pool,singles,ctl,guards,*,seed,budget,skeleton_budget):
    start=perf_counter();contract=region_contract(g,units)
    # Keep actual local CP offer composition. The partition changes only search order.
    original_groups={k:owner(g,k) for k in g['nodes']}
    working=g|dict(nodes={k:(v|dict(group='back') if k in singles.values() else v) for k,v in g['nodes'].items()})
    def names(selection):
        return {k for k,u in original_groups.items() if u in selection}
    def sub(selection,retain=None,local_budget=1,capacity=False):
        keys=names(selection);sg=working|dict(nodes={k:working['nodes'][k] for k in keys},relations=[e for e in g['relations'] if e['a'] in keys and (e['b'] in keys or e['b'].startswith('@'))])
        opts={u:v for u,v in pool.items() if u in selection}
        # Explicitly bound on actual datum, not a changed task or reduced safety target.
        def capacity_guard(m,rects):
            # Distinct external endpoints consume disjoint positive-length portions of
            # a receiving wall. A perimeter lower bound is necessary, not sufficient.
            for k in skeleton:
                if k not in rects or k not in g['nodes']:continue
                demands={}
                for e in g['relations']:
                    if e['level']!='must' or e['type'] not in OPENINGS|{'wall'} or k not in (e['a'],e['b']):continue
                    end=e['b'] if e['a']==k else e['a']
                    demands[end]=max(demands.get(end,0),round(e.get('width',1.1)*10))
                if demands:
                    a,b,c,d=rects[k];m.add(2*(c-a+d-b)>=sum(demands.values()))
        return coordinate(p,sg,{k:sizes[k] for k in keys},opts,seed=seed,budget=local_budget,exact=True,retain=retain,report_time=True,
                          constrain=capacity_guard if capacity else None)
    skeleton=set(contract['skeleton']);regions=contract['regions']
    # Couple the current trunk with a real local occupied-cell witness first. Never
    # require all future regions to use a previously frozen coordinate arrangement.
    eligible=sorted((r for r in regions if r['receivers'] and len(r['members'])>1),key=lambda r:(-len(r['ports']),len(r['members']),r['id']))
    probe=eligible[seed%min(3,len(eligible))] if eligible else None
    macro_units=skeleton|set(probe['units'] if probe else [])
    macro=sub(macro_units,local_budget=skeleton_budget,capacity=True)
    contract['macro_probe']=probe['id'] if probe else None
    result=dict(contract=contract,macro=macro,seconds=0,deterministic=macro.get('deterministic',0),events=[])
    if 'state' not in macro:
        return result|dict(status='REGION_MACRO_'+macro['status'],seconds=perf_counter()-start)
    base=macro['state'];members=[set(r['members']) for r in regions]
    # Same-run macro dimensions are provisional; no historic geometry. The fixed skeleton
    # is a conditional subproblem, not the final set of allowed floor arrangements.
    portion=budget*.40/max(1,len(regions)-(1 if probe else 0))
    with ThreadPoolExecutor(max_workers=4) as workers:
        fs=[None if r is probe else workers.submit(sub,macro_units|set(r['units']),base,portion) for r in regions]
        rows=[f.result() if f else macro for f in fs]
    result['events'].append(dict(phase='parallel_region_capacity',budget=portion*len(regions),regions=[dict(id=r['id'],status=q['status'],deterministic=q.get('deterministic',0),actual_cells=len(set(q.get('boxes',{}))&set(r['members'])),witness=q) for r,q in zip(regions,rows)]))
    used=sum(q.get('deterministic',0) for r,q in zip(regions,rows) if r is not probe)
    hits=collisions(rows,members);missing=[i for i,q in enumerate(rows) if 'state' not in q]
    result['events'][-1]['cross_region_conflicts']=hits
    # Conflict-driven joint solve: merge colliding or unplaced regions, retaining actual
    # accepted non-conflicting cells. It is never a relaxed or postpainted geometry.
    focus=set(missing)|{i for h in hits for i in h['regions']}
    frozen=dict(base)
    for i,q in enumerate(rows):
        if i not in focus:frozen.update(q['state'])
    if focus:
        # On a conditional failure, widen to adjacent receivers because they compete
        # for the same physical frontage (not just group labels).
        shared=set(x for i in focus for x in regions[i]['receivers'])
        focus|={i for i,r in enumerate(regions) if set(r['receivers'])&shared}
        # Release the receiving skeleton and macro representative when a region
        # fails or collides; only *unconflicted* local groups may remain fixed.
        frozen={}
        for i,q in enumerate(rows):
            if i not in focus:
                keys=set(regions[i]['units']);keys|={singles[k] for k in keys if k in singles}
                frozen.update({k:v for k,v in q['state'].items() if k in keys})
        left=min(budget*.50,max(0,budget-used-budget*.10))
        if left>0:
            # Full node set with outside witness frozen, no silently dropped links.
            joint=coordinate(p,working,sizes,pool,seed=seed,budget=left,exact=True,retain=frozen,constrain=guards,report_time=True)
            used+=joint.get('deterministic',0)
            result['events'].append(dict(phase='conflict_joint_neighbourhood',focus=sorted(focus),frozen_units=sorted(frozen),witness=joint))
            if 'state' in joint:return joint|dict(partition=result,deterministic=used,seconds=perf_counter()-start)
        return result|dict(status='REGION_CONDITIONAL_UNRESOLVED',deterministic=used,seconds=perf_counter()-start)
    # All region placements alone are not a floor. Recheck original full graph,
    # public/clinical interfaces, gross/net widths, structures and protections.
    for q in rows:frozen.update(q['state'])
    left=max(0,budget-used)
    if left<=0:return result|dict(status='REGION_ASSEMBLY_BUDGET',deterministic=used,seconds=perf_counter()-start)
    joint=coordinate(p,working,sizes,pool,seed=seed,budget=left,exact=True,retain=frozen,constrain=guards,report_time=True)
    result['events'].append(dict(phase='global_exact_witness',witness=joint))
    return joint|dict(partition=result,deterministic=used+joint.get('deterministic',0),seconds=perf_counter()-start)
