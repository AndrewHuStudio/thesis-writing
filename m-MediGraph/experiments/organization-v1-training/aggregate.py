"""Read locked completed fold outputs; no inference or parameter updates."""
import json, sys
from pathlib import Path
from collections import defaultdict,Counter
from statistics import mean,stdev
import numpy as np
p=Path(__file__).parent/'run01'
manifest=json.loads((p/'manifest.json').read_text(encoding='utf8'))
def load(x):return json.loads(x.read_text(encoding='utf8'))
def stats(a):return {'mean':float(mean(a)),'seed_sd':float(stdev(a)),'values':list(a)}
def div(a,b):return a/b if b else None
def pool(rows):
    z=Counter()
    for r in rows:z.update({k:r[k] for k in ('positive','hits','budget','labeled_selected','unknown_selected')})
    return {'recall':div(z['hits'],z['positive']),'precision':div(z['hits'],z['labeled_selected']),'unknown_share':div(z['unknown_selected'],z['budget']),'counts':dict(z)}
outer={}
for i in range(5):
    folder=p/f'fold{i}'
    assert (folder/'complete.json').exists() and load(folder/'complete.json')['count']==27
    outer[i]=load(folder/'results.json')
assert (p/'complete.json').exists()
results={}
for mode in ('baseline','hierarchical','observed_condition'):
  for model in ('Frequency','MLP','GCN'):
    name=f'{mode}_{model}';seedrows=[];all_sources=defaultdict(list)
    for seed in manifest['seeds']:
      k=f'{name}_{seed}';rows=[outer[i][k]['outer'] for i in range(5)]
      src={g:r for x in rows for g,r in x['by_source'].items()}
      assert len(src)==sum(len(x['by_source']) for x in rows)
      for g,r in src.items():
        if r['recall'] is not None:all_sources[g].append(r['recall'])
      cls={c:pool([r['by_class'][c] for r in rows if c in r['by_class']]) for c in ('A','B','C')}
      row={'micro':pool([r['overall'] for r in rows]),'source_macro':mean(r['recall'] for r in src.values() if r['recall'] is not None),'ap_fold_macro':mean(r['overall']['average_precision'] for r in rows),'threshold_f1_fold_macro':mean(r['overall']['threshold_f1'] for r in rows),'threshold_precision_fold_macro':mean(r['overall']['threshold_precision'] for r in rows),'threshold_recall_fold_macro':mean(r['overall']['threshold_recall'] for r in rows),'by_class':cls,'per_fold':[r['overall']['recall'] for r in rows]}
      if model=='GCN':row['identity_control']=pool([outer[i][k]['identity_control']['overall'] for i in range(5)])
      seedrows.append(row)
    record={'micro_recall':stats([r['micro']['recall'] for r in seedrows]),'micro_precision_known':stats([r['micro']['precision'] for r in seedrows]),'unknown_share':stats([r['micro']['unknown_share'] for r in seedrows]),'source_macro_recall':stats([r['source_macro'] for r in seedrows]),'fold_macro_ap':stats([r['ap_fold_macro'] for r in seedrows]),'fold_macro_binary_precision':stats([r['threshold_precision_fold_macro'] for r in seedrows]),'fold_macro_binary_recall':stats([r['threshold_recall_fold_macro'] for r in seedrows]),'fold_macro_binary_f1':stats([r['threshold_f1_fold_macro'] for r in seedrows]),'class_recall':{c:stats([r['by_class'][c]['recall'] for r in seedrows]) for c in ('A','B','C')},'source_recall':{g:mean(v) for g,v in all_sources.items()},'seedrows':seedrows}
    if model=='GCN':record['identity_control_micro_recall']=stats([r['identity_control']['recall'] for r in seedrows])
    results[name]=record
def ci(lhs,rhs):
    a,b=results[lhs]['source_recall'],results[rhs]['source_recall'];keys=sorted(set(a)&set(b));delta=np.array([a[k]-b[k] for k in keys]);rng=np.random.default_rng(20261207);boot=rng.choice(delta,(2000,len(keys)),replace=True).mean(1)
    return {'groups':len(keys),'mean_delta':float(delta.mean()),'percentile_95':[float(x) for x in np.quantile(boot,[.025,.975])]}
graphs={}
for mode in ('baseline','hierarchical','observed_condition'):
    rows=[r for i in range(5) for r in load(p/f'fold{i}'/'data.json')['graph_summary'][mode]['test']]
    if mode=='baseline':
        graphs[mode]={'nodes':sum(r['nodes'] for r in rows),'room_edges':sum(r['edges'] for r in rows),'room_active':sum(r['nodes']-r['isolated'] for r in rows),'empty_graphs':sum(r['edges']==0 for r in rows)}
    else:
        graphs[mode]={k:sum(r[k] for r in rows) for k in ('real_nodes','virtual_nodes','room_edges','all_edges','tentative_zones','observed_memberships','room_active')}
        graphs[mode]['empty_room_graphs']=sum(r['room_edges']==0 for r in rows)
summary={'results':results,'paired_source_bootstrap':{f'{mode}_GCN_minus_MLP':ci(f'{mode}_GCN',f'{mode}_MLP') for mode in ('baseline','hierarchical','observed_condition')},'graph':graphs,'design_hierarchy_minus_baseline':{m:ci(f'hierarchical_{m}',f'baseline_{m}') for m in ('Frequency','MLP','GCN')},'manifest':manifest}
(p/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
for k,r in results.items():print(k,*(round(100*r[x]['mean'],2) for x in ('micro_recall','source_macro_recall','fold_macro_ap','micro_precision_known','unknown_share')),round(100*r['micro_recall']['seed_sd'],2))
print('CIs',summary['paired_source_bootstrap']);print('GRAPHS',graphs)


