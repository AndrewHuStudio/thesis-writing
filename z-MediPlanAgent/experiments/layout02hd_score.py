"""Second read from disk with a fresh SQLite snapshot and a fixed reference."""
import csv
import json
from time import perf_counter

from experiments.layout02hb_check import review, independent
from experiments.layout02hc_run import supplement
from experiments.layout02hd_analysis import analyse
from experiments.layout02hd_run import (ARCHIVE, CONTROLS, H4, SOURCES, checked, read, save,
                                       evidence, fingerprint)
from experiments.layout02hd_quality import measure, choose


def audit_candidate(root,name,inp,store,mask,pressure=True):
    folder = root/name
    res = read(folder/'result.json')
    assert res['input_hash']==fingerprint(inp)
    assert fingerprint(read(folder/'mask.json'))==fingerprint(mask)
    if res.get('rejection'):
        return dict(hard=[res['rejection']])
    layout = read(folder/'floor_layout.json')
    assert fingerprint(layout)==res['geometry_hash']
    geom = independent(layout,mask,inp)
    errors = geom['issues'][:]
    audit = read(folder/'audit.json')
    if res['audit']!='passed':
        errors.append('audit')
    if any(a['opening_ids'] for a in audit['access'] if a['kind']=='separate'):
        errors.append('forbidden')
    checks = res['metrics']
    for a,b in [('room_area_targets','room_targets_within_1pct'),('assigned_target_pairs_total',
               'assigned_target_pairs_reached'),('approved_access_total','approved_access_realized')]:
        if checks[a]!=checks[b]:
            errors.append(a)
    if errors:
        save(folder/'hard.json',dict(errors=errors,review=geom))
        return dict(hard=errors,hash=res['geometry_hash'])
    row = review(root,folder,inp,store,expected_mask=mask)
    rev = read(folder/'review.json')
    if rev['portal_failures'] or not all(x['path'] for x in rev['shell_approaches'].values()):
        return dict(**row,hard=['portal'])
    supplement(folder,row)
    return measure(folder,row,pressure)


def export(root,rows):
    flat = []
    for row in rows:
        item = {}
        for key,value in row.items():
            if key in ('length','indoor','through'):
                item.update({key+'_'+k:v for k,v in value.items()})
            else:
                item[key] = json.dumps(value,ensure_ascii=False) if isinstance(value,(list,dict)) else value
        flat.append(item)
    fields = list(dict.fromkeys(k for row in flat for k in row))
    with (root/'evaluation.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        writer.writerows(flat)
    save(root/'evaluation.json',{row['name']:row for row in rows})


def assess(root):
    all_rows,selection = [],{}
    for tag,(n,ref,_) in CONTROLS.items():
        archive = read(root/f'{tag}.json')
        m = read(ARCHIVE/ref/'mask.json')
        rows = []
        with checked(SOURCES[n]) as (store,inp):
            assert inp==read(root/f'inputs{n}.json')==read(ARCHIVE/f'inputs{n}.json')
            assert all(archive[k]==v for k,v in evidence(inp,m,n).items())
            for log in archive['attempts']:
                start = perf_counter()
                name = log['name']
                rec = audit_candidate(root,name,inp,store,m)
                rec = dict(**log,**rec,review_s=perf_counter()-start)
                rows.append(rec)
                save(root/name/'evaluation.json',rec)
                print(name,rec['hard'],rec.get('seats'),rec.get('combined'),flush=True)
        base = rows[0]
        assert base['hash']==read(ARCHIVE/'verification.json')[ref]['hash'] and not base['hard']
        for arm in 'ABC':
            arm_rows = [r for r in rows if r['arm']==arm]
            selection[tag+'-'+arm] = choose(arm_rows,base)
        for r in rows:
            save(root/r['name']/'evaluation.json',r)
        all_rows.extend(rows)
        export(root,all_rows)
        save(root/'selection.json',selection)


def check_regression(root):
    folder = root/'regression'
    rows = []
    baseline = read(ARCHIVE/'verification.json')
    for n,ref in H4.items():
        with checked(SOURCES[n]) as (store,inp):
            assert inp==read(folder/f'inputs{n}.json')==read(ARCHIVE/f'inputs{n}.json')
            m = read(ARCHIVE/ref/'mask.json')
            t = perf_counter()
            data = analyse(inp,m)
            save(folder/f'analysis{n}.json',dict(**evidence(inp,m,n),analysis=data,analysis_s=perf_counter()-t))
            for key in (['H4-23-1',ref] if n==23 else [ref]):
                t = perf_counter()
                rec = audit_candidate(folder,key,inp,store,m,False)
                for file in ('floor_layout.json','routes.json','review.json','supplement.json'):
                    assert read(folder/key/file)==read(ARCHIVE/key/file),(key,file)
                assert all(rec[k]==v for k,v in baseline[key].items()),key
                assert not rec['hard'] and bool(rec['wait_block'])==(key!=ref)
                rec.update(name=key,review_s=perf_counter()-t,matched=True,
                           excluded=[] if key==ref else ['blocked after seating'])
                save(folder/key/'evaluation.json',rec)
                rows.append(rec)
                export(folder,rows)
                print(key,rec['passed'],rec['seats'],flush=True)
