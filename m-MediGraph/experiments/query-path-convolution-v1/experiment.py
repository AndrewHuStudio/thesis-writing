"""Controlled node semantic encoding ablation: 74 archived / 62 one-hot / learned 28."""
from pathlib import Path
import sys,json,hashlib,importlib.util,argparse,time
from dataclasses import replace
from collections import Counter
import numpy as np
import torch
from torch import nn
HERE=Path(__file__).resolve().parent;E=HERE.parent;ROOT=HERE.parents[1];sys.path.insert(0,str(ROOT))
def imp(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
C=imp('courtyard_control_62',E/'courtyard-corrected-v1/experiment.py');X=C.X
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import score_candidate_chunks,candidate_labels
from training.data import read_json
SEEDS=C.SEEDS;CFG=C.CFG;BASE=E/'courtyard-corrected-v1/run01'
MAIN=('Onehot62MLP','Onehot62GCN','Embed28MLP','Embed28GCN');SENS=('Cap28MLP','Cap28GCN')
DIMS={'Onehot62':153,'Embed28':119,'Cap28':119};SEM={'Onehot62':62,'Embed28':28,'Cap28':28}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
S=imp('semantic_path_baseline',E/'semantic-encoding-62-28-v1/experiment.py')
SEMBASE=E/'semantic-encoding-62-28-v1/run01'
MAIN=('QueryPath','PathMLP','NoPathMLP');SENS=()
DIMS={a:153 for a in MAIN};SEM={a:62 for a in MAIN}
from scipy import sparse
from shapely import make_valid
from shapely.geometry import Polygon
import math
REL=X.T.RT;GEO=list(range(74,90))+list(range(94,98))
CHANNELS=('room','specific_dept_role','zone_board','all')
def compactness_qa(meta):
 count=Counter();err=0.
 for sid,r in meta.items():
  raw=read_json(X.ORG.INTEG/sid/'integrated.json');rooms={z['space_id']:z for z in raw['rooms']}
  for i,room in enumerate(r['p'].space_ids):
   a=r['geo'][i,2]
   if not np.isfinite(a):count['missing']+=1;continue
   geom=Polygon(rooms[room]['geometry']['polygon_px'])
   if not geom.is_valid:geom=make_valid(geom)
   assert geom.length>0 and geom.area>0
   independent=4*math.pi*geom.area/(geom.length*geom.length)
   assert 0<independent<=1+1e-8 and 0<a<=1
   err=max(err,abs(a-min(1.,independent)));count['verified']+=1
 assert err<1e-10 and count['missing']+count['verified']==10356
 return dict(count)|{'max_delta':err,'source':'integrated polygon_px recomputed in clean shape(), not stale exported compactness field'}
def build_paths(b):
 ctx=b.pair_features;src,dst,rid,w,has=ctx.typed;n=len(b.plan.space_ids);V=len(b.features)
 a=src.numpy();c=dst.numpy();r=np.array([REL[i] for i in rid.tolist()]);conf=ctx.confidence.numpy()
 geo=b.features[:n,GEO].numpy().reshape(n,5,4);code=geo.argmax(2)
 # Prior geometry binned from train-source medians only. Attenuate inconsistent real-real estimates, never fabricate edge.
 atten=np.ones(len(a),np.float32);real=(a<n)&(c<n)
 if real.any():
  aa,cc=code[a[real]],code[c[real]];valid=(aa!=3)&(cc!=3);total=valid.sum(1)
  f=np.divide(((aa==cc)&valid).sum(1),total,out=np.ones_like(total,dtype=np.float64),where=total>0)
  atten[real]=.75+.25*f
 room=np.array([z.startswith('room:') for z in r],dtype=bool)
 specific=np.array([z.startswith(('department:','role:')) for z in r],dtype=bool)
 broad=np.array([z.startswith(('zone:','membership:','virtual:')) for z in r],dtype=bool)
 mats=[]
 for mask in (room,room|specific,broad,np.ones(len(a),bool)):
  # Multiple types between a pair are pooled by max confidence; symmetric strength prevents endpoint-order dependence.
  edges={}
  for i,j,v in zip(a[mask],c[mask],(conf*atten)[mask],strict=True):edges[int(i),int(j)]=max(edges.get((int(i),int(j)),0.),float(v))
  if not edges:
   mats.extend([np.zeros((n,n),np.float32) for hop in range(3)]);continue
  ij=np.asarray(list(edges),np.int64);values=np.asarray(list(edges.values()),np.float32)
  A=sparse.csr_matrix((values,(ij[:,0],ij[:,1])),shape=(V,V))
  asym=A-A.T;assert asym.nnz==0 or np.max(np.abs(asym.data))<1e-6
  degree=np.asarray((A>0).sum(1)).ravel();d=sparse.diags(1/np.sqrt(1+degree).astype(np.float32));A=(d@A@d).tocsr()
  walk=A
  for hop in range(3):
   m=walk[:n,:n].toarray();m=(m+m.T)*.5;np.fill_diagonal(m,0)
   # Log compress path mass and do not treat walks as direct access; high-degree paths are weak.
   mats.append(np.log1p(8*m).astype(np.float32))
   if hop<2:walk=(walk@A).tocsr()
 path=np.stack(mats,axis=-1);assert np.isfinite(path).all() and (path>=0).all() and np.array_equal(path,path.transpose(1,0,2))
 ctx.query_paths=torch.from_numpy(path)
 return path
def path_stats(b,path):
 n=len(b.plan.space_ids);pair=b.candidates().numpy();labels=candidate_labels(b,pair);vec=path[pair[:,0],pair[:,1]]
 by={}
 for name,idx in [(c,list(range(i*3,i*3+3))) for i,c in enumerate(CHANNELS)]+[('any',list(range(12)))]:
  v=vec[:,idx];hit=(v>0).any(1);strong=(v>.1).any(1);z={}
  for tag,m in [('positive',labels==1),('reviewed_negative',labels==0),('unknown',labels<0),('all',np.ones(len(labels),bool))]:
   z[tag]={'count':int(m.sum()),'reachable':int((m&hit).sum()),'strong':int((m&strong).sum()),'mass_sum':float(v[m].max(1).sum()) if m.any() else 0.}
  by[name]=z
 return {'sample':b.plan.sample_id,'rooms':n,'max_degree':float(b.pair_features.degree.max()),'direct_positive':int(((labels==1)&(vec[:,0]>0)).sum()),'two_or_three_room_specific_positive':int(((labels==1)&(vec[:,1:6]>0).any(1)).sum()),'paths':by}
class QueryNet(nn.Module):
 uses_pair_features=True
 def __init__(self,arm):
  super().__init__();self.arm=arm
  self.first=nn.Linear(153,64);self.second=nn.Linear(64,64)
  self.query=nn.Linear(64+20,12);self.decode=nn.Sequential(nn.Linear(128+47+36,64),nn.ReLU(),nn.Linear(64,1))
 def encode(self,features,adjacency):
  a,b,c=S.categoricals(features);z=torch.cat((a,b,c,features[:,74:]),dim=1);assert z.shape[1]==153
  h=self.second(self.first(z).relu());q=torch.sigmoid(self.query(torch.cat((h,features[:,GEO]),dim=1)))
  return h,q,adjacency[1]
 def score_pairs(self,encoding,pairs):
  h,q,ctx=encoding;left,right=h[pairs].unbind(1);ql,qr=q[pairs].unbind(1)
  # Query source and target own 12 learned gates. Product is endpoint-invariant. Both comparators receive the same query head.
  affinity=ql*qr;diff=(ql-qr).abs();raw=ctx.query_paths[pairs[:,0],pairs[:,1]]
  if self.arm=='NoPathMLP':raw=torch.zeros_like(raw)
  # Add the same raw path features to both graph-bearing arms. Only the conditioned interaction differs.
  extra=diff+(raw*(.5+2*affinity) if self.arm=='QueryPath' else raw)
  return self.decode(torch.cat(((left-right).abs(),left*right,ctx.select(pairs),affinity,raw,extra),dim=1)).squeeze(-1)
 def forward(self,features,adjacency,pairs):return self.score_pairs(self.encode(features,adjacency),pairs)
def mk(a):return QueryNet(a)
def qa(data,k):
 result={};baseline={}
 for split,bats in data.items():
  result[split]=[]
  for b in bats:result[split].append(path_stats(b,build_paths(b)))
 for b in data['test']:
  sid=b.plan.sample_id;ij=b.candidates().numpy()
  with np.load(SEMBASE/f'fold{k}'/f'Onehot62MLP_{SEEDS[0]}.npz',allow_pickle=False) as arc:
   assert np.array_equal(ij,arc[sid+'_pairs']) and np.array_equal(candidate_labels(b,ij),arc[sid+'_labels']) and np.array_equal(np.array(b.plan.space_ids),arc[sid+'_ids'])
 q=next((b for b in data['test'] if b.plan.sample_id=='30'),data['test'][0]);params={}
 for name in ('Onehot62MLP','Onehot62GCN'):
  m=S.mk(name);p=SEMBASE/f'fold{k}'/f'{name}_{SEEDS[0]}.pt';m.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));m.eval()
  with torch.inference_mode():
   _,scores=score_candidate_chunks(m,q)
   with np.load(p.with_suffix('.npz'),allow_pickle=False) as arc:
    diff=float(np.abs(scores.numpy()-arc[q.plan.sample_id+'_scores']).max());assert diff<=1e-6
  baseline[name]={'sample':q.plan.sample_id,'max_delta':diff}
 b=next(b for b in data['val'] if b.pair_features.query_paths.count_nonzero());ij=b.candidates()
 for a in MAIN:
  torch.manual_seed(SEEDS[0]);m=mk(a);m.eval();params[a]=sum(p.numel() for p in m.parameters())
  with torch.no_grad():
   s=m(b.features,b.graph_for(m),ij);assert torch.allclose(s,m(b.features,b.graph_for(m),ij.flip(1)),atol=1e-7,rtol=1e-6)
 torch.manual_seed(SEEDS[0]);g=mk('QueryPath');torch.manual_seed(SEEDS[0]);z=mk('NoPathMLP')
 with torch.no_grad():
  keep=b.pair_features.query_paths;b.pair_features.query_paths=torch.zeros_like(keep)
  assert torch.equal(g(b.features,b.graph_for(g),ij),z(b.features,b.graph_for(z),ij));b.pair_features.query_paths=keep
 assert len(set(params.values()))==1
 return {'param':params,'baseline_62_readback':baseline,'same_initial_weights_zero_path_matches_no_path':True,'endpoint_swap':True,'path_coverage':result}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True);out=Path(args.out)
 ds,idx,meta,fs,frozen,count=C.load_all();old=read_json(BASE/'manifest.json');assert old['counts']==count and fs==old['outer_folds'] and old['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 blocks=idx['blocks'];assert [(blocks[k]['start'],blocks[k]['stop']) for k in ('type','level','known','scope','functional_zone')]==[(0,42),(42,48),(48,49),(49,59),(59,74)]
 geometry=compactness_qa(meta);print('GEOMETRY',geometry,flush=True)
 m={'compactness_qa':geometry,'counts':count,'source_groups':len({ds.source_group(i) for i in meta}),'outer_folds':fs,'seeds':SEEDS,'config':CFG,'main':MAIN,'sensitivity':SENS,'sensitivity_seed':SEEDS[0],'baseline_reference':str(SEMBASE.relative_to(ROOT)),'semantic_baseline_manifest_sha':sha(SEMBASE/'manifest.json'),'base_manifest_sha':sha(BASE/'manifest.json'),'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'node_class_schema':{'type':blocks['type']['codes'],'level':blocks['level']['codes'],'zone':blocks['functional_zone']['codes'][:14]},'semantic_dims':SEM,'total_input_dims':DIMS,'other_features':91,'path_channels':CHANNELS,'path_dimensions':12,'historic_geometry_indices':GEO,'pair_features':47,'dependency_sha':{str(p.relative_to(ROOT)):sha(p) for p in [E/'courtyard-corrected-v1/experiment.py',E/'local-pair-propagation-v1/experiment.py',ROOT/'training/engine.py']}}
 if args.replay:assert read_json(out/'manifest.json')==json.loads(json.dumps(m))
 else:out.mkdir(parents=True,exist_ok=False);write(out/'manifest.json',m)
 print('COUNTS',count,flush=True)
 for k in map(int,args.folds.split(',')):
  sets={'test':fs[k],'val':fs[(k+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))}
  gg={a:{ds.source_group(i) for i in ids} for a,ids in sets.items()};assert not any(gg[a]&gg[b] for a,b in [('train','val'),('train','test'),('val','test')])
  data,orig,diag=X.data_for(ds,sets,meta,idx);check=qa(data,k);folder=out/f'fold{k}'
  tr,va,te=(data[s] for s in ('train','val','test'))
  if args.replay:
   b=next((b for b in te if b.plan.sample_id=='30'),te[0]);valid={}
   for arm in MAIN+SENS:
    key=f'{arm}_{SEEDS[0]}';model=mk(arm);p=folder/(key+'.pt');model.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));
    if arm!='NoGeomFrequency':model.eval()
    with torch.inference_mode():
     ij,sco=score_candidate_chunks(model,b);arc=np.load(p.with_suffix('.npz'),allow_pickle=False);sid=b.plan.sample_id;delta=float(np.max(np.abs(arc[sid+'_scores']-sco.numpy())));assert delta<=1e-6 and np.array_equal(ij.numpy(),arc[sid+'_pairs'])
     # Verify no target truth fed to encoder or decoder.
     bad=replace(b,plan=replace(b.plan,positive_pairs=(),negative_pairs=()),pairs=torch.empty((0,2),dtype=torch.long),labels=torch.empty(0));ij2,sco2=score_candidate_chunks(model,bad);assert torch.equal(ij,ij2) and torch.equal(sco,sco2)
     valid[key]={'sample':sid,'delta':delta,'label_mutation_invariant':True}
   write(folder/'readback.json',valid);print('REPLAY',k,valid,flush=True);continue
  folder.mkdir();write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check['param'],check['baseline_62_readback'],flush=True);rank=ValidationRanking(va)
  results={}
  for seed in SEEDS:
   for arm in MAIN+(SENS if seed==SEEDS[0] else ()):
    torch.manual_seed(seed);model=mk(arm);t=time.monotonic();epoch,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{arm}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'));r=dict(best_epoch=epoch,history=h,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),parameters=sum(p.numel() for p in model.parameters()) if arm!='NoGeomFrequency' else 0,seconds=round(time.monotonic()-t,2))
    if arm=='QueryPath':
     model.arm='NoPathMLP'
     r['same_weight_no_path']=X.score(model,te,ds,None)
     model.arm='PathMLP'
     r['same_weight_no_query_gate']=X.score(model,te,ds,None)
     model.arm='QueryPath'
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),r['seconds'],flush=True)
  write(folder/'complete.json',{'count':len(results)})
 if not args.replay:write(out/'complete.json',{'folds':args.folds,'seeds':SEEDS})
if __name__=='__main__':main()

