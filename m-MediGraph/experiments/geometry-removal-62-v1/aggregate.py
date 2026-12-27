"""Aggregate fixed-budget complete candidate results; paired source bootstrap and same 4N typed RRF."""
from pathlib import Path
import sys,json,math,hashlib
from collections import defaultdict,Counter
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];E=HERE.parent
sys.path.insert(0,str(ROOT))
from evaluation.relation_metrics import rank_weights
from evaluation.selection_metrics import threshold_metrics
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
groups={sid:g for g,ss in read(ROOT/'datasets/splits.json')['source_groups'].items() for sid in ss}
BASE=E/'courtyard-corrected-v1/run01'; SB=E/'semantic-encoding-62-28-v1/run01'; models={'Frequency':(BASE,'Frequency'),'Onehot62MLP':(SB,'Onehot62MLP'),'Onehot62GCN':(SB,'Onehot62GCN')} | {name:(HERE/'run01',name) for name in ('NoGeomFrequency','NoGeomMLP','NoGeomGCN','NoBlockMLP','NoBlockGCN')}
src=(E/'candidate-retrieval-v1/replay.py').read_text(encoding='utf8');a=src.index('traffic=');b=src.index('rows=[];examples=');env={'np':np};exec(compile(src[a:b],'<frozen rank retrieval>','exec'),env)
seeds=[20261207,20261208,20261209];budgets=[1,2,4,8]
def coverage(ij,n,above,boundary,slots):
 seen=np.bincount(ij[above].ravel(),minlength=n)>0;count=int(boundary.sum())
 if not count or not slots:return float(seen.sum())
 incident=np.bincount(ij[boundary].ravel(),minlength=n)[~seen];v=0.
 for d,k in zip(*np.unique(incident,return_counts=True)):
  if not d:continue
  if count-d<slots:p=1.
  else:p=-math.expm1(sum(math.log1p(-slots/(count-j)) for j in range(int(d))))
  v+=p*k
 return float(seen.sum()+v)
def row(y,s,ij,doc,seed,sid,model,fold):
 n=len(doc['ids']);n1=int((y==1).sum());rows=[]
 for k in budgets:
  B=min(k*n,len(y));w,above,boundary,slots=rank_weights(s,B);rows.append(dict(strategy='global',k=k,hits=float(w[y==1].sum()),fp=float(w[y==0].sum()),unknown=float(w[y<0].sum()),positive=n1,budget=B,covered=coverage(ij,n,above,boundary,slots)))
 order,cat=env['orderings'](s,ij,np.array(doc['ids']),seed,doc);B=min(4*n,len(y));pick=env['select'](order,cat,'typed_RRF',B);assert len(set(pick))==B;d=env['diag'](y,ij,cat,pick,n)
 rows.append(dict(strategy='typed_RRF',k=4,hits=d['tp'],fp=d['fp'],unknown=d['unknown'],positive=n1,budget=B,covered=d['covered']))
 return [dict(model=model,fold=fold,seed=seed,sid=sid,source=groups[sid],sample_class=doc['sample_class'],n=n,**x) for x in rows]
def pool(rows):
 hits=sum(r['hits'] for r in rows);p=sum(r['positive'] for r in rows);b=sum(r['budget'] for r in rows);f=sum(r['fp'] for r in rows);u=sum(r['unknown'] for r in rows);n=sum(r['n'] for r in rows)
 by=defaultdict(lambda:[0.,0])
 for r in rows:by[r['source']][0]+=r['hits'];by[r['source']][1]+=r['positive']
 return dict(micro=hits/p if p else None,source_macro=float(np.mean([x/y for x,y in by.values() if y])),known_precision=hits/(hits+f) if hits+f else None,unknown_share=u/b,node_coverage=sum(r['covered'] for r in rows)/n,positive=p,hits=hits,budget=b,groups=len(by))
def avg(a):
 q=[v for v in a if v is not None]
 return dict(mean=float(np.mean(q)),sd=float(np.std(q,ddof=1)) if len(q)>1 else 0,values=q) if q else None
