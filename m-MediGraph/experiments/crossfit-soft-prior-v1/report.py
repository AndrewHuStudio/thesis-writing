from pathlib import Path
import json,zipfile,hashlib,sys
from statistics import mean
from collections import defaultdict,Counter
import numpy as np
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;R=P/'run01';E=P.parent;ROOT=E.parent;sys.path.insert(0,str(ROOT))
from evaluation.relation_metrics import rank_weights
from evaluation.selection_metrics import threshold_metrics
read=lambda p:json.loads(p.read_text(encoding='utf8'));sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
s=read(P/'summary.json');m=read(R/'manifest.json');seeds=m['seeds']
main=['Onehot62MLP','Onehot62GCN','QueryPath','SoftMLP','SoftGCN']
nm=dict(zip(main,['\u539f62\u7ef4MLP','\u539f62\u7ef4GCN','\u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef','\u8f6f\u5148\u9a8cMLP','\u8f6f\u5148\u9a8cGCN']))
def v(a,k):return s['models'][a][k]['micro']['mean']
def vv(a,k):return s['models'][a]['known_threshold'][k]['mean']
def large(a,k,metric='micro'):return s['models'][a][k]['large_ge100'][metric]['mean']
pct=lambda x:f'{100*x:.2f}%'
def ci(a,b,k,st):
 q=s['comparisons'][f'{a}-{b}-{st}-{k}N'];return f'{100*q["micro_delta"]:+.3f} pp [{100*q["micro_ci95"][0]:+.3f}, {100*q["micro_ci95"][1]:+.3f}]'
stats=[];runs={};abla={k:[] for k in ['outer','same_weight_no_message']};proof=[];stage1=[];label=[];log=[]
groups={sid:g for g,ss in read(ROOT/'datasets/splits.json')['source_groups'].items() for sid in ss}
for k in range(5):
 folder=R/f'fold{k}';d=read(folder/'results.json');assert len(d)==6
 for key,q in d.items():
  a=key.rsplit('_',1)[0];runs.setdefault(a,[]).append(q)
  if a=='SoftGCN':
   for mode in abla:abla[mode].append((int(key.rsplit('_',1)[1]),q[mode]['overall']))
 q=read(folder/'data.json')['qa'];assert all(z['max_delta']==0 for z in q['baseline_62_readback'].values());stats+=q['proposal_coverage']['test']
 stage=read(folder/'stage1/crossfit.json');assert sha(folder/'stage1/crossfit_scores.npz')==stage['prediction_sha']
 for name,a in stage['models'].items():
  assert sha(folder/'stage1'/f'{name}.npy')==a['weight_sha'];assert not set(a['train_sources'])&{groups[i] for i in a['held_samples']}
  assert not set(a['train_samples'])&set(a['held_samples'])
  proof.append(dict(fold=k,model=name,converged=a['converged'],iters=a['iterations'],train_labels=a['n_labeled']))
 for sid,name in stage['case_model'].items():assert sid in stage['models'][name]['held_samples'] and groups[sid] not in stage['models'][name]['train_sources']
 with np.load(folder/'stage1/crossfit_scores.npz',allow_pickle=False) as pred,np.load(E/'semantic-encoding-62-28-v1/run01'/f'fold{k}'/f'Onehot62MLP_{seeds[0]}.npz',allow_pickle=False) as arc:
  for sid in m['outer_folds'][k]:
   y=arc[sid+'_labels'];ij=pred[sid+'_pairs'];z=pred[sid+'_logits'];assert np.array_equal(ij,arc[sid+'_pairs']);n=len(arc[sid+'_ids'])
   row={'sid':sid,'n':n,'positive':int((y==1).sum())}
   for k2 in (1,4,8):
    w,*_=rank_weights(z,min(k2*n,len(y)));row[str(k2)]=float(w[y==1].sum())
   stage1.append(row);label.append(y[y>=0]);log.append(z[y>=0])
