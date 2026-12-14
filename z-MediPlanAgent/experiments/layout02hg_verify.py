"""Read-only transfer and cross-check on saved plans, outside both generation paths."""
from pathlib import Path
import sys
import sqlite3

from shapely import box,LineString,union_all
from shapely.geometry import shape

from experiments.layout02hf_audit import ACCEPTANCE,read,save,digest,fingerprint
from experiments.layout02hf_run import lock
from experiments.layout02hf_inputs import FILES
from experiments.layout02hf_portals import materialize
from experiments.layout02hg_frame import Frame
from experiments.layout02hg_score import records
from experiments.layout02hg_run import policies


def transfer(prior):
    """Only exercise the two-sided partition of existing generated bays, not the whole floor."""
    data = records(prior).data
    plan = {k:shape(g) for k,g in read(prior/'C5/floor.json')['rooms_px'].items()}
    p = Frame(data,dict(auto=True,reverse=False,order='direct',shape=1.04,compact=True))
    results = []
    for hub in sorted(p.hubs):
        local = p.local(hub)
        if not local or not all(len(group)==1 for group in local):
            continue
        if sum(p.spaces[group[0]]['type']=='consultation' for group in local)<2:
            continue
        members = p.reach(hub)
        domain = union_all([plan[t] for t in members|{hub}])
        if domain.symmetric_difference(domain.envelope).area>.01:
            continue
        x,y,u,v = plan[hub].bounds
        a,_,b,_ = domain.bounds
        if a>=x or b<=u:
            continue
        # A numerical guard for the 1e-5 px node grid. Check the resulting extent below.
        selected = p.divide(members,v-y,v-y,x-a+.0001,b-u+.0001)
        p.bank(selected,y,v,x,-1,1)
        p.bank(members-selected,y,v,u,1,1)
        union = union_all([p.cells[t] for t in members])
        assert all((plan[hub].boundary&p.cells[t].boundary).length*p.mm>=1200 for t in members)
        assert sum(p.cells[t].area for t in members)-union.area<.001
        assert domain.buffer(.0001).covers(union)
        results.append(dict(hub=hub,members=sorted(members),length_px=v-y,
                            allocation=sorted(selected),changed=sum(not p.cells[t].equals(plan[t]) for t in members),
                            supports_frontage=True,max_area_error=max(abs(p.cells[t].area/p.area[t]-1) for t in members)))
    return dict(policy=policies(data)['recommendation'],source='C5 generated strip envelope',results=results)


def replay(root):
    opening = {k:read(root/'blind'/f'{k}.json') for k in FILES}
    p = Frame(opening,{})
    paths = [root/k/'generation.json' for k in [a+str(i) for a in 'BC' for i in range(1,7)]]
    allow = paths+[path.parent/'floor.json' for path in paths]
    lock(allow)
    result = {}
    for path in paths:
        raw = read(path)
        plan = read(path.parent/'floor.json')
        reconstructed = materialize(p,{k:shape(v) for k,v in raw['geometry'].items()})
        assert fingerprint(reconstructed['rooms_px'])==fingerprint(plan['rooms_px'])
        assert reconstructed['doors']==plan['doors']
        for r,s in zip(plan['relations'],reconstructed['relations'],strict=True):
            assert r['relation']==s['relation']
            assert [w['segment_m'] for w in r['witnesses']]==[w['segment_m'] for w in s['witnesses']]
        result[path.parent.name]=dict(doors=len(plan['doors']),all_interfaces=True)
    return result


if __name__=='__main__':
    root=ACCEPTANCE/sys.argv[1]
    prior=ACCEPTANCE/'layout02h-f-20261214'
    report=transfer(prior)
    print(report)
    save(root/'followup/frontage-transfer.json',report)
    for line in (prior/'SHA256SUMS.txt').read_text('utf8').splitlines():
        h,path=line.split('  ',1)
        assert h==digest(prior/path)
    summary=replay(root)
    save(root/'readback.json',summary)
    print(summary)
