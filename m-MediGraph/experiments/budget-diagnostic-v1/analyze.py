import numpy as np, json, pathlib, matplotlib.pyplot as plt
from collections import defaultdict
P=pathlib.Path(__file__).parent
paths={'Frequency':('organization-v1-training','hierarchical_Frequency'),'MLP':('typed-propagation-v1','self_only'),'Residual GCN':('typed-propagation-v1','typed_residual_fixed')}
grid=np.unique(np.r_[np.arange(.25,251,.25),1,2,5,10,20,50,9999])
ks=[2,4,8,16,32]
out={}
for model,(directory,prefix) in paths.items():
 rows=[]
 for seed in [20261207,20261208,20261209]:
  h=np.zeros(len(grid)); b=h.copy(); u=h.copy(); hk=np.zeros(len(ks)); bk=hk.copy(); uk=hk.copy(); base=0; pos=nodes=pairs=0; cases=0
  for fold in range(5):
   d=P.parent/directory/'run01'/f'fold{fold}'
   with np.load(d/f'{prefix}_{seed}.npz',allow_pickle=False) as a:
    for sid in sorted({x.rsplit('_',1)[0] for x in a.files}):
     y=a[sid+'_labels']; s=a[sid+'_scores']; ij=a[sid+'_pairs']; n=len(a[sid+'_ids']); p=(y==1).sum(); m=len(y)
     cases+=1; pos+=p; nodes+=n; pairs+=m
     order=np.argsort(-s,kind='stable'); sy=s[order]; yy=y[order]
     cuts=np.r_[0,np.flatnonzero(sy[1:]!=sy[:-1])+1,m]
     cp=np.r_[0,np.cumsum(yy==1)]; cu=np.r_[0,np.cumsum(yy<0)]
     def expected(budget, c):
      idx=np.minimum(np.searchsorted(cuts,budget,side='right')-1,len(cuts)-2)
      lo=cuts[idx]; hi=cuts[idx+1]
      return c[lo]+(c[hi]-c[lo])*(budget-lo)/(hi-lo)
     budgets=np.minimum(np.ceil(grid*p).astype(int),m); budgets[-1]=m
     h+=expected(budgets,cp);u+=expected(budgets,cu);b+=budgets
     base+=expected(min(n,m),cp)
     # Exact expected union for independent uniform endpoint tie draws.
     # Each endpoint chooses k incident edges; prior equal scores resolved uniformly.
     left=np.zeros((len(ks),m),np.float32); right=left.copy()
     for node in range(n):
      others=np.arange(n); lo=np.minimum(others,node); hi=np.maximum(others,node); ids=(lo*(2*n-lo-1)//2+hi-lo-1)[others!=node]; degrees=len(ids)
      if not degrees: continue
      val=s[ids]
      for kk,k in enumerate(ks):
       t=min(k,degrees)
       cut=np.partition(val,degrees-t)[degrees-t]
       prob=(val>cut).astype(np.float32); tied=val==cut; prob[tied]=(t-prob.sum())/tied.sum()
       first=ij[ids,0]==node
       left[kk,ids[first]]=prob[first]; right[kk,ids[~first]]=prob[~first]
     union=left+right-left*right
     hk+=union[:,y==1].sum(axis=1);bk+=union.sum(axis=1);uk+=union[:,y<0].sum(axis=1)
  rows.append(dict(recall=(h/pos).tolist(),candidate=b.tolist(),unknown=u.tolist(),k_recall=(hk/pos).tolist(),k_candidate=bk.tolist(),k_unknown=uk.tolist(),original_recall=float(base/pos),positive=int(pos),nodes=nodes,cases=cases,pairs=pairs))
 out[model]={key:np.mean([r[key] for r in rows],axis=0).tolist() for key in rows[0]}
 out[model]['seed_runs']=rows
 print(model,'original',out[model]['original_recall'],flush=True)
 for k in [1,2,5,10,20,50,9999]:
  i=np.where(grid==k)[0][0]; print(k,round(out[model]['recall'][i]*100,2),round(out[model]['candidate'][i]),flush=True)
 for t in [.8,.9]:
  i=np.flatnonzero(np.array(out[model]['recall'])>=t)[0];print('target',t,'ratio',grid[i],'candidates',out[model]['candidate'][i],flush=True)
 print('K',out[model]['k_recall'],out[model]['k_candidate'],flush=True)
meta={'grid':grid.tolist(),'ks':ks,'models':out}
(P/'budget_diagnostic.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
fig,axs=plt.subplots(1,2,figsize=(12,5))
for model,r in out.items():
 axs[0].plot(grid[:-1],np.array(r['recall'][:-1])*100,label=model)
 axs[1].plot(np.array(r['k_candidate'])/r['nodes']*2,np.array(r['k_recall'])*100,'o-',label=model)
for ax in axs:
 ax.axhline(80,c='gray',ls='--',lw=.8);ax.axhline(90,c='gray',ls=':',lw=.8);ax.set_ylim(0,102);ax.grid(alpha=.2);ax.set_ylabel('Known-positive recall (%)')
axs[0].set_xscale('log');axs[0].set_xlim(1,250);axs[0].set_xlabel('Per-plan budget / known positive links (diagnostic)')
axs[1].set_xlabel('Mean distinct candidate degree per room');axs[1].set_title('Top-k per endpoint, undirected union')
axs[0].set_title('All-pair ranking, same pool');axs[0].legend();fig.suptitle('Exploratory replay: 110 plans, 5 source folds, 3 seeds')
fig.tight_layout();fig.savefig(P/'budget_diagnostic.png',dpi=180)


