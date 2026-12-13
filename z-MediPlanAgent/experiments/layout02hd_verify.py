"""Check per-trial artifacts, compare replays and write a single navigation index."""
from collections import Counter
from statistics import mean
from hashlib import sha256
import sys

from experiments.layout02hd_run import ACCEPTANCE, read, save, CONTROLS, H4, ARCHIVE
from experiments.layout02hd_score import export
from experiments.layout02hd_quality import choose


def canonical(row):
    return {k:v for k,v in row.items() if k not in ('build_s','elapsed_s','review_s')}


def compare_legs(base,alternative):
    rows = []
    for a,b in zip(base,alternative,strict=True):
        assert (a['route'],a['flow'],a['kind'])==(b['route'],b['flow'],b['kind'])
        rows.append(dict(kind=a['kind'],flow=a['flow'],route=a['route'],
                         full=b['length']-a['length'],outdoor=b['outdoor']-a['outdoor'],
                         through=b['through']-a['through'],room=b['caps']-a['caps']))
    return rows


def seat_sensitivity(legs,flows,halls):
    """Exchange only the terminal hall legs for mean empty-hall distances from verified stands."""
    estimates = []
    for route,flow in zip(legs,flows,strict=True):
        assert route['route']==flow['route']
        if route['kind']!='patient':
            continue
        distance = route['length']
        for part in flow['parts']:
            k = part['space_id']
            if k not in halls or (part['from_opening_id'] and part['to_opening_id']):
                continue
            door = part['from_opening_id'] or part['to_opening_id']
            value = halls[k].get('empty_hall_from_stands',{}).get(door)
            if value is None:
                return None
            distance += value-part['length_m']
        estimates.append(distance)
    return mean(estimates) if estimates else None


def contrasts(folder,records,selection):
    result = {}
    for tag in CONTROLS:
        names = [selection[tag+'-'+arm]['selected'] for arm in 'ABC']
        matches = [[i,j] for i,a in records.items() for j,b in records.items() if i.startswith(tag+'-B')
                   and j.startswith(tag+'-C') and a.get('hash') and a['hash']==b.get('hash')]
        legs = {k:read(folder/k/'organisation.json')['legs'] for k in names if k}
        sensitivity = {k:seat_sensitivity(v,read(folder/k/'audit.json')['circulation'],records[k]['halls'])
                       for k,v in legs.items() if records[k]['combined']}
        result[tag] = dict(matched_arms=matches,seat_estimate=sensitivity,
                           delta={k:compare_legs(legs[names[0]],legs[k]) for k in names[1:] if k})
    return result


def verify(root,repeat):
    folder = root/'final'
    selection = read(folder/'selection.json')
    assert selection==read(repeat/'selection.json')
    records = read(folder/'evaluation.json')
    repeated = read(repeat/'evaluation.json')
    assert len(records)==len(repeated)==26
    for k,v in records.items():
        assert canonical(v)==canonical(repeated[k]),k
        if v.get('hash'):
            for f in ('floor_layout','routes','review','supplement'):
                assert read(folder/k/(f+'.json'))==read(repeat/k/(f+'.json')),(k,f)
    for tag in CONTROLS:
        meta = read(folder/f'{tag}.json')
        assert meta['analysis']==read(repeat/f'{tag}.json')['analysis']
        for arm in 'ABC':
            name = tag+'-'+arm
            group = [v for k,v in records.items() if k.startswith(name)]
            assert len(group)==(1 if arm=='A' else 6)
            assert choose(group,records[tag+'-A1'])==selection[name]
    save(root/'repeat.json',dict(matched=list(records),artifacts=sum('hash' in r for r in records.values()),
                                 excluded=['build_s','elapsed_s','review_s'],selection=selection))
    save(root/'contrasts.json',contrasts(folder,records,selection))
    roster = read(root/'regression/evaluation.json')
    for n,k in H4.items():
        assert roster[k]['matched'] and roster[k]['hash']==read(ARCHIVE/'verification.json')[k]['hash']
    assert roster['H4-23-1']['wait_block']
    combined = dict(records,**roster)
    export(root,list(combined.values()))
    save(root/'verification.json',combined)
    chosen = {k:'final/'+v['selected'] for k,v in selection.items() if v['selected']}
    chosen.update({f'H4-{n}':'regression/'+k for n,k in H4.items()})
    save(root/'index.json',dict(chosen=chosen,candidates=len(records),
         stages=Counter('hard_failure' if v['hard'] else 'quality_failure' if v['excluded']
                        else 'eligible' for v in records.values()),
         evidence={k:{p.name:sha256(p.read_bytes()).hexdigest() for p in (root/path).glob('*.json')}
                   for k,path in chosen.items()}))


if __name__=='__main__':
    verify(ACCEPTANCE/sys.argv[1], ACCEPTANCE/sys.argv[2])
