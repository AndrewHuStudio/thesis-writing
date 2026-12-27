import json,statistics as st,pathlib,collections as c
p=pathlib.Path(__file__).parent/'run01'
v=json.loads((p/'validation.json').read_text(encoding='utf8')); t=json.loads((p/'test.json').read_text(encoding='utf8'));m=json.loads((p/'manifest.json').read_text(encoding='utf8'))
def stat(a):return {'mean':st.mean(a),'seed_sample_sd':st.stdev(a),'values':a}
def agg(x):
    result={}
    for g in sorted({k.rsplit('_',1)[0] for k in x}):
        r=[a['metrics'] for k,a in x.items() if k.startswith(g+'_')]
        ret={'micro_recall':stat([a['overall']['recall'] for a in r]),'source_macro_recall':stat([a['source_macro_recall'] for a in r]),'average_precision':stat([a['overall']['average_precision'] for a in r]),'unknown_share':stat([a['overall']['unknown_share'] for a in r]),'by_class':{s:stat([a['by_class'][s]['recall'] for a in r]) for s in r[0]['by_class']},'by_source':{s:stat([a['by_source'][s]['recall'] for a in r]) for s in r[0]['by_source']},'frequency_backoff':r[0]['frequency_selected_backoff_level_mass']}
        if g=='IV_GCN':ret['identity_control_micro_recall']=stat([a['identity_graph_control']['overall']['recall'] for k,a in x.items() if k.startswith(g+'_')])
        result[g]=ret
    return result
o={'validation':agg(v),'test':agg(t['results']),'graph':{}}
for name,d in [('train',m['data']['IV']['train']),('val',m['data']['IV']['val']),('test',t['diagnostics']['IV'])]:
    fam=c.Counter();lab=c.Counter()
    for r in d['per_plan']:fam.update(r['family_counts']);lab.update(r['label_overlap'])
    o['graph'][name]={'nodes':d['total_nodes'],'edges':d['total_edges'],'family':dict(fam),'label_overlap':dict(lab),'empty_graphs':sum(r['edges']==0 for r in d['per_plan']),'unknown_zone':sum(r['unknown_zone'] for r in d['per_plan']),'unknown_scope':sum(r['unknown_scope'] for r in d['per_plan'])}
(p/'summary.json').write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(o['test']['IV_GCN']['by_class']))

