from pathlib import Path
import json,hashlib,math,time
from collections import defaultdict,Counter
import numpy as np
P=Path(__file__).resolve().parent;E=P.parent;ROOT=E.parent
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
BASE=E/'courtyard-corrected-v1/run01'
models={a:(E/'query-path-convolution-v1/run01',a) for a in ('QueryPath','PathMLP')}|{a:(E/'semantic-encoding-62-28-v1/run01',a) for a in ('Onehot62MLP','Onehot62GCN')}
seeds=[20261207,20261208,20261209];budgets=[1,4,8];strategies=['global','typed_RRF','covered_quota']
groups={sid:g for g,ss in read(ROOT/'datasets/splits.json')['source_groups'].items() for sid in ss}
src=(E/'candidate-retrieval-v1/replay.py').read_text(encoding='utf8');a=src.index('traffic=');b=src.index('rows=[];examples=');env={'np':np};exec(compile(src[a:b],'<frozen ranking>','exec'),env)
CATS=['other','same_named_department','public_interface','business_prior_interface']
def allocate(orders,cat,ij,n,B):
 o=orders['global'];r=orders['RRF'];keep=np.zeros(len(o),bool);used=np.zeros(n,bool);out=[];stage=[]
 def take(j,reason):
  j=int(j)
  if keep[j] or len(out)>=B:return False
  keep[j]=True;used[ij[j]]=True;out.append(j);stage.append(reason);return True
 for j in o[:int(.40*B)]:take(j,'global_core')
 cap=min(B,len(out)+int(.40*B))
 for a in (2,1):
  for j in (r if a==2 else o):
   if len(out)>=cap or int((~used).sum())<a:break
   u,v=ij[j]
   if not keep[j] and int(not used[u])+int(not used[v])>=a:take(j,'cover_both' if a==2 else 'cover_one')
 for c in (1,2,3):
  target=min(int(math.ceil(.05*B)),int((cat==c).sum()))
  missing=max(0,target-int((cat[np.array(out,dtype=int)]==c).sum()))
  for j in r[(cat[r]==c)&~keep[r]][:missing]:take(j,'category_floor_'+str(c))
 for j in o[~keep[o]][:B-len(out)]:take(j,'global_fill')
 assert len(out)==B and len(set(out))==B and set(o[:int(.40*B)])<=set(out)
 return np.asarray(out,dtype=int),stage
def stat(y,ij,cat,pick,n):
 d=env['diag'](y,ij,cat,pick,n);deg=np.bincount(ij[pick].ravel(),minlength=n);d['hub_share']=float(np.sort(deg)[-math.ceil(.1*n):].sum()/max(1,2*len(pick)));d['isolated']=int((deg==0).sum())
 return d
def export(sid,doc,ids,ij,s,cat,pick,stages,orders,fold,seed,model,run,file,result):
 # No labels in this function signature or output. Candidate state means unconfirmed relationship hypothesis.
 assert sid in ('30','34') and model=='QueryPath'
 lookup={str(v):i for i,v in enumerate(ids)};rooms=[]
 for id in ids.tolist():
  z=doc['rooms'][id].copy();z['node_id']=id;z['semantic_provenance']=doc['semantic_completion'].get(id,{})
  rooms.append(z)
 inv=np.empty(len(s),int);inv[orders['global']]=np.arange(1,len(s)+1)
 picks=[]
 for rank,(x,stage) in enumerate(zip(pick,stages,strict=True),1):
  a,b=ij[x];picks.append({'source':str(ids[a]),'target':str(ids[b]),'candidate_rank':rank,'global_score_rank':int(inv[x]),'ranking_logit':float(s[x]),'global_rank_percentile':float(1-(inv[x]-1)/max(len(s)-1,1)),'relation_category':CATS[int(cat[x])],'selection_reason':stage,'status':'unconfirmed_candidate_not_a_door'})
 obj={'schema':'mediplan-topology-prediction-candidates-v1-experimental','usage':'review_and_reason_about_possible_relationships_not_geometry_or_final_access','case_id':sid,'room_count':len(ids),'candidate_count':len(picks),'full_candidate_count':len(s),'budget':'4N','selection_policy':'covered_quota_pre_registered_v1','model':{'name':model,'experiment':str(run.relative_to(ROOT)),'fold':fold,'seed':seed,'checkpoint_sha256':result['checkpoint_sha'],'prediction_npz_sha256':result['prediction_sha'],'source_graph_sha256':sha(BASE/f'fold{fold}'/'graphs'/f'{sid}.json'),'semantic_dim':62,'node_input_dim':153,'pair_context_dim':47,'path_dim':12,'calibration':'none; logits and ranks are not calibrated probabilities'},'nodes':rooms,'organization_virtual_nodes':doc['virtual_nodes'],'design_prior_room_relations':doc['room_edges'],'design_prior_hierarchy_relations':doc['hierarchy_edges'],'candidate_edges':picks,'hard_constraints':{'provided':False,'source':None,'rules':[],'note':'No task-book safety or required links supplied. Topology must separately validate functions, user constraints, and actual geometry.'},'unselected_candidate_pairs':{'status':'unranked_for_review_at_this_budget_not_negative','count':len(s)-len(picks)},'actual_access_labels_included':False,'actual_geometry_included':False}
 assert len({(e['source'],e['target']) for e in picks})==len(picks)
 assert all(e['source'] in lookup and e['target'] in lookup for e in picks)
 assert len(rooms)==len(ids) and all('geometry' not in z and 'coordinates' not in z for z in rooms)
 write(P/f'Topology-case-{sid}.json',obj)
