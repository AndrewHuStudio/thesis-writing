"""Final readback. Never construct additional candidates or infer use from untested rooms."""
import csv
from hashlib import sha256
from pathlib import Path
import sys

from experiments.layout02hc_stability import passage
from experiments.layout02he_run import ACCEPTANCE, H4, ARCHIVE, read, save, fingerprint, choose
from experiments.layout02he_zones import sections
from experiments.layout02hb_check import independent


def evidence(root):
    reg = read(root/'regression/evaluation.json')
    rows = read(root/'aligned/evaluation.json')
    large = read(root/'large/decision.json')['review']
    assert len(rows)==13 and [k for k,v in rows.items() if v['hard']]==['B2']
    raw = read(root/'evaluation.json')
    table = {}
    doors = []
    results = {}
    for n,tag in H4.items():
        for file in ['floor_layout','audit','usage','routes','review']:
            a = read(root/'regression'/tag/f'{file}.json')
            old = read(ARCHIVE/tag/f'{file}.json')
            if file=='audit':
                assert a['access']==old['access'] and a['openings']==old['openings']
            else:
                assert a==old
    for label in ['aligned','shell']:
        group = read(root/label/'evaluation.json')
        choices = read(root/label/'selection.json')
        for arm in 'ABC':
            assert choose([v for k,v in group.items() if k.startswith(arm)],group['A1'])==choices[arm]
    valid = {k:v for k,v in rows.items() if not v['hard'] and k!='A1'}
    sources = [(k,root/'aligned'/k,v) for k,v in valid.items()]
    sources += [(k,root/'regression'/k,reg[k]) for k in H4.values()]
    sources.append(('large',root/'large',large))
    for tag,folder,r in sources:
        layout = read(folder/'floor_layout.json')
        m = read(folder/'mask.json')
        n = r['n']
        if tag in valid or tag=='large':
            assert sections(m)['width']==read(root/tag/'zones.json')['site']['width']
            assert not read(folder/'budget.json')['errors']
        if tag in valid:
            first = read(root/tag/'floor_layout.json')
            assert first['openings']==layout['openings']
            changed = [s['id'] for s,t in zip(first['spaces'],layout['spaces'],strict=True) if s!=t]
            assert changed==['topology:main_spine:1']
            assert raw[tag]['partition']==r['partition'] and not r['excluded']
        assert not independent(layout,m,read(root/'regression'/f'inputs{n}.json'))['issues']
        assert fingerprint(layout)==r['hash']
        assert len(layout['spaces'])==n and r['passed']==r['tested']
        assert not r['hard'] and not r['wait_block']
        anchors = read(root/'regression'/f'inputs{n}.json')['site']['entrance_anchors']
        assert sorted(o['from_id'] for o in layout['openings'] if not o['to_id'])==sorted(a['id'] for a in anchors)
        assert len(layout['openings'])==r['access']+len(anchors)
        geometry = read(folder/'review.json')
        assert not any(geometry[j] for j in ['outer','in_court','in_cores','overlap','portal_failures'])
        for opening in layout['openings']:
            (x,y),(u,v) = opening['segment']
            doors.append(dict(case=tag,id=opening['id'],a=opening['from_id'],b=opening['to_id'],
                              x1_m=x,y1_m=y,x2_m=u,y2_m=v,width_m=round(((x-u)**2+(y-v)**2)**.5,6)))
        table[tag] = {k:passage(folder,k) for k in r['halls']}
        pairs = [v for modes in table[tag].values() for v in modes['single']]
        assert all(1200 in z['verified_discs'] for z in pairs)
        results[tag] = dict(layout=r['hash'],openings=fingerprint(layout['openings']),
            hall_pairs=len(pairs),minimum_verified_mm=min(max(z['verified_discs']) for z in pairs),
            paths=r['routes'],unchecked=n-r['tested'],status='passed')
    save(root/'passage.json',table)
    save(root/'readback.json',results)
    save(root/'verification.json',{**reg,**rows,'large':large})
    with (root/'openings.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=list(doors[0]))
        writer.writeheader()
        writer.writerows(doors)
    comparison(root)
    for name,r in results.items():
        print(name,r['hall_pairs'],r['minimum_verified_mm'])


def comparison(root):
    raw = read(root/'evaluation.json')
    checks = read(root/'readback.json')
    rows = read(root/'aligned/evaluation.json')
    shell = read(root/'shell/evaluation.json')
    summary = []
    for tag,row in rows.items():
        r = raw[tag]
        result = dict(candidate=tag,issue=' | '.join(row['hard']),
            build_s=r.get('build_s'),audit_s=r.get('audit_s'),use_s=r.get('use_s'),
            review_s=r.get('review_s'),edge_and_review_s=row.get('elapsed_s') if 'strips' in row else None,
            original_exclusion=' | '.join(r['excluded']),final_exclusion=' | '.join(row['excluded']))
        if not row['hard']:
            result.update(layout_sha256=row['hash'],cut_mm=row.get('partition',{}).get('cut',{}).get('x'),
                          unchecked=row['n']-row['tested'],
                          hall_disc_mm=checks[H4[63] if tag=='A1' else tag]['minimum_verified_mm'])
            for name in ['access','separate','openings','targets','area_error_m2','routes','target_pairs',
                         'passed','seats','wait_block','groups','backbone','mean_ratio','max_ratio','traffic',
                         'residual','pieces','largest_free','narrow','lost100','fill']:
                result[name] = row[name]
            for name,v in row['length'].items():
                result.update({name+'_legacy_m':v,name+'_shell_m':shell[tag]['length'][name],
                               name+'_indoor_m':row['indoor'][name],name+'_through_m':row['through'][name]})
            for name,v in row['contacts'].items():
                for field in ['shared_m','point_contacts']:
                    result[name+'_'+field] = v[field]
        summary.append(result)
    with (root/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(summary[0]))
        w.writeheader()
        w.writerows(summary)


def seal(root):
    files = [*Path('experiments').glob('layout02he_*.py'),*Path('tests').glob('test_layout02he*.py'),
             *Path('../docs/layout/layout01-02').glob('Layout02H-E*.md')]
    save(root/'delivery.json',dict(sources={p.as_posix():sha256(p.read_bytes()).hexdigest() for p in files},
         final='aligned/selection.json',sensitivity='shell/selection.json',
         large='large/decision.json',evidence='readback.json',history='regression/evaluation.json'))
    ledger = root/'SHA256SUMS.txt'
    rows = [f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}"
            for p in sorted(root.rglob('*')) if p.is_file() and p!=ledger]
    ledger.write_text('\n'.join(rows)+'\n','utf8')
    print(len(rows),'files sealed')


if __name__=='__main__':
    (seal if sys.argv[2:]==['seal'] else evidence)(ACCEPTANCE/sys.argv[1])
