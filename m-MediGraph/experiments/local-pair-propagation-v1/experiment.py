"""Local candidate structural descriptors and selective H propagation, frozen grouped experiment."""
from pathlib import Path
import sys,json,hashlib,importlib.util,math,argparse,copy,time
from dataclasses import replace
from collections import Counter,defaultdict
from statistics import mean
import numpy as np
import torch
from torch import nn
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
def importfile(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
T=importfile('archived_typed_local',ROOT/'experiments/typed-propagation-v1/experiment.py');ORG=T.ORG;OLD=T.OLD
from training.data import ResearchDataset,read_json,DATASET
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import score_candidate_chunks,candidate_labels
from build_v2 import hist_by_source,fitted,graph_v2
from build import flags,CLINICAL,SUPPORT,CIRC
from models.relation import Frequency
MODES=('local_pair_MLP','local_pair_GCN');BASE=ROOT/'experiments/organization-v1-training/run01';TBASE=ROOT/'experiments/typed-propagation-v1/run01'
SEEDS=ORG.SEEDS;CFG=ORG.CFG
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
CONF={'high':1.,'medium':.75,'low':.4,'existing_rule':.7}
NAMES=[f'common_{k}_{z}' for k in ('room','department','role','zone_board') for z in (1,2,4)]+['weighted_common_05','weighted_common_20','weighted_common_50','direct_present','direct_conf_ge_05','real_degree_min_ge1','real_degree_min_ge3','real_degree_max_ge8','all_degree_min_ge2','all_degree_min_ge5','all_degree_max_ge12','same_known_type','clinical_support_complement','clinical_circulation_complement','same_clinical_role']
assert len(NAMES)==27
class LocalContext(OLD.Context):pass
def enrich(b,graph,nodes):
 ids=b.plan.space_ids;n=len(ids);vn={v['id']:v['kind'] for v in graph['virtual_nodes']};vkeys=sorted(vn);ii={k:i for i,k in enumerate(ids+tuple(vkeys))};size=len(ii)
 weights=np.zeros((size,size),np.float32);direct={}
 for e in graph['room_edges']:
  a,z=ii[e['source']],ii[e['target']]
  for r in e['relations']:
   kind=r['type'].replace('legacy_','');val=CONF[r['confidence']]
   direct[a,z,T.RIX['room:'+kind]]=val;direct[z,a,T.RIX['room:'+kind]]=val
   weights[a,z]=weights[z,a]=max(weights[a,z],val)
 for e in graph['hierarchy_edges']:
  a,z=ii[e['source']],ii[e['target']];r=e['type'];val=CONF[e['confidence']]
  if a<n and z>=n:
   k={'named_department_intent':'department','zone':'zone','role_intent':'role'}[vn[e['target']]]
   direct[a,z,T.RIX[k+':room_to_group']]=val;direct[z,a,T.RIX[k+':group_to_room']]=val
  elif a>=n and z>=n:
   if r in T.VIRTUAL:direct[a,z,T.RIX['virtual:'+r+':forward']]=val;direct[z,a,T.RIX['virtual:'+r+':reverse']]=val
   else:direct[a,z,T.RIX['membership:up']]=val;direct[z,a,T.RIX['membership:down']]=val
  else:raise ValueError('invalid hierarchy')
  weights[a,z]=weights[z,a]=max(weights[a,z],val)
 src,dst,rid,w,has=b.pair_features.typed
 assert set(direct)==set(zip(src.tolist(),dst.tolist(),rid.tolist()))
 confidence=torch.tensor([direct[a,z,r] for a,z,r in zip(src.tolist(),dst.tolist(),rid.tolist())],dtype=torch.float32)
 A=(weights>0).astype(np.float32);all_deg=A.sum(1);real_deg=A[:n,:n].sum(1)
 feat=[];kinds=[list(range(n)),[ii[k] for k,v in vn.items() if v=='named_department_intent'],[ii[k] for k,v in vn.items() if v=='role_intent'],[ii[k] for k,v in vn.items() if v in ('zone','board')]]
 for js in kinds:
  mat=A[:n,js];co=mat@mat.T
  feat.extend(co>=x for x in (1,2,4))
 W=weights[:n]/np.sqrt(1+all_deg[None,:]);mass=W@W.T
 feat.extend(mass>=x for x in (.05,.2,.5));feat.extend((weights[:n,:n]>0,weights[:n,:n]>=.5))
 for deg,thresholds in ((real_deg,(1,3,8)),(all_deg[:n],(2,5,12))):
  lo=np.minimum.outer(deg,deg);hi=np.maximum.outer(deg,deg)
  feat.extend((lo>=thresholds[0],lo>=thresholds[1],hi>=thresholds[2]))
 ns={r['space_id']:r for r in nodes};types=np.array([ns[k]['type'] for k in ids]);clin=np.isin(types,list(CLINICAL));sup=np.isin(types,list(SUPPORT));circ=np.isin(types,list(CIRC)|set()) if False else np.isin(types,list(CIRC)+['hall'])
 feat.extend(((types[:,None]==types[None,:])&(types[:,None]!='unknown'),(clin[:,None]&sup[None,:])|(sup[:,None]&clin[None,:]),(clin[:,None]&circ[None,:])|(circ[:,None]&clin[None,:]),clin[:,None]&clin[None,:]))
 local=np.stack(feat,axis=2).astype(np.uint8);assert local.shape==(n,n,len(NAMES));assert np.array_equal(local,local.transpose(1,0,2));assert np.isin(local,[0,1]).all()
 ctx=LocalContext(np.concatenate([b.pair_features.bits.numpy(),local],axis=-1));ctx.typed=b.pair_features.typed;ctx.confidence=confidence;ctx.degree=torch.tensor(all_deg,dtype=torch.float32);ctx.local=local
 return replace(b,pair_features=ctx),{'real':n,'virtual':size-n,'relation_edges':len(src),'confidence':dict(Counter(float(x) for x in confidence)),'active_bits':[float(local[:,:,i].mean()) for i in range(len(NAMES))]}
class LocalNet(OLD.Net):
 def __init__(self,dims,width,graph):
  super().__init__(dims,width,False);self.local_graph=graph
  if graph:
   self.relation_logits=nn.Parameter(torch.zeros((2,len(T.RT))))
   self.node_gate=nn.Parameter(torch.full((2,),-2.))
   self.pair_gate=nn.Linear(len(NAMES),1);nn.init.zeros_(self.pair_gate.weight);nn.init.zeros_(self.pair_gate.bias)
 def agg(self,h,ctx,layer):
  src,dst,rid,w,has=ctx.typed
  if not len(src):return h
  strength=w*ctx.confidence/(1+ctx.degree[src]/4).sqrt()
  norm=torch.zeros(len(h),dtype=h.dtype);norm.index_add_(0,dst,strength)
  scale=2*torch.sigmoid(self.relation_logits[layer,rid])
  y=torch.zeros_like(h);y.index_add_(0,dst,h[src]*(strength*scale)[:,None]);y=y/norm.clamp_min(1e-8)[:,None]
  y=torch.where(has[:,None],y,h)
  gate=torch.sigmoid(self.node_gate[layer])*norm.clamp(max=1)/(1+ctx.degree/8).sqrt()
  return (1-gate[:,None])*h+gate[:,None]*y
 def encode(self,features,adjacency):
  _,ctx=adjacency;h=self.first(features).relu();selfh=self.second(h)
  if not self.local_graph:return selfh,selfh,ctx
  z=self.agg(h,ctx,0);z=self.second(z);z=self.agg(z,ctx,1);return selfh,z,ctx
 def score_pairs(self,encoding,pairs):
  hs,hg,ctx=encoding;bits=ctx.select(pairs)
  if self.local_graph:
   a=torch.sigmoid(self.pair_gate(bits[:,-len(NAMES):]));left,right=((1-a[:,None])*hs[pairs]+a[:,None]*hg[pairs]).unbind(dim=1)
  else:left,right=hs[pairs].unbind(dim=1)
  return self.decode(torch.cat(((left-right).abs(),left*right,bits),dim=-1)).squeeze(-1)
def data_for(ds,sets,meta,index):
 tr=sets['train'];groups={ds.source_group(i) for i in tr};h=hist_by_source(tr,{i:meta[i]['nodes'] for i in tr},{i:meta[i]['original'] for i in tr},ds)
 gh=[(meta[i]['p'],ds.source_group(i),meta[i]['geo']) for i in tr];oh=[(meta[i]['p'],ds.source_group(i),meta[i]['org']) for i in tr]
 allg=OLD.hist_fit(gh);allo=ORG.profile_fit(oh);alls=fitted(h)
 crossg={g:OLD.hist_fit([r for r in gh if r[1]!=g]) for g in groups};crosso={g:ORG.profile_fit([r for r in oh if r[1]!=g]) for g in groups};crosss={g:fitted(h,g) for g in groups}
 out={};orig={};diag={}
 for split,ids in sets.items():
  out[split]=[];orig[split]=[];diag[split]={}
  for i in ids:
   r=meta[i];p=r['p'];g=ds.source_group(i);gg=crossg[g] if split=='train' else allg;oo=crosso[g] if split=='train' else allo;ss=crosss[g] if split=='train' else alls
   ff=OLD.hist_features(p,gg);org=ORG.profile(p,oo);b,_=ORG.hierarchical(p,ff,org,r['nodes'],ss,index);graph,en=graph_v2(r['nodes'],r['nodes'],ss);b,typed=T.make_typed(b,graph);orig[split].append(b)
   bb,d=enrich(b,graph,en);out[split].append(bb);diag[split][i]=d
 return out,orig,diag
def qa(k,old,new):
 # archive truth/ordered complete pool matching for all outer, old model score restore for one validation/outer sample but only as reproduction.
 for a,b in zip(old['test'],new['test'],strict=True):
  assert torch.equal(a.candidates(),b.candidates()) and torch.equal(a.labels,b.labels) and torch.equal(a.pairs,b.pairs)
  assert torch.equal(a.features,b.features) and torch.equal(a.pair_features.bits,b.pair_features.bits[:,:,:20])
 b=next(x for x in new['val'] if len(x.pair_features.typed[0]));dim=b.features.shape[1];width=b.pair_features.bits.shape[-1]
 torch.manual_seed(SEEDS[0]);m=LocalNet(dim,width,False);torch.manual_seed(SEEDS[0]);g=LocalNet(dim,width,True)
 assert torch.equal(m.first.weight,g.first.weight) and torch.equal(m.decode[0].weight,g.decode[0].weight)
 with torch.no_grad():
  p=b.candidates();assert torch.allclose(g(b.features,b.graph_for(g),p),g(b.features,b.graph_for(g),p.flip(1)),atol=1e-7,rtol=1e-6)
  ctx=b.pair_features;t=ctx.typed;zero=torch.empty(0,dtype=torch.long);ctx.typed=(zero,zero,zero,torch.empty(0),torch.zeros(len(b.features),dtype=torch.bool));assert torch.allclose(g(b.features,b.graph_for(g),p),m(b.features,b.graph_for(m),p),atol=1e-7,rtol=1e-6);ctx.typed=t
  delta=float((g(b.features,b.graph_for(g),p)-m(b.features,b.graph_for(m),p)).abs().max());assert delta>1e-9
 # Original archived candidate/score exactly reconstruct on one actual heldout sample, no selection.
 q=old['test'][0];model=T.Typed(q.features.shape[1],20,'typed_residual_fixed');f=TBASE/f'fold{k}'/f'typed_residual_fixed_{SEEDS[0]}.pt';model.load_state_dict(torch.load(f,map_location='cpu',weights_only=True));model.eval()
 with torch.no_grad():pair,logit=score_candidate_chunks(model,q)
 ar=np.load(f.with_suffix('.npz'),allow_pickle=False);sid=q.plan.sample_id;assert np.array_equal(ar[sid+'_pairs'],pair.numpy());assert np.array_equal(ar[sid+'_labels'],candidate_labels(q,pair.numpy()));err=float(np.max(np.abs(ar[sid+'_scores']-logit.numpy())));assert err<=1e-6
 return dict(sample=b.plan.sample_id,dims=dim,pair_width=width,endpoint_swap=True,empty_graph_matches_MLP=True,propagation_max_delta=delta,old_checkpoint_replay_sample=sid,old_checkpoint_max_delta=err,parameters={a:sum(p.numel() for p in model.parameters()) for a,model in [('local_MLP',m),('local_GCN',g)]})
def score(model,bats,ds,path):
 with torch.inference_mode():return OLD.score(model,bats,ds,path)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--seeds',default=','.join(map(str,SEEDS)));ap.add_argument('--qa-only',action='store_true');args=ap.parse_args()
 out=Path(args.out);out.mkdir(parents=True,exist_ok=False);torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json');ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[]);meta={p.sample_id:ORG.load(p,index,ds) for p in ps}
 base=read_json(BASE/'manifest.json');assert base['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 fs=base['outer_folds'];write(out/'manifest.json',dict(counts=base['counts'],outer_folds=fs,seeds=SEEDS,config=CFG,models=MODES,feature_names=NAMES,code_sha=sha(Path(__file__)),protocol_sha=sha(HERE/'PROTOCOL.md'),base_manifest_sha=sha(BASE/'manifest.json'),source=ds.split_sha256))
 for k in map(int,args.folds.split(',')):
  sets={'test':fs[k],'val':fs[(k+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))}
  group={a:{ds.source_group(i) for i in ids} for a,ids in sets.items()};assert not any(group[a]&group[b] for a,b in [('train','val'),('train','test'),('val','test')])
  # Pure proxy leakage test on validation: modify all nonwhitelisted target fields and labels before local graph construction.
  i=sets['val'][0];rs=meta[i]['nodes'];hist=hist_by_source(sets['train'],{j:meta[j]['nodes'] for j in sets['train']},{j:meta[j]['original'] for j in sets['train']},ds);st=fitted(hist)
  clean,_=graph_v2(rs,rs,st);mut=[r|dict(geometry=['fake'],actual_edges=['fake'],observed_region_ids=['fake'],primary_organization_id='fake') for r in rs];alter,_=graph_v2(mut,mut,st);assert clean==alter
  data,orig,diag=data_for(ds,sets,meta,index);check=qa(k,orig,data);check['forbidden_target_perturbation_invariance']=True
  folder=out/f'fold{k}';folder.mkdir();write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check,flush=True)
  if args.qa_only:continue
  tr,va,te=(data[s] for s in ('train','val','test'));rank=ValidationRanking(va);results={}
  for seed in map(int,args.seeds.split(',')):
   for function in MODES:
    torch.manual_seed(seed);model=LocalNet(tr[0].features.shape[1],tr[0].pair_features.bits.shape[-1],function.endswith('GCN'))
    t=time.monotonic();epoch,history=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{function}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'))
    r=dict(best_epoch=epoch,history=history,val=score(model,va,ds,None),outer=score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),seconds=round(time.monotonic()-t,3),parameters=sum(p.numel() for p in model.parameters()))
    if function.endswith('GCN'):
     r['gates']=torch.sigmoid(model.node_gate.detach()).tolist();r['relation_scales']=(2*torch.sigmoid(model.relation_logits.detach())).tolist()
     # conservative ablation uses zero graph propagation, but same local structural pair bits; not a new trained model.
     states=[b.pair_features.typed for b in te]
     for b in te:
      zero=torch.empty(0,dtype=torch.long);b.pair_features.typed=(zero,zero,zero,torch.empty(0),torch.zeros(len(b.features),dtype=torch.bool))
     r['empty_graph_control']=score(model,te,ds,None)
     for b,s in zip(te,states):b.pair_features.typed=s
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),'seconds',r['seconds'],flush=True)
  write(folder/'complete.json',dict(count=len(results)))
 write(out/'complete.json',dict(folds=args.folds,seeds=args.seeds,qa_only=args.qa_only))
if __name__=='__main__':main()
