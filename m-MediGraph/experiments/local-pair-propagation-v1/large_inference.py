"""Actual archived old/new checkpoints on original Campus task, 183 nonhall rooms + 10 waiting halls."""
from pathlib import Path
import sys,json,itertools,math,hashlib
from collections import Counter,defaultdict
import numpy as np
import torch
import importlib.util
sp=importlib.util.spec_from_file_location('local_pair_propagation',Path(__file__).resolve().parent/'experiment.py');X=importlib.util.module_from_spec(sp);sys.modules[sp.name]=X;sp.loader.exec_module(X)
from training.data import ResearchDataset,ResearchPlan,DATASET,read_json
from semantics_p1 import extract_space,index_names
from build_v2 import hist_by_source,fitted,graph_v2
from build import department,CLINICAL,SUPPORT,CIRC
from evaluation.relation_metrics import score_candidate_chunks
P=Path(__file__).resolve().parent;ROOT=P.parents[1];E=P.parent;T=X.T;O=X.ORG;OLD=X.OLD
def main():
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 doc=read_json(P/'large_task.json');task_nodes=[];groups={};evidence={};rules=read_json(DATASET/'semantic_decisions.json');nam=index_names(rules['name_review']);tax=read_json(DATASET/'taxonomy.json')
 for r in doc['schedule']:
  for j in range(1,r['count']+1):
   key=f"{r['key']}:{j:02}" # only stable join keys, never ranking feature
   typ=r['kind'];assert typ in tax['space_types'];lev='open_space' if typ=='hall' else 'core_block' if typ=='vertical_core' else 'room'
   name=r['name']+(str(j) if r['count']>1 else '')
   v=extract_space(dict(name=name,type=typ,level=lev,scope='unclassified'),[],{},nam,rules)
   task_nodes.append(dict(space_id=key,name=name,**{a:v[a] for a in ('type','level','scope','known','functional_zone')}));groups[key]=r['group'];evidence[key]=v['evidence']
 task_nodes.sort(key=lambda r:r['space_id']);ids=tuple(r['space_id'] for r in task_nodes);assert len(ids)==193 and doc['brief']['rooms']==183
 ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json');fold=0;seed=20261207;manifest=read_json(X.BASE/'manifest.json');fs=manifest['outer_folds'];train=sorted(sum([fs[j] for j in range(5) if j not in (0,1)],[]))
 allp={p.sample_id:p for s in ('train','val','test') for p in ds.plans(s)};meta={i:O.load(allp[i],index,ds) for i in train};assert {i:r['hashes'] for i,r in meta.items()}=={i:manifest['input_hashes'][i] for i in train}
 gh=[(r['p'],ds.source_group(i),r['geo']) for i,r in meta.items()];oh=[(r['p'],ds.source_group(i),r['org']) for i,r in meta.items()];h=hist_by_source(train,{i:r['nodes'] for i,r in meta.items()},{i:r['original'] for i,r in meta.items()},ds)
 gg=OLD.hist_fit(gh);oo=O.profile_fit(oh);ss=fitted(h)
 p=ResearchPlan('CAMPUS-PROGRAM-193','A',ids,O.encode_rows(task_nodes,index),(),(),());p=OLD.pure_proxy(p,{'nodes':task_nodes},index)
 ff=OLD.hist_features(p,gg);org=O.profile(p,oo);b,diag=O.hierarchical(p,ff,org,task_nodes,ss,index);graph,en=graph_v2(task_nodes,task_nodes,ss);b,types=T.make_typed(b,graph);nb,nstat=X.enrich(b,graph,en)
 bad=[r|dict(geometry=['fake'],actual_edges=['fake'],observed_region_ids=['fake'],organization='fake') for r in task_nodes];g2,en2=graph_v2(bad,bad,ss);assert graph==g2;nb2,_=X.enrich(b,g2,en2);assert torch.equal(nb.pair_features.bits,nb2.pair_features.bits)
 src=(E/'candidate-retrieval-v1/replay.py').read_text(encoding='utf8');a=src.index('traffic=');z=src.index('rows=[];examples=');env={'np':np};exec(compile(src[a:z],'<frozen rank retrieval>','exec'),env)
 dd=dict(sample_id=p.sample_id,rooms={r['space_id']:r|dict(department_literal=department(r['name'])[0]) for r in en},room_edges=graph['room_edges'])
 paths={'Frequency':X.BASE/'fold0'/f'hierarchical_Frequency_{seed}.pt','MLP':X.TBASE/'fold0'/f'self_only_{seed}.pt','ResidualGCN':X.TBASE/'fold0'/f'typed_residual_fixed_{seed}.pt','LocalMLP':P/'run01/fold0'/f'local_pair_MLP_{seed}.pt','LocalGCN':P/'run01/fold0'/f'local_pair_GCN_{seed}.pt'}
 models={'Frequency':OLD.Freq(),'MLP':OLD.Net(165,20,False),'ResidualGCN':T.Typed(165,20,'typed_residual_fixed'),'LocalMLP':X.LocalNet(165,47,False),'LocalGCN':X.LocalNet(165,47,True)}
 output=dict(task_sha=X.sha(P/'large_task.json'),room_count=len(ids),nonhall=183,waiting_halls=10,complete_pairs=len(b.candidates()),budget=4*len(ids),fold=fold,seed=seed,source_groups=len({ds.source_group(i) for i in train}),scope='synthetic research program; model input schedule labels only; task groups separately for centre allocation; no target geometry, doors, actual organization or historic generated result',node_features=165,pair_features=[20,47],H=diag|dict(typed=types),local=nstat,nodes=en,groups=groups,semantic_evidence=evidence,models={})
 for m,mod in models.items():
  f=paths[m];mod.load_state_dict(torch.load(f,map_location='cpu',weights_only=True))
  if isinstance(mod,torch.nn.Module):mod.eval()
  with torch.inference_mode():
   cur=nb if m.startswith('Local') else b;ij,s=score_candidate_chunks(mod,cur);_,rev=score_candidate_chunks(mod,cur,reverse=True);assert torch.allclose(s,rev,atol=1e-7,rtol=1e-6);ij=ij.numpy();s=s.numpy()
   order,cat=env['orderings'](s,ij,np.array(ids),seed,dd);pick=env['select'](order,cat,'typed_RRF',4*len(ids))
   assert len(set(pick))==4*len(ids);degree=np.bincount(ij[pick].ravel(),minlength=len(ids))
   selected=[dict(a=ids[ij[k,0]],b=ids[ij[k,1]],rank=j+1,logit=float(s[k]),probability=float(1/(1+math.exp(-s[k]))),category=int(cat[k])) for j,k in enumerate(pick)]
   output['models'][m]=dict(checkpoint_sha=X.sha(f),covered=int((degree>0).sum()),max_degree=int(degree.max()),degree_p95=float(np.percentile(degree,95)),categories=dict(Counter(int(cat[k]) for k in pick)),selected=selected)
   print('LARGE',m,len(pick),output['models'][m]['covered'],output['models'][m]['max_degree'],flush=True)
 # Exact same legal balanced centre allocation options for all; dedicated entrance group unchanged from brief.
 base=doc['centres'];department_ids=sorted(doc['departments']);capacities=[len(z['groups']) for z in base];assert capacities==[4,3,3]
 dedicated={g for a in doc['request']['project']['layout_site']['entrance_anchors'] for g in a.get('groups',[])};fixed={g:j for j,z in enumerate(base) for g in z['groups'] if g in dedicated}
 options=[]
 for a in itertools.combinations(department_ids,capacities[0]):
  rem=sorted(set(department_ids)-set(a))
  for c in itertools.combinations(rem,capacities[1]):
   b=tuple(sorted(set(rem)-set(c)));ls=[tuple(sorted(a)),tuple(sorted(c)),b]
   if all(g in ls[j] for g,j in fixed.items()):options.append(ls)
 old=[tuple(sorted(z['groups'])) for z in base];assert old in options
 options=[old]+[x for x in options if x!=old]
 typ={r['space_id']:r['type'] for r in en};counts=Counter(groups.values());cl=set(CLINICAL);su=set(SUPPORT);ci=set(CIRC)|{'hall','triage'}
 def compatible(a,b):
  x,y=typ[a],typ[b]
  return x!=y and ((x in cl and y in su|ci) or (y in cl and x in su|ci))
 decisions={}
 for model in ['baseline',*models]:
  selected=output['models'].get(model,{}).get('selected',[]);mass=defaultdict(float);receipts=[]
  for r in selected:
   a,b=r['a'],r['b'];u,v=groups[a],groups[b];q=tuple(sorted((u,v)))
   if u==v or u not in department_ids or v not in department_ids or not compatible(a,b):continue
   mass[q]+=(4*len(ids)+1-r['rank'])/(4*len(ids))/max(1,counts[u]*counts[v])
  def utility(option):
   return sum(mass[tuple(sorted((u,v)))] for z in option for u,v in itertools.combinations(z,2))
  vals=[utility(z) for z in options];ix=max(range(len(vals)),key=lambda j:(vals[j],-j));chosen=options[ix]
  centres=[dict(id=base[j]['id'],groups=list(x),load=sum(doc['departments'][g] for g in x)) for j,x in enumerate(chosen)]
  assert sorted(g for z in centres for g in z['groups'])==department_ids and [z['load'] for z in centres]==[z['load'] for z in base]
  centreof={g:j for j,z in enumerate(centres) for g in z['groups']}
  for r in selected:
   a,b=r['a'],r['b'];u,v=groups[a],groups[b]
   ok=u!=v and u in centreof and v in centreof and compatible(a,b) and centreof[u]==centreof[v]
   receipts.append(dict(a=a,b=b,rank=r['rank'],departments=[u,v],supports_shared_public_center=ok,direct_access_created=False,decision='same_center_cross-role_soft_support' if ok else 'not_selected_or_ineligible'))
  decisions[model]=dict(centres=centres,choice_index=ix,alternatives=len(options),soft_objective=vals[ix],objective_default=vals[0],dedicated_assignment=fixed,group_capacity=[z['load'] for z in centres],all_hard_required_unchanged=doc['required'],receipts=receipts,soft_support=sum(r['supports_shared_public_center'] for r in receipts),scope='department grouping under public centers only; no clinical department merge; no score creates a door')
  print('DECISION',model,ix,centres,decisions[model]['soft_support'],flush=True)
 output['decisions']=decisions;X.write(P/'large_inference.json',output)
if __name__=='__main__':main()