def main():
 rows=[];threshold={};counts=Counter();reference={}
 for model,(run,prefix) in models.items():
  threshold[model]={}
  ms=seeds[:1] if model.startswith('NoBlock') else seeds
  for seed in ms:
   lab=[];log=[]
   for fold in range(5):
    f=run/f'fold{fold}'/f'{prefix}_{seed}.npz';assert f.exists(),str(f)
    r=read(run/f'fold{fold}'/'results.json')[f'{prefix}_{seed}']; assert hashlib.sha256(f.read_bytes()).hexdigest()==r['prediction_sha'] and hashlib.sha256(f.with_suffix('.pt').read_bytes()).hexdigest()==r['checkpoint_sha']; assert r['best_epoch'] is None or r['best_epoch']==[x['validation_budget']['recall'] for x in r['history']].index(max(x['validation_budget']['recall'] for x in r['history']))+1
    with np.load(f,allow_pickle=False) as data:
     for sid in sorted({k.rsplit('_',1)[0] for k in data.files}):
      y=data[sid+'_labels'];s=data[sid+'_scores'];ij=data[sid+'_pairs'];ids=data[sid+'_ids'];assert len(s)==len(y)==len(ij)==len(ids)*(len(ids)-1)//2
      h=hashlib.sha256(y.tobytes()+ij.tobytes()+ids.tobytes()).hexdigest();key=(fold,sid)
      if key in reference:assert h==reference[key]
      else:reference[key]=h
      doc=read(BASE/f'fold{fold}'/'graphs'/f'{sid}.json');doc['ids']=ids.tolist();doc['sample_id']=sid;assert set(ids)<=set(doc['rooms'])
      rows+=row(y,s,ij,doc,seed,sid,model,fold);lab.append(y[y>=0]);log.append(s[y>=0]);counts[model]+=1
   threshold[model][str(seed)]=threshold_metrics(np.concatenate(lab),np.concatenate(log))
  print('READ',model,counts[model],flush=True)
 summary={}
 for m in models:
  summary[m]={};ms=seeds[:1] if m.startswith('NoBlock') else seeds
  for strategy,k in [('global',n) for n in budgets]+[('typed_RRF',4)]:
   rr=[r for r in rows if r['model']==m and r['k']==k and r['strategy']==strategy];seedrows=[pool([r for r in rr if r['seed']==seed]) for seed in ms]
   x={key:avg([r[key] for r in seedrows]) for key in ['micro','source_macro','known_precision','unknown_share','node_coverage']}
   x['class_recall']={c:avg([pool([r for r in rr if r['seed']==s and r['sample_class']==c])['micro'] for s in ms]) for c in ['A','B','C']}
   x['large_ge100']={key:avg([pool([r for r in rr if r['seed']==s and r['n']>=100])[key] for s in ms]) for key in ['micro','node_coverage','known_precision','unknown_share']}
   x['fold_micro']={str(f):avg([pool([r for r in rr if r['seed']==s and r['fold']==f])['micro'] for s in ms]) for f in range(5)}
   summary[m][f'{strategy}_{k}N']=x
  summary[m]['known_threshold']={key:avg([threshold[m][str(s)][key] for s in ms]) for key in next(iter(threshold[m].values()))}
 def paired(a,b,k,strategy):
  by=defaultdict(lambda:defaultdict(lambda:[0.,0]))
  for r in rows:
   if r['model'] in (a,b) and r['k']==k and r['strategy']==strategy and (not (a.startswith('NoBlock') or b.startswith('NoBlock')) or r['seed']==seeds[0]):
    q=by[r['source']][r['model']];q[0]+=r['hits'];q[1]+=r['positive']
  v=np.array([[d[a][0],d[b][0],d[a][1]] for d in by.values() if d[a][1]>0]);assert all(d[a][1]==d[b][1] for d in by.values())
  rng=np.random.default_rng(20261207);ids=rng.integers(0,len(v),size=(2000,len(v)));sample=v[ids];micro=(sample[:,:,0].sum(1)-sample[:,:,1].sum(1))/sample[:,:,2].sum(1);macro=((sample[:,:,0]-sample[:,:,1])/sample[:,:,2]).mean(1)
  return dict(source_groups=len(v),micro_delta=float((v[:,0].sum()-v[:,1].sum())/v[:,2].sum()),micro_ci95=np.quantile(micro,[.025,.975]).tolist(),macro_delta=float(((v[:,0]-v[:,1])/v[:,2]).mean()),macro_ci95=np.quantile(macro,[.025,.975]).tolist())
 comp={f'{a}-{b}-{st}-{k}N':paired(a,b,k,st) for a,b in [(a+b,c+b) for b in ('MLP','GCN') for a,c in [('NoGeom','Onehot62'),('NoBlock','Onehot62')]]+[('NoGeomFrequency','Frequency')] for st,k in [('global',1),('global',4),('global',8),('typed_RRF',4)]}
 write(HERE/'summary.json',dict(models=summary,counts=counts,comparisons=comp,rows=rows,threshold_seed=threshold))
 for m in models:
  print(m,[(k,round(100*summary[m][k]['micro']['mean'],3)) for k in ['global_1N','global_2N','global_4N','global_8N','typed_RRF_4N']],summary[m]['known_threshold'],flush=True)
 print(comp,flush=True)
if __name__=='__main__':main()