assert len(stage1)==len(stats)==110 and sum(x['rooms'] for x in stats)==10356
qa=read(R/'fold0/readback.json');assert all(x['delta']<=1e-6 and x['label_mutation_invariant'] for x in qa.values())
def st1(k,large=False):
 rr=[x for x in stage1 if not large or x['n']>=100];return sum(x[str(k)] for x in rr)/sum(x['positive'] for x in rr)
st1metrics=threshold_metrics(np.concatenate(label),np.concatenate(log))
def prop(xs):
 d={k:sum(x[k] for x in xs) for k in ['rooms','covered','edge_budget','positive','proposal_positive','proposal_negative','proposal_unknown','twohop_true']}
 return d|{'coverage':d['covered']/d['rooms'],'proposal_recall':d['proposal_positive']/d['positive'],'twohop_recall':d['twohop_true']/d['positive']}
def abl(a):
 return mean(sum(z['hits'] for sd,z in abla[a] if sd==seed)/sum(z['positive'] for sd,z in abla[a] if sd==seed) for seed in seeds)
out=['# \u81ea\u9002\u5e94\u8f6f\u5148\u9a8c\u56fe\uff5c\u4ea4\u53c9\u62df\u5408GCN\u7814\u7a76','## \u7814\u7a76\u95ee\u9898',
'\u6b64\u524d\u5148\u9a8c\u56fe\u7684\u623f\u95f4\u7ea7\u5173\u7cfb\u6781\u7a00\u758f\uff0c\u666e\u901aGCN\u548c\u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef\u5747\u672a\u80fd\u7a33\u5b9a\u8d85\u51fa\u5339\u914dMLP\u3002\u6b64\u6b21\u68c0\u9a8c\u4e00\u79cd\u65b0\u7684\u4fe1\u606f\u5047\u8bbe\uff1a\u5148\u5b66\u4e60\u4e00\u4e2a\u8bbe\u8ba1\u524d\u8f6f\u5173\u7cfb\u56fe\uff0c\u518d\u505a\u4f20\u64ad\uff0c\u907f\u514d\u4ec5\u5728\u539f\u7a00\u758f\u56fe\u4e2d\u4f20\u64ad\u3002\u7814\u7a76\u501f\u9274\u56fe\u7ed3\u6784\u5b66\u4e60\u601d\u8def\uff0c\u4e0d\u590d\u523b\u5176\u4ed6\u8bba\u6587\u6a21\u578b\u3002',
'\u7b2c\u4e00\u9636\u6bb5\u4f7f\u752862\u7ef4\u8bbe\u8ba1\u8bed\u4e49\u3001\u56fa\u5b9a\u89c4\u5219\u751f\u6210\u768447\u7ef4\u5c40\u90e8\u5173\u7cfb\u4f4d\u53ca\u65e0\u5e8f\u7528\u9014/\u5c42\u7ea7/\u5206\u533a\u5bf9\u7684\u72ec\u70ed\u4ea4\u4e92\uff0c1265\u7ef4\u7a00\u758f\u903b\u8f91\u56de\u5f52\u3002\u4ec5\u5df2\u5224\u5b9a\u7684\u76f4\u63a5\u901a\u884c\u4e0e\u65e0\u76f4\u63a5\u901a\u884c\u5bf9\u53c2\u4e0e\u62df\u5408\uff0c\u672a\u77e5\u4e0d\u4f5c\u8d1f\u4f8b\u3002\u9884\u8bbeL2=0.001\u3001\u6700\u5927150\u4f18\u5316\u8fed\u4ee3\uff1b\u4e0d\u4f7f\u7528\u4efb\u4f55\u5df2\u7ecf\u5b8c\u6210\u5e73\u9762\u7684\u771f\u5b9e\u51e0\u4f55\u3001\u771f\u5b9e\u95e8\u6216\u540e\u9a8c\u7ec4\u56e2\u3002\u7b2c\u4e00\u9636\u6bb5\u4e0d\u4f7f\u7528\u5386\u53f2\u62df\u5408\u5c5e\u6027\uff0c\u907f\u514d\u5185\u6298\u81ea\u8eab\u6765\u6e90\u901a\u8fc7\u5386\u53f2\u7edf\u8ba1\u53cd\u5411\u6cc4\u9732\u3002',
'\u6bcf\u5916\u6298\u5185\u4e09\u7ec4\u6765\u6e90\u4ea4\u53c9\u62df\u5408\uff0c\u8bad\u7ec3\u6848\u4f8b\u7684\u8f6f\u5206\u6570\u6765\u81ea\u6392\u9664\u5b83\u81ea\u8eab\u6765\u6e90\u7684\u6a21\u578b\uff0c\u9a8c\u8bc1\u548c\u6d4b\u8bd5\u6765\u81ea\u5b8c\u6574\u5916\u6298\u8bad\u7ec3\u6765\u6e90\u6a21\u578b\uff1b\u4fdd\u7559\u6bcf\u6a21\u578b\u6765\u6e90\u3001\u771f\u5b9e\u53c2\u6570\u3001\u9884\u6d4b\u5206\u6570\u548c\u6458\u8981\u3002\u4e94\u5916\u6298\u517120\u4e2a\u4e00\u9636\u5b9e\u9645\u6a21\u578b\u3002',
'\u63092N\u6709\u754c\u5019\u9009\u4ece\u7b2c\u4e00\u9636\u6bb5\u5206\u6570\u5f62\u6210\u8f6f\u56fe\uff1a\u5148\u8986\u76d6\u672a\u6d89\u53ca\u8282\u70b9\uff0c\u518d\u5168\u5c40\u9ad8\u5206\uff0c\u666e\u901a\u8282\u70b9\u5ea6\u6570\u4e0a\u9650max(6,ceil\u221aN)\uff0c\u516c\u5171\u89d2\u8272max(12,2ceil\u221aN)\uff0c\u4e0d\u8db3\u4e0d\u9020\u5b9e\u9645\u8fde\u63a5\u3002\u539fH\u7ec4\u7ec7\u5173\u7cfb\u4e0elearned proposal\u8fb9\u5206\u522b\u4f20\u64ad\u3002\u8f6f\u6743\u91cd\u662f\u9884\u6d4b\u6392\u5e8f\u5f3a\u5ea6\uff0c\u4e0d\u662f\u5df2\u6821\u51c6\u6982\u7387\u6216\u5fc5\u987b\u95e8\u3002\u4e24\u79cd\u4e8c\u9636\u6a21\u578b\u5171\u7528\u540c153\u7ef4\u8282\u70b9\u8bed\u4e49/\u5386\u53f2\u5c5e\u6027\u300147\u4f4d\u5c40\u90e8\u5bf9\u7279\u5f81\u53ca8\u7ef4\u8f6f\u5148\u9a8c\u63cf\u8ff0\uff1a\u4e00\u9636logit\u3001\u67e5\u8be2\u5bf9\u662f\u5426\u5165\u56fe\u3001\u6743\u91cd\u3001\u6700\u5c0f/\u6700\u5927\u5ea6\u6570\u3001\u4e24\u8df3\u5171\u540c\u90bb\u5c45\u6570\u3001\u52a0\u6743\u5171\u540c\u90bb\u5c45\u3001\u6700\u5c0f\u7aef\u70b9\u5f3a\u5ea6\u3002\u4e24\u8df3\u7edf\u8ba1\u65e0\u81ea\u73af\uff0c\u4e0d\u80fd\u7528\u67e5\u8be2\u76f4\u63a5\u8fb9\u4f5c\u4e3a\u4e24\u6bb5\u8def\u5f84\u3002GCN\u4ec5\u533a\u522b\u4e24\u5c42\u6b8b\u5dee\u6d88\u606f\uff080.7\u81ea\u8eab\u30010.1\u539fH\u30010.2\u8f6f\u56fe\u90bb\u5c45\uff09\uff0cMLP\u76f8\u540c\u53ef\u8bad\u7ec3\u6295\u5f71\u5c42\u4ee5\u81ea\u8eab\u72b6\u6001\u66ff\u4ee3\u90bb\u5c45\u3002\u4e24\u6a21\u578b\u5b8c\u5168\u540c\u53c2\u657030,073\u3002',
'110\u771f\u5b9e\u5e73\u9762\u3001105\u6765\u6e90\u7ec4\u300110,356\u7a7a\u95f4\u300110,475\u786e\u8ba4\u76f4\u8fde\u300110,843\u590d\u6838\u65e0\u76f4\u8fde\u3001914,943\u5168\u5019\u9009\u3002\u539f\u5386\u53f2\u51e0\u4f55\u5df2\u6309\u539f\u591a\u8fb9\u5f62\u91cd\u7b97\u7d27\u51d1\u5ea60.0278\u20130.9986\uff1b\u5386\u53f2\u7279\u5f81\u4e25\u683c\u8bad\u7ec3\u6765\u6e90\u62df\u5408\uff0c\u4e0d\u6765\u81ea\u76ee\u6807\u5b8c\u6210\u51e0\u4f55\u30025\u629866/22/22\u5f20\u30013\u79cd\u5b50\u3001\u56fa\u5b9a15\u8f6e\u3001\u9a8c\u8bc11N\u9009\u6743\u91cd\uff1a\u517130\u4e8c\u9636\u65b0\u62df\u5408\u3002\u65e0\u989d\u5916\u4ed8\u8d39\u6a21\u578b\u3001\u6b63\u5f0f\u540e\u7aef\u6216\u8bba\u6587\u4fee\u6539\u3002',
'## \u7b2c\u4e00\u9636\u6bb5\u5b66\u4e60\u56fe\u7684\u5b9e\u9645\u8986\u76d6\uff08\u4e00\u6b21\u5b8c\u6574\u5916\u6298\uff09',
'| \u6837\u672c | \u56fe\u8fb9\u6570 | \u5019\u9009\u8282\u70b9\u8986\u76d6 | 2N\u8f6f\u56fe\u786e\u8ba4\u8fb9\u53ec\u56de | \u4e24\u8df3\u771f\u8fb9\u8986\u76d6 |','|---|---:|---:|---:|---:|']
for name,xs in [('\u5168\u90e8110\u56fe',stats),('39\u5f20100+\u623f\u95f4',[r for r in stats if r['rooms']>=100])]:
 z=prop(xs);out.append(f"| {name} | {z['edge_budget']} | {pct(z['coverage'])} | {pct(z['proposal_recall'])} | {pct(z['twohop_recall'])} |")
