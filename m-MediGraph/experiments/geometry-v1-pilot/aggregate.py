import json,statistics as st,pathlib
p=pathlib.Path('.')
seeds=(20261207,20261208,20261209)
runs=[json.loads((p/f'run10-{seed}'/'results.json').read_text(encoding='utf8')) for seed in seeds]
assert all(r['status']=='complete' and not r['test_scored'] for r in runs)
assert len({r['code_sha256'] for r in runs})==1
assert all(r['sidecar_hashes']==runs[0]['sidecar_hashes'] for r in runs)
assert all(r['train_ids']==runs[0]['train_ids'] and r['val_ids']==runs[0]['val_ids'] for r in runs)
def stat(a):return {'mean':st.mean(a),'seed_sample_sd':st.stdev(a),'seeds':a}
summary={'status':'complete','seeds':seeds,'epochs':10,'code_sha256':runs[0]['code_sha256'],'split_sha256':runs[0]['split_sha256'],'test_scored':False,'cases':{}}
for case,c in runs[0]['metrics'].items():
    t={k:c[k] for k in ['train_prior_edges','val_prior_edges','dimensions']}
    if 'extra_feature_bin_counts' in c:t['extra_feature_bin_counts']=c['extra_feature_bin_counts']
    t['models']={}
    for m in c['models']:
        rows=[r['metrics'][case]['models'][m] for r in runs]
        t['models'][m]={'recall_micro':stat([x['val']['recall'] for x in rows]),'recall_macro_sources':stat([x['source_macro_recall'] for x in rows]),'unknown_share':stat([x['val']['unknown_share'] for x in rows]),'average_precision':stat([x['val']['average_precision'] for x in rows]),'per_source_recall':{g:stat([x['source_recall'][g] for x in rows]) for g in rows[0]['source_recall']},'per_class_recall':{g:stat([x['detail']['by_class'][g]['recall'] for x in rows]) for g in rows[0]['detail']['by_class']},'best_epoch':[x['best_epoch'] for x in rows]}
    summary['cases'][case]=t
(p/'summary10.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
print('aggregate complete')

