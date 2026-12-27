"""Aggregate completed four-arm exploration; no model rerun."""
import json,statistics as st,pathlib,collections as c
import numpy as np
p=pathlib.Path(__file__).parent/'run01';base=p.parents[1]/'organization-v1-training'/'run01'
def load(x):return json.loads(x.read_text(encoding='utf8'))
m=load(p/'manifest.json');seeds=m['seeds'];modes=m['modes']
def stats(a):return {'mean':float(st.mean(a)),'seed_sd':float(st.stdev(a)),'values':a}
def pool(rows):
 s=c.Counter()
 for r in rows:s.update({k:r[k] for k in ('positive','hits','budget','labeled_selected','unknown_selected')})
 return {'recall':s['hits']/s['positive'],'precision':s['hits']/s['labeled_selected'],'unknown_share':s['unknown_selected']/s['budget']}
fold={}
for i in range(5):
 assert load(p/f'fold{i}'/'complete.json')['count']==12
 fold[i]=load(p/f'fold{i}'/'results.json')
assert load(p/'complete.json')['mode']=='run'
res={}
for mode in modes:
 rows=[];source=c.defaultdict(list)
 for seed in seeds:
  rr=[fold[i][f'{mode}_{seed}'] for i in range(5)];outer=[r['outer'] for r in rr]
  src={g:v for r in outer for g,v in r['by_source'].items()}
  assert len(src)==sum(map(lambda r:len(r['by_source']),outer))
  for g,v in src.items():source[g].append(v['recall'])
  r={'micro':pool([x['overall'] for x in outer]),'source_macro':st.mean(v['recall'] for v in src.values()),'ap':st.mean(x['overall']['average_precision'] for x in outer),'f1':st.mean(x['overall']['threshold_f1'] for x in outer),'binary_precision':st.mean(x['overall']['threshold_precision'] for x in outer),'binary_recall':st.mean(x['overall']['threshold_recall'] for x in outer),'by_class':{k:pool([x['by_class'][k] for x in outer if k in x['by_class']]) for k in ('A','B','C')},'fold_recall':[x['overall']['recall'] for x in outer]}
  rows.append(r)
 record={'micro_recall':stats([r['micro']['recall'] for r in rows]),'source_macro_recall':stats([r['source_macro'] for r in rows]),'precision_known':stats([r['micro']['precision'] for r in rows]),'unknown_share':stats([r['micro']['unknown_share'] for r in rows]),'ap':stats([r['ap'] for r in rows]),'binary_f1':stats([r['f1'] for r in rows]),'binary_precision':stats([r['binary_precision'] for r in rows]),'binary_recall':stats([r['binary_recall'] for r in rows]),'by_class':{k:stats([r['by_class'][k]['recall'] for r in rows]) for k in ('A','B','C')},'source_recall':{g:st.mean(v) for g,v in source.items()},'seedrows':rows,'parameters':fold[0][f'{mode}_{seeds[0]}']['parameters']}
 if mode!='self_only':
  scales=np.array([fold[i][f'{mode}_{s}']['relation_scales'] for i in range(5) for s in seeds])
  record['relation_scales']={r:{'layer1_mean':float(scales[:,0,j].mean()),'layer2_mean':float(scales[:,1,j].mean()),'layer1_sd':float(scales[:,0,j].std(ddof=1)),'layer2_sd':float(scales[:,1,j].std(ddof=1))} for j,r in enumerate(m['relations'])}
 if 'residual' in mode:
  gates=np.array([fold[i][f'{mode}_{s}']['propagation_gates'] for i in range(5) for s in seeds]);record['gates']={'mean':gates.mean(0).tolist(),'min':gates.min(0).tolist(),'max':gates.max(0).tolist(),'sd':gates.std(0,ddof=1).tolist()}
 res[mode]=record
prior=load(base/'summary.json')['results']
sources={k:v['source_recall'] for k,v in res.items()}|{k:prior[k]['source_recall'] for k in ('hierarchical_Frequency','hierarchical_MLP','hierarchical_GCN')}
def ci(a,b):
 aa,bb=sources[a],sources[b];keys=sorted(set(aa)&set(bb));delta=np.array([aa[k]-bb[k] for k in keys]);rng=np.random.default_rng(20261207);q=rng.choice(delta,(2000,len(keys)),replace=True).mean(1)
 return {'n':len(keys),'mean_delta':float(delta.mean()),'percentile95':np.quantile(q,[.025,.975]).tolist()}
comp={f'{a}_minus_{b}':ci(a,b) for a,b in [('typed','self_only'),('typed_residual_fixed','typed'),('typed_residual_gate','typed_residual_fixed'),('typed_residual_gate','self_only'),('typed_residual_fixed','self_only'),('typed_residual_gate','hierarchical_GCN'),('typed_residual_fixed','hierarchical_GCN')]}
counts=c.Counter();nodes=c.Counter()
for k in range(5):
 d=load(p/f'fold{k}'/'data.json')
 for r in d['graph']['test'].values():
  counts.update(r['directed_relation_edges'])
  for key in ('real_nodes','virtual_nodes','room_edges','all_edges'):nodes[key]+=r[key]
summary={'results':res,'prior_comparators':{k:{q:prior[k][q] for q in ('micro_recall','source_macro_recall','fold_macro_ap','fold_macro_binary_f1','class_recall')} for k in ('hierarchical_Frequency','hierarchical_MLP','hierarchical_GCN')},'paired_source_bootstrap':comp,'typed_edge_counts':{r:counts[r] for r in m['relations']},'graph_counts':dict(nodes),'manifest':m}
(p/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf8')
for k,r in res.items():print(k,*(round(100*r[q]['mean'],2) for q in ['micro_recall','source_macro_recall','ap','binary_f1']),r.get('gates'))
print('COMPARISONS',comp);print('RELATION_COUNTS',counts)