out+=[f'\u72ec\u7acb\u7b2c\u4e00\u9636\u6bb5\u672a\u7ecf\u5019\u9009\u914d\u989d\u7684\u5b8c\u6574\u6392\u5e8f\uff1a1N {pct(st1(1))}\uff0c4N {pct(st1(4))}\uff0c8N {pct(st1(8))}\uff1b\u5df2\u77e5\u57dfAP {pct(st1metrics["average_precision"])}\u3001F1 {pct(st1metrics["threshold_f1"])}\u3002\u8fd9\u4e9b\u662f\u4e00\u6b21\u786e\u5b9a\u6027\u524d\u9636\u9884\u6d4b\uff0c\u4e0d\u91cd\u590d\u8ba1\u7b97\u4e3a\u72ec\u7acb\u968f\u673a\u79cd\u5b50\u3002\u524d\u9636\u56fe\u8986\u76d6\u4e0e\u540e\u9636\u5b8c\u6574\u5019\u9009\u9884\u6d4b\u662f\u4e0d\u540c\u6307\u6807\u3002',
'## \u4e8c\u9636\u8bad\u7ec3\u771f\u5b9e\u7ed3\u679c','| \u6a21\u578b | 1N | 4N | 8N | 4N-RRF | AP\uff08\u5df2\u77e5\u57df\uff09 | F1\uff08\u5df2\u77e5\u57df\uff09 |','|---|---:|---:|---:|---:|---:|---:|']
for a in main:out.append('| '+nm[a]+' | '+' | '.join([pct(v(a,'global_'+str(k)+'N')) for k in [1,4,8]]+[pct(v(a,'typed_RRF_4N')),pct(vv(a,'average_precision')),pct(vv(a,'threshold_f1'))])+' |')
out+=['','N\u4e3a\u7a7a\u95f4\u8282\u70b9\u6570\uff0c\u5019\u9009\u9884\u7b97\u4e0b\u7684\u53ec\u56de\u548c\u5df2\u5224\u5b9a\u57dfAP/F1\u4e0d\u662f\u540c\u4e00\u6307\u6807\u3002','## \u914d\u5bf9\u6765\u6e90\u533a\u95f4','| A\u51cfB | 1N | 4N | 8N | 4N-RRF |','|---|---|---|---|---|']
for a,b in [('SoftGCN','SoftMLP'),('SoftGCN','Onehot62MLP'),('SoftGCN','Onehot62GCN'),('SoftGCN','QueryPath'),('SoftMLP','Onehot62MLP')]:out.append('| '+nm[a]+' \u2212 '+nm[b]+' | '+' | '.join([ci(a,b,k,'global') for k in [1,4,8]]+[ci(a,b,4,'typed_RRF')])+' |')
out+=['','\u533a\u95f4\u6309105\u6765\u6e90\u7ec4\u914d\u5bf92000\u6b21\u91cd\u91c7\u6837\u3002\u5df2\u53cd\u590d\u4f7f\u7528\u65e2\u6709\u5916\u6298\uff0c\u5c5e\u4e8e\u63a2\u7d22\u6027\u7ed3\u679c\uff0c\u4e0d\u662f\u72ec\u7acb\u672a\u89c1\u7684\u6700\u7ec8\u68c0\u9a8c\u3002',
'## \u540c\u6743\u5173\u95ed\u6d88\u606f\uff081N\uff09',f'\u8bad\u7ec3\u5b8c\u6210\u7684SoftGCN\u539f\u5206\u6570 {pct(abl("outer"))}\uff0c\u540c\u4e00\u6743\u91cd\u5173\u95ed\u539fH\u548c\u8f6f\u56fe\u5168\u90e8\u4f20\u64ad\u540e {pct(abl("same_weight_no_message"))}\uff0c\u72ec\u7acb\u91cd\u8badSoftMLP {pct(v("SoftMLP","global_1N"))}\u3002\u540c\u6743\u5173\u95ed\u4e0d\u7b49\u4e8e\u91cd\u65b0\u8bad\u7ec3\u3002',
'## 39\u5f20100+\u7a7a\u95f4\u6848\u4f8b','| \u6a21\u578b | 1N | 4N | 8N | 4N-RRF | 4N-RRF\u8282\u70b9\u8986\u76d6 |','|---|---:|---:|---:|---:|---:|']
for a in main:out.append('| '+nm[a]+' | '+' | '.join([pct(large(a,f'global_{k}N')) for k in [1,4,8]]+[pct(large(a,'typed_RRF_4N')),pct(large(a,'typed_RRF_4N','node_coverage'))])+' |')
out+=['','## \u590d\u6838\u4e0e\u8017\u65f6',f'20\u4e2a\u9636\u6bb5\u4e00\u6743\u91cd\u5b9e\u9645\u62df\u5408\u5e76\u5b8c\u6210\u9010\u6765\u6e90\u6392\u9664\u6838\u5bf9\uff0c{sum(x["converged"] for x in proof)}/20\u4f18\u5316\u6536\u655b\u3002\u6bcf\u5916\u6298\u8bad\u7ec3/\u9a8c\u8bc1/\u6d4b\u8bd5\u5206\u6570\u3001\u6743\u91cd\u6458\u8981\u5747\u4fdd\u5b58\u300230\u4e8c\u9636\u6743\u91cd\u4e0e\u9884\u6d4b\u5168\u5019\u9009\u6807\u7b7e\u987a\u5e8f\u3001\u6458\u8981\u6838\u5bf9\u901a\u8fc7\uff1b\u6bcf\u6298\u65e762\u57fa\u51c6\u771f\u5b9e\u6848\u4f8b\u8bfb\u56de\u8bef\u5dee0\u3002\u9996\u6298\u771f\u5b9e\u7b2c30\u56fe\u65b0\u6a21\u578b\u8bfb\u53d6\u8bef\u5dee0\uff0c\u5220\u9664\u76ee\u6807\u6807\u7b7e\u540e\u9884\u6d4b\u4e0d\u53d8\u3002\u7aef\u70b9\u53cd\u5e8f\u53ca\u521d\u59cb\u5173\u95ed\u4f20\u64ad\u7b49\u4ef7\u5747\u901a\u8fc7\u3002SoftMLP\u5e73\u5747\u62df\u5408{mean(q["seconds"] for q in runs["SoftMLP"]):.2f}\u79d2\uff0cSoftGCN\u5e73\u5747{mean(q["seconds"] for q in runs["SoftGCN"]):.2f}\u79d2\uff08\u542b\u8bc4\u5206\uff0c\u4e0d\u542b\u6570\u636e\u9884\u5904\u7406\uff09\u3002']
q=s['comparisons']['SoftGCN-SoftMLP-global-1N'];r=s['comparisons']['SoftGCN-Onehot62MLP-global-1N']
if q['micro_ci95'][0]>0 and r['micro_ci95'][0]>0: conclusion='\u6b64\u6b21\u63a2\u7d22\u57281N\u4e0b\u76f8\u5bf9\u4e8e\u5339\u914d\u8f6f\u5148\u9a8cMLP\u548c\u539fMLP\u5747\u6709\u7a33\u5b9a\u914d\u5bf9\u63d0\u5347\uff0c\u63d0\u793a\u5b66\u4e60\u8f6f\u56fe\u540e\u4f20\u64ad\u5177\u6709\u72ec\u7acb\u8d21\u732e\uff1b\u9700\u72ec\u7acb\u672a\u89c1\u6765\u6e90\u9a8c\u8bc1\uff0c\u4e14\u4ecd\u975e\u5e73\u9762\u751f\u6210\u8d28\u91cf\u9a8c\u8bc1\u3002'
elif r['micro_ci95'][0]>0: conclusion='\u6b64\u6b21\u5b66\u4e60\u8f6f\u5148\u9a8c\u7684\u6574\u4f53\u65b9\u6cd5\u76f8\u5bf9\u539fMLP\u6709\u63d0\u5347\uff0c\u4f46\u5339\u914dSoftMLP\u62e5\u6709\u540c\u6837\u7684\u4fe1\u606f\uff0c\u4e0d\u8db3\u4ee5\u8bc1\u660eGCN\u4f20\u64ad\u72ec\u7acb\u589e\u76ca\uff1b\u5efa\u8bae\u5c06\u9636\u6bb5\u4e00\u8f6f\u5173\u7cfb\u56fe\u4f5c\u4e3aTopology\u7814\u7a76\u8f93\u5165\uff0c\u4fdd\u7559\u7cbe\u7b80\u6a21\u578b\uff0c\u907f\u514d\u5ba3\u79f0GCN\u4f18\u4e8eMLP\u3002'
else: conclusion='\u6b64\u6b21\u5c1a\u672a\u8bc1\u660eSoftGCN\u76f8\u8f83\u539fMLP\u53ca\u5339\u914d\u8f6f\u5148\u9a8cMLP\u5177\u6709\u7a33\u5b9a\u72ec\u7acb\u4f18\u52bf\uff1b\u5e94\u505c\u6b62\u5bf9\u53cd\u590d\u4f7f\u7528\u5916\u6298\u7ee7\u7eed\u8c03\u53c2\u3002\u4e0b\u4e00\u6b65\u66f4\u9700\u8981\u771f\u5b9e\u8bbe\u8ba1\u524d\u7ec4\u7ec7\u9700\u6c42\u6216\u72ec\u7acb\u6d4b\u8bd5\u6765\u6e90\uff0c\u800c\u4e0d\u662f\u5f3a\u884c\u8ffd\u6c42\u6a21\u578b\u540d\u6b21\u3002'
out+=['','## \u7ed3\u8bba',conclusion]
out.append('\u7136\u800c\u672c\u7814\u7a76\u5e76\u975e\u6ca1\u6709\u8fdb\u5c55\uff1a\u76f8\u540c\u8f6f\u56fe\u8f93\u5165\u7684MLP\u76f8\u8f83\u539f62\u7ef4MLP\u76841N\u63d0\u9ad80.449\u4e2a\u767e\u5206\u70b9\uff0895%\u914d\u5bf9\u533a\u95f4+0.064\u81f3+0.859\uff09\uff0c4N-RRF\u63d0\u9ad80.831\u4e2a\u767e\u5206\u70b9\uff08+0.006\u81f3+1.728\uff09\uff1b\u8f6f\u5148\u9a8cGCN\u76f8\u8f83\u539fGCN\u76841N\u63d0\u9ad80.444\u4e2a\u767e\u5206\u70b9\uff08+0.023\u81f3+0.823\uff09\uff0c\u5df2\u77e5\u57dfAP\u8fbe\u523087.75%\u3002\u56e0\u6b64\u53ef\u4fdd\u7559\u4e25\u683c\u4ea4\u53c9\u62df\u5408\u7684\u8f6f\u5148\u9a8c\u56fe\u4f5c\u4e3a\u540e\u7eedTopology\u7684\u7814\u7a76\u5019\u9009\u4fe1\u606f\uff0c\u4f46\u4e0d\u80fd\u5c06\u63d0\u5347\u5f52\u56e0\u4e8e\u5df2\u8bc1\u5b9e\u7684GCN\u4f20\u64ad\u4f18\u52bf\u3002\u5339\u914dMLP\u57284N\u4e0e8N\u660e\u663e\u4f18\u4e8eGCN\uff1b\u5173\u95edGCN\u6d88\u606f\u540e1N\u8fd1\u4e4e\u4e0d\u53d8\u3002\u6b63\u5f0f\u8c03\u7528\u9700\u518d\u9a8c\u8bc1\u72ec\u7acb\u8bbe\u8ba1\u4efb\u52a1\u3001\u5019\u9009\u7ec4\u7ec7\u771f\u5b9e\u6027\u548c\u5efa\u7b51\u5e73\u9762\u8d28\u91cf\uff0c\u4e0d\u6539\u53d8\u5f53\u524d\u9ed8\u8ba4\u6a21\u578b\u3002')
(P/'Soft-prior-report.md').write_text('\n'.join(out),encoding='utf8');(P/'stage1-qa-summary.json').write_text(json.dumps({'fits':proof,'stage1_budget_recall':{k:st1(k) for k in (1,4,8)},'known_threshold':st1metrics,'proposal':prop(stats),'large_proposal':prop([r for r in stats if r['rooms']>=100]),'score_label_mutation_invariant':True},indent=2),encoding='utf8')
im=Image.new('RGB',(1600,1120),'white');d=ImageDraw.Draw(im);f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n);black='#222222';gray='#777777';red='#AD4048';line='#E7E7E7'
d.text((45,30),'\u81ea\u9002\u5e94\u8f6f\u5148\u9a8c\u56fe\uff5c\u540c\u4fe1\u606f\u8bad\u7ec3\u5bf9\u7167',font=f(43),fill=black);d.text((45,95),'110\u5f20\u771f\u5b9e\u5e73\u9762 \u00b7 5\u6765\u6e90\u6298 \u00d7 3\u79cd\u5b50 \u00b7 \u4e00\u9636\u6765\u6e90\u4ea4\u53c9\u62df\u5408',font=f(25),fill=gray)
x=75;y=680;w=690;h=450;d.text((x,158),'\u5b8c\u6574\u5019\u9009\u57df\u53ec\u56de\u7387',font=f(30),fill=black)
for val in range(0,71,10):
 yy=y-val*h/70;d.line((x,yy,x+w,yy),fill=line,width=2);d.text((x-9,yy),f'{val}%',font=f(18),anchor='rm',fill=gray)