def pool(rs):
 d={k:sum(r[k] for r in rs) for k in ['tp','fp','unknown','positive','budget','rooms','covered','isolated']}
 d.update(micro=d['tp']/d['positive'],known_precision=d['tp']/max(1,d['tp']+d['fp']),unknown_share=d['unknown']/d['budget'],node_coverage=d['covered']/d['rooms'],isolation_rate=d['isolated']/d['rooms'],hub_share=float(np.average([r['hub_share'] for r in rs],weights=[r['budget'] for r in rs])),degree_p95=float(np.mean([r['degree_p95'] for r in rs])),max_degree=max(r['maxdegree'] for r in rs),ranking_p50=float(np.median([r['ranking_ms'] for r in rs])),ranking_p95=float(np.percentile([r['ranking_ms'] for r in rs],95)),selection_p50=float(np.median([r['selection_ms'] for r in rs])),selection_p95=float(np.percentile([r['selection_ms'] for r in rs],95)))
 d['categories']=[{k:sum(r['categories'][i][k] for r in rs) for k in ['candidates','tp','positive']} for i in range(4)]
 return d
def main():
 rows=[];refs={};examples={}
 for fold in range(5):
  for model,(run,prefix) in models.items():
   for seed in seeds:
    file=run/f'fold{fold}'/f'{prefix}_{seed}.npz';result=read(run/f'fold{fold}'/'results.json')[f'{prefix}_{seed}'];assert sha(file)==result['prediction_sha'] and sha(file.with_suffix('.pt'))==result['checkpoint_sha']
    with np.load(file,allow_pickle=False) as ar:
     for sid in sorted({k.rsplit('_',1)[0] for k in ar.files}):
      y=ar[sid+'_labels'];s=ar[sid+'_scores'];ij=ar[sid+'_pairs'];ids=ar[sid+'_ids'];n=len(ids)
      assert np.array_equal(ij,np.stack(np.triu_indices(n,1),axis=1));h=hashlib.sha256(y.tobytes()+ij.tobytes()+ids.tobytes()).hexdigest();key=(fold,sid);assert refs.setdefault(key,h)==h
      doc=read(BASE/f'fold{fold}'/'graphs'/f'{sid}.json');doc['ids']=ids.tolist();doc['sample_id']=sid
      t=time.perf_counter();orders,cat=env['orderings'](s,ij,ids,seed,doc);rms=(time.perf_counter()-t)*1000
      for k in budgets:
       B=min(k*n,len(y))
       for st in strategies:
        t=time.perf_counter()
        if st=='covered_quota':pick,stages=allocate(orders,cat,ij,n,B)
        else:pick=env['select'](orders,cat,st,B);stages=[]
        sm=(time.perf_counter()-t)*1000
        assert len(pick)==B and len(np.unique(pick))==B
        d=stat(y,ij,cat,pick,n);rows.append(dict(model=model,strategy=st,k=k,fold=fold,seed=seed,sid=sid,source=groups[sid],sample_class=doc['sample_class'],ranking_ms=rms,selection_ms=sm,**d))
        if sid in ('30','34') and seed==seeds[0] and model=='QueryPath' and k==4:
         ex=examples.setdefault(sid,{'nodes':ids.tolist(),'rooms':doc['rooms'],'candidate_edges':{},'true_edges':ij[y==1].tolist(),'n':n})
         ex['candidate_edges'][st]={'edges':ij[pick].tolist(),'categories':cat[pick].tolist(),'metrics':d}
         if st=='covered_quota':export(sid,doc,ids,ij,s,cat,pick,stages,orders,fold,seed,model,run,file,result)
   print('DONE',fold,model,len(rows),flush=True)
 assert len(rows)==110*3*len(models)*len(strategies)*len(budgets) and len(refs)==110
 summary={}
 for model in models:
  summary[model]={}
  for st in strategies:
   summary[model][st]={}
   for k in budgets:
    rs=[r for r in rows if (r['model'],r['strategy'],r['k'])==(model,st,k)]
    summary[model][st][k]=pool(rs)|{'large':pool([r for r in rs if r['rooms']>=100]),'seed_recall':[pool([r for r in rs if r['seed']==seed])['micro'] for seed in seeds]}
 comparisons={}
 for model in models:
  for st in ('global','typed_RRF'):
   for k in budgets:
    by=defaultdict(lambda:defaultdict(lambda:[0,0,0,0]))
    for r in rows:
     if r['model']==model and r['k']==k and r['strategy'] in (st,'covered_quota'):
      d=by[r['source']][r['strategy']];d[0]+=r['tp'];d[1]+=r['positive'];d[2]+=r['covered'];d[3]+=r['rooms']
    v=np.array([[*q['covered_quota'],*q[st]] for q in by.values()]);rng=np.random.default_rng(20261207);sel=rng.integers(0,len(v),(2000,len(v)));z=v[sel].sum(1)
    recall=z[:,0]/z[:,1]-z[:,4]/z[:,5];cover=z[:,2]/z[:,3]-z[:,6]/z[:,7]
    q=v.sum(0);comparisons[f'{model}_{st}_{k}N']={'recall_delta':float(q[0]/q[1]-q[4]/q[5]),'recall_ci':np.quantile(recall,[.025,.975]).tolist(),'coverage_delta':float(q[2]/q[3]-q[6]/q[7]),'coverage_ci':np.quantile(cover,[.025,.975]).tolist()}
 write(P/'summary.json',{'models':summary,'comparisons':comparisons,'rows':rows,'examples':examples,'protocol_sha':sha(P/'PROTOCOL.md'),'code_sha':sha(Path(__file__)),'candidate_case_count':len(refs)})
 for model,ss in summary.items():
  for st,ks in ss.items():
   print(model,st,[(k,round(v['micro']*100,3),round(v['node_coverage']*100,2),round(v['hub_share']*100,2)) for k,v in ks.items()],flush=True)
if __name__=='__main__':main()
