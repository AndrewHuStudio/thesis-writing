"""Read-only evidence overlays. A geometric contact never creates an access edge."""
from collections import Counter
import sys
from shapely.geometry import shape
from experiments.layout02hf_audit import ACCEPTANCE, digest, read, save, table, fingerprint
from experiments.layout02hf_inputs import FILES, validate
from experiments.layout02hf_organize import Program
from experiments.layout02hf_review import relation_review
from experiments.layout02hf_portals import metres
from experiments.layout02hg_review import read_csv

KINDS = ('located','open continuity','conceptual access','opening unresolved','service','entrance')


def isolated(p):
    result = []
    for k in sorted(p.graph):
        if p.graph.degree(k):
            continue
        s = p.spaces[k]
        links = [e['id'] for e in p.edges if k in [e['source'],e['target']]]
        if links:
            why = '有独立界面记录，未标注室内人员通行边'
        elif k in p.cores:
            why = '保留核心，所在层停靠或接驳位置未证实'
        elif '井' in s['name']:
            why = '井类空间，是否需要人员检修通道待核'
        elif s['type']=='registration':
            why = '柜台，窗口与后台入口均需查图'
        elif s['level']=='open_space':
            why = '开放区是否与相邻地面连通待核'
        else:
            why = s['name']+'的使用入口未在关系表定位'
        result.append(dict(id=k,name=s['name'],level=s['level'],type=s['type'],other=links,reason=why))
    return result


def service_end(p,e):
    a,b = e['source'],e['target']
    public = p.hubs | {k for k,s in p.spaces.items() if s['type'] in ('entrance','vestibule','hall','corridor')}
    return (a if a in public else b) if (a in public)!=(b in public) else None


def overlay(p,categories,folder,out):
    out.mkdir(exist_ok=True,parents=True)
    plan = read(folder/'floor.json')
    score = read(folder/'evaluation.json')
    rooms = {k:metres(shape(g),p.mm/1000) for k,g in plan['rooms_px'].items()}
    rows,issues,_ = relation_review(p,plan,rooms,score['reference'])
    assert set(categories)=={e['id'] for e in p.edges}
    for item,e in zip(rows,p.edges,strict=True):
        kind = categories[e['id']]
        assert kind in KINDS
        if e['type']=='access':
            assert kind in KINDS[:4] and (kind=='located')==bool(e['evidence'])
        else:
            assert e['type']==kind
        if kind in KINDS[1:5]:
            assert not item['found']
        item.update(evidence=kind,person_evidence=kind in KINDS[:2],
                    public_stop=service_end(p,e) if kind=='service' else None)
    table(out/'interfaces.csv',rows)
    tally = {c:dict(total=sum(r['evidence']==c for r in rows),
             geometry_supported=sum(r['evidence']==c and r['verified'] is True for r in rows))
             for c in KINDS}
    valid = {r['id'] for r in rows if r['verified']}
    endpoints = {r['id']:r['public_stop'] for r in rows if r['kind']=='service'}
    routes = []
    for trip in read(folder/'routes.json')['scenarios']:
        steps = sorted({e for part in trip['parts'] for e in part['via']})
        weak = [e for e in steps if e not in valid or categories[e] in KINDS[2:4]]
        windows = [e for e in steps if e in endpoints]
        window = trip.get('window')
        end_ok = not windows and not window or (
            windows==[window] and endpoints[window]==trip['stop']
            and trip['parts'][-1]['via'][-1]==window)
        routes.append(dict(kind=trip['kind'],start=trip['start'],goal=trip['goal'],
             observed_path=trip['verified'],weak=weak,window=window,public_end=end_ok,
             supported=bool(end_ok and trip['verified'] and not weak)))
    table(out/'routes.csv',routes)
    geometry_flags={'instances','room or core geometry','shell, structure or overlap','disconnected'}
    hard_geometry=sorted(set(issues)|(set(score['hard'] or [])&geometry_flags))
    opening_kinds=Counter(t.get('opening_kind','door') for t in plan['doors'] if t['to_id'] is not None)
    result = dict(legacy_hard=score.get('frozen_hard',score['hard']),hard=score['hard'],
           geometry_hard=None if score['reference'] else hard_geometry,
           geometry_issues=issues,located_openings=opening_kinds,
           entry_links=[r for r in routes if r['kind']=='entry'],
           unconfirmed_relations=[r['id'] for r in rows if r['evidence'] in KINDS[2:4]],
           fixed_open_space=sorted(plan.get('landscape_px',{})),
           geometry=dict(instances=len(rooms),outside=score['outer_m2'],overlap=score['overlap_m2'],
                         core=score['core_m2'],area_error_pct=score['max_error_pct']),
           evidence=tally,internal_points=score['doors'],isolates=isolated(p),
           routes_supported=Counter(t['kind'] for t in routes if t['supported']),
           routes_unverified=[t for t in routes if not t['supported']],
           usage=dict(tested=score['tested'],passed=score['passed'],failed=score['failed'],unknown=score['unknown']))
    save(out/'evidence.json',result)
    return result


def regression(root):
    results = {}
    for letter in 'fg':
        prev=ACCEPTANCE/f'layout02h-{letter}-20261214'
        log=prev/'SHA256SUMS.txt'
        assert digest(log)==read(root/'freeze.json')['prior'][prev.name]
        entries=log.read_text('utf8').splitlines()
        for line in entries:
            h,rel=line.split('  ',1)
            assert digest(prev/rel)==h,rel
        p=Program({k:read(prev/'blind'/f'{k}.json') for k in FILES})
        scores=read(prev/'evaluation.json')
        snapshots={}
        for tag,v in scores.items():
            folder=prev/tag
            floor=read(folder/'floor.json')
            assert v['geometry_sha256']==fingerprint(floor['rooms_px'])
            assert validate(p.data)==v['input_sha256']
            assert Counter((r['relation'],r['source'],r['target'],r['kind']) for r in floor['relations'])==Counter(
                (e['id'],e['source'],e['target'],e['type']) for e in p.edges)
            assert len(floor['doors'])==v['doors']+v['entries']
            snapshots[tag]=dict(geometry=v['geometry_sha256'],doors=fingerprint(floor['doors']),
                relations=fingerprint(floor['relations']),usage=digest(folder/'usage.json'),hard=v['hard'])
        results[letter]=dict(files=len(entries),plans=snapshots)
    labels={r['id']:r['category'] for r in read_csv(prev/'audit/evidence-reviewed.csv')}
    table(root/'G-isolates.csv',isolated(p))
    for tag in ['B2','C6']:
        view=overlay(p,labels,prev/tag,root/'history'/tag)
        print(tag,view['evidence'],view['routes_supported'])
    save(root/'regression.json',results)
    print({k:v['files'] for k,v in results.items()})


if __name__=='__main__':
    regression(ACCEPTANCE/sys.argv[1])