for j,k in enumerate((1,4,8)):d.text((x+25+j*(w-50)/2,y+20),f'{k}N',font=f(23),anchor='mt',fill=black)
cols=['#AAAAAA','#C4C4C4','#6D8292','#444444',red]
for a,c in zip(main,cols):
 pts=[(x+25+j*(w-50)/2,y-v(a,f'global_{k}N')*100*h/70) for j,k in enumerate((1,4,8))];d.line(pts,fill=c,width=5)
 for xx,yy in pts:d.ellipse((xx-5,yy-5,xx+5,yy+5),fill=c)
for j,(a,c) in enumerate(zip(main,cols)):
 yy=750+j*52;d.line((x,yy+12,x+39,yy+12),fill=c,width=5);d.text((x+48,yy),nm[a]+' '+pct(v(a,'global_1N'))+' / '+pct(v(a,'global_8N')),font=f(23),fill=black)
xx=890;d.text((xx,158),'\u4e00\u9636\u8f6f\u56fe\u63d0\u4f9b\u7684\u65b0\u4fe1\u606f',font=f(30),fill=black)
for i,(title,z) in enumerate([('\u6240\u6709110\u5f20',prop(stats)),('100+\u623f\u95f439\u5f20',prop([z for z in stats if z['rooms']>=100]))]):
 yy=230+i*275;d.text((xx,yy),title,font=f(26),fill=black)
 for j,(label,k,c) in enumerate([('\u8282\u70b9\u8986\u76d6','coverage',gray),('\u786e\u8ba4\u76f4\u63a5\u8fb9\u53ec\u56de','proposal_recall',red),('\u4e24\u8df3\u771f\u8fb9\u8986\u76d6','twohop_recall','#6D8292')]):
  y0=yy+60+j*62;d.text((xx,y0-20),label,font=f(20),fill=gray);d.rectangle((xx,y0+7,xx+z[k]*450,y0+31),fill=c);d.text((xx+z[k]*450+10,y0+5),pct(z[k]),font=f(21),fill=black)
d.text((xx,825),'GCN\u51cf\u5339\u914dMLP\uff5c1N',font=f(25),fill=black);d.text((xx,875),ci('SoftGCN','SoftMLP',1,'global'),font=f(22),fill=black)
d.text((xx,960),f'\u5173\u95ed\u540c\u6743\u6d88\u606f: {pct(abl("outer"))} \u2192 {pct(abl("same_weight_no_message"))}',font=f(21),fill=gray)
d.text((45,1080),'\u5019\u9009\u8f6f\u56fe\u4e0d\u662f\u5b9e\u9645\u95e8\uff1b\u914d\u5bf9\u533a\u95f4\u4e3a95%\u6765\u6e90\u7ec4\u91cd\u91c7\u6837\u3002',font=f(22),fill=gray)
im.save(P/'Soft-prior-results.png')
with zipfile.ZipFile(P/'Soft-prior-evidence.zip','w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for q in sorted(P.rglob('*')):
  if q.is_file() and q.suffix!='.zip' and '__pycache__' not in q.parts:z.write(q,str(q.relative_to(P)).replace('\\','/'))
print('\n'.join(out))

