"""One conditional 154-scale validation. Assign blocks to measured slots of 02H-B's existing adapter."""
from copy import copy
import sys

from ortools.sat.python import cp_model
from shapely import box

from experiments.layout02f import split
from experiments.layout02hb_wings import unit, double_court, central_entries
from experiments.layout02he_zones import sections, boundaries
from experiments.layout02he_run import (ACCEPTANCE, ARCHIVE, H4, SEED, inputs, read, save, evaluate, choose)


def solve_slots(profiles,capacity,slots,preferred):
    """Exact matching of intact groups to interfaces. Capacity units are square decimetres."""
    model = cp_model.CpModel()
    pairs = {(g,j):model.new_bool_var(f'{g}_{j}') for g in sorted(profiles)
             for j,(_,role) in enumerate(slots) if role in profiles[g]}
    for g in profiles:
        model.add(sum(x for (key,j),x in pairs.items() if key==g)==1)
    for j in range(len(slots)):
        model.add(sum(x for (k,n),x in pairs.items() if n==j)==1)
    loads = []
    for side in (0,1):
        load = sum(profiles[k][slots[j][1]]*x for (k,j),x in pairs.items() if slots[j][0]==side)
        model.add(load<=capacity[side])
        loads.append(load)
    diff = model.new_int_var(0,capacity[0]*capacity[1],'cross_product')
    model.add_abs_equality(diff,loads[0]*capacity[1]-loads[1]*capacity[0])
    moved = sum(x for (k,j),x in pairs.items() if slots[j][0]!=preferred[k])
    model.minimize(diff*(len(slots)+1)+moved)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = SEED
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    if status!=cp_model.OPTIMAL:
        return None
    order = [next(k for (k,n),x in pairs.items() if n==j and solver.value(x))
             for j in range(len(slots))]
    return dict(order=order,loads=[solver.value(x) for x in loads],objective=solver.value(diff))


def pack(p,m,data,job,fixed):
    site = sections(m)
    depth,aisle,med,top = job['parameters']
    groups = {g.branch:g for g in p.groups}
    profiles = {}
    measurements = {}
    for k,g in groups.items():
        profiles[k] = {}
        measurements[k] = {}
        for role,d,a in [('upper',top,1600),('radial',med,1400),('lower',depth,aisle)]:
            cells,width,penalty = unit(p,g,d,a)
            fits = not penalty[0]
            if role=='radial':
                fits &= all(width+1350<=w['head'] for w in site['wings'])
            area = sum(v.area for v in cells.values())/1e6
            measurements[k][role] = dict(width=width,area=area,span_ok=fits)
            if fits:
                profiles[k][role] = round(area*100)
    straight = [k for k in groups if 'radial' not in profiles[k]]
    # The upper slot is the only broad waiting apron in each clinic bank. Protect per-ID baselines.
    broad = max(job['seats'][groups[k].gate] for k in straight)
    for k in straight:
        profiles[k].pop('lower' if job['seats'][groups[k].gate]==broad else 'upper',None)
    upper = max(measurements[k]['upper']['width'] for k in straight)
    breadth = max(measurements[k]['lower']['width'] for k in straight)
    junction = upper+1350+med
    count = min((w['foot']-1350-junction-1650)//breadth for w in site['wings'])
    slots = [(side,role) for side in (0,1) for role in ['upper']+['lower']*count]
    slots += [(side,'radial') for side in (0,1)]
    cuts = boundaries(m,site,2100)
    result = dict(site=site,cuts=cuts,slots=slots,measurements=measurements,eligible_dm2=profiles,selected=None)
    if len(slots)!=len(groups) or count!=3:
        return result,{},None,'02H-B adapter does not match measured slots'
    front,rear = [split(keys,[p.a[k] for k in keys]) for keys in (p.front,p.rear)]
    choices = []
    for cut in cuts:
        budget = [round(100*cut['continuous'][i]-sum(p.a[k] for k in front[i]+rear[i])/10000)
                  for i in (0,1)]
        choice = solve_slots(profiles,budget,slots,data['partition']['assignment'])
        if choice:
            ratios = [a/b for a,b in zip(choice['loads'],budget)]
            choices.append((max(ratios),cut['x'],cut,choice))
    result['scores'] = [dict(peak=r,x=x,match=q) for r,x,_,q in choices]
    if not choices:
        return result,{},None,'infeasible assignment'
    _,x,cut,solution = min(choices)
    order = solution['order']
    assigned = {k:side for k,(side,_) in zip(order,slots,strict=True)}
    result['selected'] = dict(assignment=assigned,cut=cut,order=order,
                              front=[dict(keys=ks) for ks in front],rear=[dict(keys=ks) for ks in rear])
    view = copy(p)
    view.groups = [groups[k] for k in order]
    proposal = double_court(view,m,*job['parameters'])
    if isinstance(proposal,str):
        return result,{},None,proposal
    bridge = site['opening'][2]+2550
    cells,entries,detail = central_entries(view,m,proposal,bridge+1650)
    gate, = p.entries[p.main]
    cells[gate] = box(x-2100,site['opening'][2],x+2100,bridge)
    result['placement'] = detail
    return result,cells,entries,None


def validation(root):
    cases = read(root/'aligned/evaluation.json')
    best = read(root/'aligned/selection.json')['C']['selected']
    assert best and cases[best]['passed']==43 and not cases[best]['excluded']
    inputs(root,154)
    old = read(root/'regression'/H4[154]/'evaluation.json')
    params = read(ARCHIVE/H4[154]/'result.json')['args']
    job = dict(parameters=params,seats={k:t['seats'] for k,t in old['halls'].items()})
    row = evaluate(root,'large',154,job,pack)
    selection = choose([row],old)
    save(root/'large/decision.json',dict(criterion=selection,review=row))
    print(selection,row.get('passed'),row.get('seats'),flush=True)


if __name__=='__main__':
    validation(ACCEPTANCE/sys.argv[1])
