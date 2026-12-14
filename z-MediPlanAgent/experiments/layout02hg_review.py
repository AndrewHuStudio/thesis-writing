"""Retain both the literal frozen diagnostic and the case-independent public-side review."""
from copy import deepcopy
import csv
import sys
from statistics import median

from shapely import Polygon,box,union_all,get_parts,LineString
from shapely.geometry import shape
from experiments.layout02hf_organize import Program
from experiments.layout02hf_inputs import FILES,validate
from experiments.layout02hf_portals import metres,materialize,original
from experiments.layout02hf_review import inspect,room_checks,proportions
from experiments.layout02hf_audit import read,save,table,ACCEPTANCE,fingerprint,digest
from experiments.layout02hg_traffic import evaluate,summarize


def reference(p,src):
    # F original() turns its input points CCW. Inverse-transform just its temporary dot records.
    raw = deepcopy(src)
    for r in raw['relations']:
        for item in ([r] if r['type']=='entrance' else r.get('openings',[])):
            x,y = item['position_px']
            item['position_px'] = [2444-y,x]
    rooms = {s['id']:Polygon(s['polygon_px']) for s in src['spaces']}
    return original(p,raw,rooms)


def vacancy(p,rooms):
    factor = p.mm/1000
    zone = metres(p.shell,factor)-union_all([metres(t,factor) for t in p.fixed])
    free = zone-union_all(list(rooms.values()))
    parts = []
    for i,v in enumerate(sorted(get_parts(free),key=lambda g:-g.area)):
        if v.area<1e-6:
            continue
        # Axis-aligned square opening, with corners kept square.
        wide = v.buffer(-.60,join_style=2).buffer(.60,join_style=2)&v
        broad = v.buffer(-1.50,join_style=2).buffer(1.50,join_style=2)&v
        parts.append(dict(index=i+1,area_m2=v.area,clear_1_2=wide.area,clear_3=broad.area,
                          aspect=proportions(v),bounds_m=v.bounds,
                          exterior_m=(v.boundary & zone.boundary).length))
    return parts,dict(fragment_count=len(parts),under_1_2_m2=sum(t['area_m2']-t['clear_1_2'] for t in parts),
                      broad_3_m2=sum(t['clear_3'] for t in parts),thin_parts=sum(t['aspect']>5 for t in parts),
                      gross=zone.area,function_m2=sum(g.area for k,g in rooms.items()
                          if k not in p.relays and p.spaces[k]['type'] not in ['entrance','hall','vestibule']))


def read_csv(path):
    with path.open(encoding='utf-8-sig') as inp:
        return list(csv.DictReader(inp))


def review(root,key,p,evidence):
    folder = root/key
    ref = key=='A'
    frozen = folder/'frozen-review'
    frozen.mkdir(exist_ok=True,parents=True)
    if ref:
        plan = reference(p,read(root/'audit/reference.json'))
        job = {}
    else:
        raw = read(folder/'generation.json')
        stamp = read(folder/'started.json')
        assert stamp['input_sha256']==validate(p.data)
        assert stamp['job']==raw['job']
        job = dict(strategy=raw['job'],generation_s=raw['elapsed_s'],rejection=raw['rejection'])
        plan = materialize(p,{k:shape(t) for k,t in raw['geometry'].items()})
    save(frozen/'floor.json',plan)
    original_result = inspect(p,frozen,ref)
    prior = read(frozen/'routes.json')
    rooms = {k:metres(shape(t),p.mm/1000) for k,t in plan['rooms_px'].items()}
    result = dict(original_result,**job,name=key,frozen_hard=original_result['hard'])
    excluded = {r['id'] for r in evidence if r['category']=='opening unresolved'}
    uncertain = [r['id'] for r in evidence if r['category'] in ('opening unresolved','conceptual access')]
    paths = evaluate(p,rooms,plan,ref,prior,excluded)
    for row in plan['relations']:
        row['evidence'] = next(r['category'] for r in evidence if r['id']==row['relation'])
        if row['relation'] in uncertain:
            for w in row['witnesses']:
                assert w['id'] is None
                w['purpose'] = 'contact check only'
    save(folder/'floor.json',plan)
    save(folder/'routes.json',paths)
    table(folder/'routes.csv',[{k:v for k,v in t.items() if k!='parts'} for t in paths['scenarios']])
    table(folder/'openings.csv',plan['doors'])
    supported = read_csv(frozen/'relations.csv')
    assert [t['id'] for t in supported]==[t['id'] for t in evidence]
    table(folder/'relations.csv',[dict(r,category=e['category']) for r,e in zip(supported,evidence,strict=True)])
    uses = room_checks(p,rooms,plan,paths)
    save(folder/'usage.json',uses)
    table(folder/'rooms.csv',[r|uses[r['id']] for r in read_csv(frozen/'rooms.csv')])
    parts,free = vacancy(p,rooms)
    table(folder/'vacancy.csv',parts)
    result.update(**free,**summarize(paths['scenarios']),tested=sum(v['passed'] is not None for v in uses.values()),
                  unknown=sorted(k for k,v in uses.items() if v['passed'] is None),
                  failed=sorted(k for k,v in uses.items() if v['passed'] is False),
                  passed=sum(v['passed'] is True for v in uses.values()),
                  seats=None if ref else sum(len(q.get('accepted',[])) for q in paths['waiting'].values()),
                  blocked_pairs=sum(len(q.get('blocked',[])) for q in paths['waiting'].values()))
    # Keep every original failure. Separately evaluate the new public-side hypothesis for G.
    if not ref:
        breaks = [r for r in prior['scenarios'] if r['route'] and not r['verified']]
        corrected = []
        for t in breaks:
            e = next((e for e in p.edges if e['id']==t['counter']),None)
            if e and e['target'] in p.hubs and e['source'] not in p.hubs and any(
                    v['window']==e['id'] and v['verified'] and v['stop']==e['target']
                    for v in paths['scenarios']):
                corrected.append(e['id'])
        hard = list(original_result['hard'])
        if breaks and len(corrected)==len(breaks):
            hard.remove('derived path blocked')
        if result['blocked_pairs']:
            hard.append('post-seat obstruction G')
        if any((r['route'] or r['kind']=='entry') and not r['verified'] for r in paths['scenarios']):
            hard.append('public approach G')
        if job['rejection']:
            hard.append(job['rejection'])
        result.update(hard=hard,service_side_revision=corrected)
    save(folder/'evaluation.json',result)
    print(key,result['n'],result['hard'],result['passed'],result['tested'],result['seats'],
          result['patient_n'],result['public_service_n'],result['entry_n'],flush=True)


def main(root,tags):
    data = {k:read(root/'blind'/f'{k}.json') for k in FILES}
    p = Program(data)
    p.classify()
    for key in tags:
        review(root,key,p,read_csv(root/'audit/evidence-reviewed.csv'))


if __name__=='__main__':
    main(ACCEPTANCE/sys.argv[1],sys.argv[2:])
