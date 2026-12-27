import json, pathlib, hashlib, math
import numpy as np
from collections import defaultdict
from PIL import Image,ImageDraw,ImageFont
P=pathlib.Path(__file__).parent; E=P.parent; ROOT=E.parent
read=lambda p:json.loads(p.read_text(encoding='utf8'))
groups={sid:g for g,ss in read(ROOT/'datasets/splits.json')['source_groups'].items() for sid in ss}
models={'Frequency':('organization-v1-training','hierarchical_Frequency'),'MLP':('typed-propagation-v1','self_only'),'Residual GCN':('typed-propagation-v1','typed_residual_fixed')}
strategies=['global','balanced','RRF','typed_RRF']
Ks=[1,2,4,8]
traffic={'corridor','hall','entrance','vestibule','vertical_core','waiting','registration','triage','service','pharmacy_counter'}
def mids(vals):
 order=np.argsort(-vals,kind='stable'); sv=vals[order]; cuts=np.r_[0,np.flatnonzero(sv[1:]!=sv[:-1])+1,len(vals)]
 rank=np.empty(len(vals));rank[order]=np.repeat((cuts[1:]+cuts[:-1]+1)/2,np.diff(cuts));return rank
def orderings(s,ij,ids,seed,doc):
 n=len(ids);m=len(ij);assert len(s)==m==n*(n-1)//2 and np.all(ij[:,0]<ij[:,1])
 # Uniform pseudo random keys tied to canonical room ID, never a ranking feature.
 rng=np.random.default_rng(seed+sum(ord(c) for c in doc['sample_id']))
 canonical=np.argsort(np.array(ids));canon_rank=np.empty(n,int);canon_rank[canonical]=np.arange(n)
 x=np.minimum(canon_rank[ij[:,0]],canon_rank[ij[:,1]]);z=np.maximum(canon_rank[ij[:,0]],canon_rank[ij[:,1]])
 tie=rng.permutation(m)[x*(2*n-x-1)//2+z-x-1]
 # Incident index via complete lexicographic pair structure, assert separately.
 a=np.zeros(m);b=a.copy()
 for node in range(n):
  oth=np.arange(n);lo=np.minimum(oth,node);hi=np.maximum(oth,node)
  q=(lo*(2*n-lo-1)//2+hi-lo-1)[oth!=node];r=mids(s[q]);first=ij[q,0]==node
  a[q[first]]=r[first];b[q[~first]]=r[~first]
 order={'global':np.lexsort((tie,-s)),'balanced':np.lexsort((tie,np.maximum(a,b),np.minimum(a,b))),'RRF':np.lexsort((tie,-(1/(5+a)+1/(5+b))))}
 dep=np.array([doc['rooms'][i].get('department_literal') or '' for i in ids]);typ=np.array([doc['rooms'][i]['type'] for i in ids])
 i,j=ij.T;cat=np.zeros(m,np.int8);cat[np.isin(typ[i],list(traffic))|np.isin(typ[j],list(traffic))]=2
 cat[(dep[i]!='')&(dep[i]==dep[j])]=1
 lookup={id:x for x,id in enumerate(ids)}
 for edge in doc['room_edges']:
  u,v=edge['source'],edge['target']; kinds={r['type'] for r in edge['relations']}
  if u not in lookup or v not in lookup:continue
  u,v=sorted([lookup[u],lookup[v]])
  if kinds&{'clinical_workflow','business','staff_support','logistics'} or (dep[u] and dep[v] and dep[u]!=dep[v]):
   cat[u*(2*n-u-1)//2+v-u-1]=3
 return order,cat
def select(orders,cat,st,B):
 if st!='typed_RRF':return orders[st][:B]
 o=orders['RRF'];base=o[:int(.8*B)]; keep=np.zeros(len(o),bool);keep[base]=True;need=B-len(base);q,r=divmod(need,3)
 picks=[base]
 for c in [1,2,3]:
  t=o[(cat[o]==c)&~keep[o]][:q+(c<=r)];picks.append(t);keep[t]=True
 tail=o[~keep[o]][:B-sum(map(len,picks))];picks.append(tail)
 return np.concatenate(picks)
def diag(y,ij,cat,pick,n):
 selected=y[pick];d=np.bincount(ij[pick].ravel(),minlength=n)
 return dict(tp=int((selected==1).sum()),fp=int((selected==0).sum()),unknown=int((selected<0).sum()),positive=int((y==1).sum()),budget=len(pick),rooms=n,covered=int((d>0).sum()),degree_p95=float(np.percentile(d,95)),maxdegree=int(d.max()),categories=[dict(candidates=int((cat[pick]==c).sum()),tp=int(((cat[pick]==c)&(selected==1)).sum()),positive=int(((cat==c)&(y==1)).sum())) for c in range(4)])
rows=[];examples={};qa=0;selected_hash={}
for fold in range(5):
 for seed in [20261207,20261208,20261209]:
  refs={}
  for model,(directory,prefix) in models.items():
   with np.load(E/directory/'run01'/f'fold{fold}'/f'{prefix}_{seed}.npz',allow_pickle=False) as arr:
    for sid in sorted({x.rsplit('_',1)[0] for x in arr.files}):
     y=arr[sid+'_labels'];s=arr[sid+'_scores'];ij=arr[sid+'_pairs'];ids=arr[sid+'_ids'];n=len(ids)
     assert set(np.unique(y))<={-1,0,1};assert np.array_equal(ij,np.stack(np.triu_indices(n,1),axis=1))
     h=hashlib.sha256(y.tobytes()+ij.tobytes()+ids.tobytes()).hexdigest()
     if sid in refs:assert refs[sid]==h
     else:refs[sid]=h
     doc=read(E/'design-hierarchical-prior-v1'/'output-v2'/f'fold{fold}'/'test'/f'{sid}.json')
     assert doc['split']=='test' and set(ids)<=set(doc['rooms']) and groups[sid] not in doc['training_source_groups']
     orders,cat=orderings(s,ij,ids,seed,doc)
     for st in strategies:
      for k in Ks:
       B=min(k*n,len(y));pick=select(orders,cat,st,B)
       assert len(pick)==B and len(np.unique(pick))==B
       d=diag(y,ij,cat,pick,n)
       rows.append(dict(fold=fold,seed=seed,model=model,strategy=st,k=k,sid=sid,source=groups[sid],sample_class=doc['sample_class'],**d))
       if model=='Residual GCN' and seed==20261207 and sid in ['63','103'] and k==1 and st in ['global','balanced','typed_RRF']:
        examples[(sid,st)]=(ids.tolist(),[doc['rooms'][i]['name'] for i in ids],ij[pick].tolist(),cat[pick].tolist())
       qa+=1
 print('fold',fold,'rows',len(rows),flush=True)
def aggregate(rs):
 tp=sum(r['tp'] for r in rs);p=sum(r['positive'] for r in rs);b=sum(r['budget'] for r in rs);n=sum(r['rooms'] for r in rs)
 by=defaultdict(lambda:[0,0])
 for r in rs:by[r['source']][0]+=r['tp'];by[r['source']][1]+=r['positive']
 large=[r for r in rs if r['rooms']>=100]
 return dict(micro=tp/p,macro=float(np.mean([x/y for x,y in by.values() if y])),class_recall={c:sum(r['tp'] for r in rs if r['sample_class']==c)/sum(r['positive'] for r in rs if r['sample_class']==c) for c in ['A','B','C']},tp=tp,fp=sum(r['fp'] for r in rs),unknown=sum(r['unknown'] for r in rs),budget=b,positive=p,mean_degree=2*b/n,node_coverage=sum(r['covered'] for r in rs)/n,large_coverage=sum(r['covered'] for r in large)/sum(r['rooms'] for r in large),mean_plan_p95=float(np.mean([r['degree_p95'] for r in rs])),max_degree=max(r['maxdegree'] for r in rs),categories=[{k:sum(r['categories'][c][k] for r in rs) for k in ['candidates','tp','positive']} for c in range(4)])
summary={}
for model in models:
 summary[model]={}
 for st in strategies:
  summary[model][st]={}
  for k in Ks:
   rs=[r for r in rows if (r['model'],r['strategy'],r['k'])==(model,st,k)]
   a=aggregate(rs);a['seed_micro']=[aggregate([r for r in rs if r['seed']==seed])['micro'] for seed in [20261207,20261208,20261209]];a['seed_sd']=float(np.std(a['seed_micro'],ddof=1));summary[model][st][k]=a
 print(model,[(st,[round(summary[model][st][k]['micro']*100,2) for k in Ks]) for st in strategies],flush=True)
(P/'summary.json').write_text(json.dumps({'qa_rows':qa,'summary':summary,'rows':rows},ensure_ascii=False),encoding='utf8')
# Phone chart, distinct graph layout only; not target geometry.
font='C:/Windows/Fonts/msyh.ttc'
f=lambda n:ImageFont.truetype(font,n)
im=Image.new('RGB',(1300,1050),'white');d=ImageDraw.Draw(im)
d.text((45,25),'同候选预算：全局与逐房间检索',font=f(42),fill='#25344b')
d.text((45,88),'110图 / 5来源外折 / 3个种子；已知正边微召回（%）',font=f(25),fill='#67768b')
colors=['#8290a3','#3b927d','#4467aa','#bd7355']
for mi,model in enumerate(models):
 y=145+mi*285;d.text((55,y),model,font=f(32),fill='#25344b')
 for ki,k in enumerate(Ks):
  x=300+ki*240;d.text((x,y),str(k)+'N',font=f(25),fill='#25344b')
  for si,st in enumerate(strategies):
   yy=y+51+si*43;v=summary[model][st][k]['micro']*100
   if ki==0:d.text((55,yy),st,font=f(24),fill=colors[si])
   d.rectangle((x,yy+3,x+int(v*3),yy+32),fill=colors[si]);d.text((x+int(v*3)+7,yy),f'{v:.1f}',font=f(22),fill='#25344b')
d.text((45,1010),'N为室内房间数；预测候选不等于已确认门洞。',font=f(23),fill='#67768b');im.save(P/'comparison.png')
for sid in ['63','103']:
 im=Image.new('RGB',(1500,650),'white');d=ImageDraw.Draw(im)
 d.text((30,15),f'样本 {sid}：设计代理候选图（非真实平面或通行）',font=f(34),fill='#25344b')
 for si,st in enumerate(['global','balanced','typed_RRF']):
  ids,names,edges,cats=examples[sid,st];n=len(ids);cx=250+si*500;cy=310;rad=178
  pts=[(cx+rad*math.cos(2*math.pi*j/n),cy+rad*math.sin(2*math.pi*j/n)) for j in range(n)]
  d.text((cx-120,65),st,font=f(26),fill='#25344b')
  for (a,b),c in zip(edges,cats):d.line((pts[a],pts[b]),fill=colors[c],width=2)
  for i,(x,y) in enumerate(pts):
   d.ellipse((x-5,y-5,x+5,y+5),fill='#25344b')
   ang=2*math.pi*i/n; tx=x+10*math.cos(ang);ty=y+10*math.sin(ang)
   d.text((tx,ty),str(i+1),font=f(14),fill='#25344b',anchor='mm')
  d.text((cx-185,510),f'{n}房间，{len(edges)}候选，覆盖{len(set(v for e in edges for v in e))}房间',font=f(19),fill='#25344b')
 d.text((30,585),'线色：灰=未分类候选；绿=同明确科室；蓝=公共交通角色；橙=业务协作先验。编号仅索引。',font=f(22),fill='#67768b')
 im.save(P/f'example_{sid}.png')
