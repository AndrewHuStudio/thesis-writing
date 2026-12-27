"""Four-arm typed propagation study, replay exact H design-proxy inputs."""
from pathlib import Path
import argparse,hashlib,importlib.util,sys,json
from dataclasses import replace
from collections import Counter,defaultdict
import numpy as np
import torch
from torch import nn
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
def importfile(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
ORG=importfile('organization_previous',ROOT/'experiments'/'organization-v1-training'/'experiment.py')
OLD=ORG.OLD
from training.data import ResearchDataset,read_json,DATASET
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import candidate_labels
from build_v2 import hist_by_source,fitted,graph_v2
SEEDS=ORG.SEEDS;CFG=ORG.CFG
MODES=('self_only','typed','typed_residual_fixed','typed_residual_gate')
ROOM=('local','business','circulation','clinical_workflow','public_service','staff_support','logistics')
VIRTUAL=('clinical_workflow','public_service','circulation','staff_support','logistics')
RT=tuple(['room:'+r for r in ROOM]+[f'{a}:{d}' for a in ('department','zone','role') for d in ('room_to_group','group_to_room')]+['membership:up','membership:down']+[f'virtual:{r}:{d}' for r in VIRTUAL for d in ('forward','reverse')])
RIX={r:i for i,r in enumerate(RT)}
BASE=ROOT/'experiments'/'organization-v1-training'/'run01'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
def make_typed(b,graph):
 ids=b.plan.space_ids;n=len(ids);room={r:i for i,r in enumerate(ids)}
 vn={v['id']:v['kind'] for v in graph['virtual_nodes']};vi={k:n+j for j,k in enumerate(sorted(vn))}
 idx=room|vi;direct=set()
 def send(a,c,r):
  assert a!=c and r in RIX
  direct.add((idx[a],idx[c],RIX[r]))
 for e in graph['room_edges']:
  a,c=e['source'],e['target']
  for q in e['relations']:
   r=q['type'].replace('legacy_','')
   if r not in ROOM:raise ValueError(r)
   send(a,c,'room:'+r);send(c,a,'room:'+r)
 for e in graph['hierarchy_edges']:
  a,c=e['source'],e['target'];r=e['type']
  if a in room and c in vi:
   kind={'named_department_intent':'department','zone':'zone','role_intent':'role'}[vn[c]]
   send(a,c,kind+':room_to_group');send(c,a,kind+':group_to_room')
  elif c in room and a in vi:
   kind={'named_department_intent':'department','zone':'zone','role_intent':'role'}[vn[a]]
   send(c,a,kind+':room_to_group');send(a,c,kind+':group_to_room')
  elif a in vi and c in vi:
   if r in VIRTUAL:
    send(a,c,'virtual:'+r+':forward');send(c,a,'virtual:'+r+':reverse')
   else:
    send(a,c,'membership:up');send(c,a,'membership:down')
  else:raise ValueError('unexpected hierarchy edge')
 # Relation union = prior H adjacency (undirected normalized); no extra graph edges.
 observed={(a,c) for a,c,r in direct}
 aa=b.adjacency.numpy();actual=set(map(tuple,np.argwhere((aa>0)&~np.eye(len(aa),dtype=bool))))
 assert observed==actual,(b.plan.sample_id,len(observed),len(actual))
 sorted_edges=sorted(direct)
 if sorted_edges:
  e=np.array(sorted_edges,dtype=np.int64);src,dst,rid=e.T
  deg=Counter(zip(dst,rid));active=Counter(v for v,_ in deg)
  w=np.array([1/(deg[(j,r)]*active[j]) for j,r in zip(dst,rid)],np.float32)
  sums=np.bincount(dst,weights=w,minlength=len(aa));has=sums>0;assert np.allclose(sums[has],1)
 else:
  src=dst=rid=np.array([],np.int64);w=np.array([],np.float32);has=np.zeros(len(aa),bool)
 b.pair_features.typed=(torch.from_numpy(src),torch.from_numpy(dst),torch.from_numpy(rid),torch.from_numpy(w),torch.from_numpy(has))
 return b,dict(Counter(RT[r] for _,_,r in direct))
class Typed(OLD.Net):
 def __init__(self,dims,width,mode):
  super().__init__(dims,width,False);self.mode=mode
  self.relation_logits=nn.Parameter(torch.zeros((2,len(RT))))
  if mode=='typed_residual_gate':self.gate_logits=nn.Parameter(torch.full((2,),-2.))
 def alpha(self,i):
  if self.mode=='typed_residual_gate':return torch.sigmoid(self.gate_logits[i])
  return torch.tensor(1/(1+np.exp(2)),dtype=torch.float32)
 def agg(self,h,ctx,layer):
  src,dst,rid,w,has=ctx.typed
  # channelwise relation-balanced incoming mean: shared transform, learned scalar per family.
  scale=2*torch.sigmoid(self.relation_logits[layer,rid])
  y=torch.zeros_like(h); y.index_add_(0,dst,h[src]*(w*scale)[:,None])
  y=torch.where(has[:,None],y,h)
  if self.mode=='typed':return y
  a=self.alpha(layer);return (1-a)*h+a*y
 def encode(self,features,adjacency):
  _,ctx=adjacency
  h=self.first(features).relu()
  h=self.agg(h,ctx,0)
  h=self.second(h)
  h=self.agg(h,ctx,1)
  return h,ctx
def data_for(ds,sets,meta,index):
 tr=sets['train'];groups={ds.source_group(i) for i in tr}
 gr={sid:meta[sid]['nodes'] for sid in tr};ori={sid:meta[sid]['original'] for sid in tr}
 hist=hist_by_source(tr,gr,ori,ds)
 gh=[(meta[i]['p'],ds.source_group(i),meta[i]['geo']) for i in tr];oh=[(meta[i]['p'],ds.source_group(i),meta[i]['org']) for i in tr]
 allg=OLD.hist_fit(gh);allo=ORG.profile_fit(oh);allsem=fitted(hist)
 crossg={g:OLD.hist_fit([r for r in gh if r[1]!=g]) for g in groups};crosso={g:ORG.profile_fit([r for r in oh if r[1]!=g]) for g in groups};crosss={g:fitted(hist,g) for g in groups}
 result={};diag={}
 for split,ids in sets.items():
  result[split]=[];diag[split]={}
  for i in ids:
   r=meta[i];p=r['p'];g=ds.source_group(i);gg=crossg[g] if split=='train' else allg;oo=crosso[g] if split=='train' else allo;ss=crosss[g] if split=='train' else allsem
   ff=OLD.hist_features(p,gg);org=ORG.profile(p,oo)
   b,d=ORG.hierarchical(p,ff,org,r['nodes'],ss,index)
   graph,_=graph_v2(r['nodes'],r['nodes'],ss)
   b,counts=make_typed(b,graph)
   result[split].append(b);diag[split][i]=d|{'directed_relation_edges':counts}
 return result,diag
def qa(k,batches):
 f=BASE/f'fold{k}'/'hierarchical_MLP_20261207.npz';old=np.load(f,allow_pickle=False)
 for b in batches['test']:
  i=b.plan.sample_id;p=b.candidates().numpy()
  assert np.array_equal(p,old[i+'_pairs']) and np.array_equal(candidate_labels(b,p),old[i+'_labels']) and np.array_equal(np.array(b.plan.space_ids),old[i+'_ids'])
 b=next(x for x in batches['val'] if len(x.pair_features.typed[0]))
 width=b.pair_features.bits.shape[-1];dims=b.features.shape[1]
 torch.manual_seed(SEEDS[0]);selfn=OLD.Net(dims,width,False)
 torch.manual_seed(SEEDS[0]);m=Typed(dims,width,'typed_residual_gate')
 assert torch.equal(selfn.first.weight,m.first.weight) and torch.equal(selfn.second.weight,m.second.weight)
 params={'self_only':sum(p.numel() for p in selfn.parameters()),'typed':sum(p.numel() for p in Typed(dims,width,'typed').parameters()),'typed_residual_fixed':sum(p.numel() for p in Typed(dims,width,'typed_residual_fixed').parameters()),'typed_residual_gate':sum(p.numel() for p in m.parameters())}
 with torch.no_grad():
  ctx=b.graph_for(m);pairs=b.candidates()
  assert torch.allclose(m(b.features,ctx,pairs),m(b.features,ctx,pairs.flip(1)),atol=1e-7,rtol=1e-6)
  save=b.pair_features.typed;ids=torch.empty(0,dtype=torch.long);ws=torch.empty(0,dtype=torch.float32);has=torch.zeros(len(b.features),dtype=torch.bool)
  b.pair_features.typed=(ids,ids,ids,ws,has)
  assert torch.allclose(m(b.features,ctx,pairs),selfn(b.features,ctx,pairs),atol=1e-7,rtol=1e-6)
  b.pair_features.typed=save
  assert (m(b.features,ctx,pairs)-selfn(b.features,ctx,pairs)).abs().max()>1e-8
 return {'sample':b.plan.sample_id,'typed_edge_union_matches_H':True,'outer_pairs_labels_ids_same_as_archive':True,'no_neighbors_matches_self':True,'endpoint_swap':True,'parameter_counts':params}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['qa','run']);ap.add_argument('--out',required=True);args=ap.parse_args()
 out=Path(args.out);out.mkdir(parents=True,exist_ok=False);torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json');ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[])
 meta={p.sample_id:ORG.load(p,index,ds) for p in ps};m=read_json(BASE/'manifest.json');fs=m['outer_folds']
 assert m['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 manifest={'base_manifest_sha':sha(BASE/'manifest.json'),'base_summary_sha':sha(BASE/'summary.json'),'counts':m['counts'],'seeds':SEEDS,'config':CFG,'outer_folds':fs,'relations':RT,'modes':MODES,'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md')}
 write(out/'manifest.json',manifest);print('BASE INPUT HASHES MATCH',m['counts'],flush=True)
 for k in range(5):
  v=(k+1)%5;sets={'test':fs[k],'val':fs[v],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,v)],[]))}
  d,diag=data_for(ds,sets,meta,index);check=qa(k,d)
  folder=out/f'fold{k}';folder.mkdir();write(folder/'data.json',{'sets':sets,'qa':check,'graph':diag});print('QA',k,check,flush=True)
  if args.mode=='qa':continue
  rank=ValidationRanking(d['val']);results={}
  tr,va,te=(d[s] for s in ('train','val','test'))
  for mode in MODES:
   for seed in SEEDS:
    torch.manual_seed(seed);dims=tr[0].features.shape[1];width=tr[0].pair_features.bits.shape[-1]
    model=OLD.Net(dims,width,False) if mode=='self_only' else Typed(dims,width,mode)
    e,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{mode}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'))
    r={'best_epoch':e,'history':h,'val':OLD.score(model,va,ds),'outer':OLD.score(model,te,ds,folder/(key+'.npz')),'checkpoint_sha':sha(folder/(key+'.pt')),'prediction_sha':sha(folder/(key+'.npz')),'parameters':sum(p.numel() for p in model.parameters())}
    if mode=='self_only':
     prev=read_json(BASE/f'fold{k}'/'results.json')[f'hierarchical_MLP_{seed}']
     assert e==prev['best_epoch'] and abs(r['outer']['overall']['recall']-prev['outer']['overall']['recall'])<1e-10
     r['original_mlp_reproduced']=True
    else:
     r['relation_scales']=(2*torch.sigmoid(model.relation_logits.detach())).tolist()
     if mode!='typed':r['propagation_gates']=[float(model.alpha(i).detach()) for i in range(2)]
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,e,round(r['outer']['overall']['recall'],6),r.get('propagation_gates'),flush=True)
  write(folder/'complete.json',{'count':len(results)})
 write(out/'complete.json',{'folds':5,'mode':args.mode})
if __name__=='__main__':main()

