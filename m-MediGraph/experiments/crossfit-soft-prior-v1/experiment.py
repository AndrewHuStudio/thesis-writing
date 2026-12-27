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
S=imp('semantic_soft_prior',E/'semantic-encoding-62-28-v1/experiment.py')
SEMBASE=E/'semantic-encoding-62-28-v1/run01'
QBASE=E/'query-path-convolution-v1/run01'
MAIN=('SoftMLP','SoftGCN');SENS=()
DIMS={a:153 for a in MAIN};SEM={a:62 for a in MAIN}
from scipy import sparse
from scipy.special import expit
from scipy.optimize import minimize
import math
from collections import defaultdict
TRAFFIC={'corridor','hall','entrance','vestibule','vertical_core','waiting','registration','triage','service','pharmacy_counter'}
GEO=list(range(74,90))+list(range(94,98))
def compactness_qa(meta):
 vals=np.concatenate([r['geo'][:,2] for r in meta.values()])
 assert len(vals)==10356 and np.isfinite(vals).all() and ((vals>0)&(vals<=1)).all()
 return {'verified':len(vals),'min':float(vals.min()),'max':float(vals.max()),'source':'same independently verified corrected polygon shape() from earlier query-path experiment'}
def node62(x):
 a,b,c=S.categoricals(x);return torch.cat((a,b,c,x[:,74:]),dim=1)
def one_pair(x,ij):
 N=x.shape[1]+1;raw=x.argmax(1);k=np.where(x.sum(1)>0,raw,N-1);a,b=k[ij[:,0]],k[ij[:,1]];lo=np.minimum(a,b);hi=np.maximum(a,b)
 code=lo*(2*N-lo+1)//2+hi-lo;return sparse.csr_matrix((np.ones(len(ij),np.float64),(np.arange(len(ij)),code)),shape=(len(ij),N*(N+1)//2))
def static_case(r,index):
 p=r['p'];n=len(p.space_ids)
 # No historical fitting in first-stage inputs: only current design proxy+fixed literal rules; 0 geometry and organization bits.
 b,_=X.ORG.hierarchical(p,np.zeros((n,24),np.uint8),np.zeros((n,16),np.uint8),r['nodes'],{},index)
 g,en=X.graph_v2(r['nodes'],r['nodes'],{});b,_=X.T.make_typed(b,g);b,_=X.enrich(b,g,en)
 a,z,c=S.categoricals(b.features[:n]);x=torch.cat((a,z,c),dim=1).numpy().astype(np.float32)
 source={'ids':p.space_ids,'node62':x,'pairbits':b.pair_features.bits.numpy(),'pairs':b.pairs.numpy(),'labels':b.labels.numpy(),'types':[q['type'] for q in r['nodes']]}
 assert x.shape==(n,62) and source['pairbits'].shape==(n,n,47)
 return source
def phi(r,ij):
 x=r['node62'];a,b=x[ij[:,0]],x[ij[:,1]]
 base=np.concatenate([np.abs(a-b),a*b,r['pairbits'][ij[:,0],ij[:,1]]],axis=1)
 return sparse.hstack([sparse.csr_matrix(base,dtype=np.float64),one_pair(x[:,:42],ij),one_pair(x[:,42:48],ij),one_pair(x[:,48:62],ij)],format='csr')
def fit_proposal(static,ids):
 A=sparse.vstack([phi(static[i],static[i]['pairs']) for i in ids],format='csr')
 y=np.concatenate([static[i]['labels'] for i in ids]);assert set(np.unique(y))=={0,1}
 dim=A.shape[1];n=len(y)
 def objective(w):
  z=A@w[:-1]+w[-1];res=expit(z)-y;l=((np.logaddexp(0,z)-y*z).sum()/n+.0005*np.dot(w[:-1],w[:-1]))
  return float(l),np.r_[A.T@res/n+.001*w[:-1],res.mean()]
 fit=minimize(objective,np.zeros(dim+1),jac=True,method='L-BFGS-B',options={'maxiter':150,'ftol':1e-10,'gtol':1e-6})
 assert np.isfinite(fit.x).all();return fit.x,{'n_labeled':n,'n_positive':int(y.sum()),'dim':dim,'iterations':int(fit.nit),'converged':bool(fit.success),'loss':float(fit.fun),'message':str(fit.message)}
def predict(r,weights):
 n=len(r['ids']);ij=np.stack(np.triu_indices(n,1),axis=1);out=np.asarray(phi(r,ij)@weights[:-1]+weights[-1],np.float32);assert np.isfinite(out).all()
 return ij,out
def proposal(scores,ij,types,n):
 # Fixed 2N graph cap. Use top scored incident proposal for uncovered nodes, then high scores within role-adjusted degree cap.
 B=min(2*n,len(ij));degree=np.zeros(n,int);cap=np.array([max(12,2*math.ceil(math.sqrt(n))) if t in TRAFFIC else max(6,math.ceil(math.sqrt(n))) for t in types]);order=np.lexsort((np.arange(len(scores)),-scores));keep=np.zeros(len(scores),bool);edges=[]
 def take(k):
  a,b=ij[k]
  if keep[k] or len(edges)>=B or degree[a]>=cap[a] or degree[b]>=cap[b]:return
  keep[k]=True;edges.append(int(k));degree[a]+=1;degree[b]+=1
 for k in order:
  if len(edges)>=B or (degree>0).all():break
  a,b=ij[k]
  if not degree[a] or not degree[b]:take(k)
 for k in order:
  if len(edges)>=B:break
  take(k)
 assert len(edges)==B and (degree<=cap).all()
 return np.array(edges,int),degree
def crossfit(static,ds,sets,folder):
 folder.mkdir(exist_ok=True);tr=sets['train'];groups=sorted({ds.source_group(i) for i in tr},key=lambda g:hashlib.sha256(('softprior20261207:'+g).encode()).hexdigest());inner=[set(groups[j::3]) for j in range(3)];assert set.union(*inner)==set(groups)
 output={};records={};fitfiles={}
 for j,hold in enumerate(inner):
  train=[i for i in tr if ds.source_group(i) not in hold];test=[i for i in tr if ds.source_group(i) in hold];w,info=fit_proposal(static,train);name='inner'+str(j)
  np.save(folder/(name+'.npy'),w,allow_pickle=False);fitfiles[name]=dict(info,train_samples=train,train_sources=sorted({ds.source_group(i) for i in train}),held_samples=test,weight_sha=sha(folder/(name+'.npy')))
  for sid in test:
   assert ds.source_group(sid) not in fitfiles[name]['train_sources'];output[sid]=predict(static[sid],w);records[sid]=name
 w,info=fit_proposal(static,tr);name='outer_train';np.save(folder/(name+'.npy'),w,allow_pickle=False);fitfiles[name]=dict(info,train_samples=tr,train_sources=groups,held_samples=sets['test']+sets['val'],weight_sha=sha(folder/(name+'.npy')))
 for sid in sets['test']+sets['val']:
  assert ds.source_group(sid) not in groups;output[sid]=predict(static[sid],w);records[sid]=name
 assert set(output)==set(sum(sets.values(),[]))
 # Exact independent weights readback and mutated label independence. Stage1 never reads labels during prediction.
 sid=sets['test'][0];wj=np.load(folder/'outer_train.npy',allow_pickle=False);i,z=predict(static[sid],wj);alter=static[sid]|{'labels':np.zeros_like(static[sid]['labels'])};i2,z2=predict(alter,wj);assert np.array_equal(i,i2) and np.array_equal(z,z2) and np.array_equal(z,output[sid][1])
 payload={k:v for sid,(ij,sc) in output.items() for k,v in [(sid+'_pairs',ij),(sid+'_logits',sc)]}
 np.savez_compressed(folder/'crossfit_scores.npz',**payload)
 write(folder/'crossfit.json',{'models':fitfiles,'case_model':records,'prediction_sha':sha(folder/'crossfit_scores.npz'),'label_mutation_invariant':True,'readback_sample':sid,'inner_group_count':len(inner)})
 return output
def add_soft(b,raw,static):
 ij,scores=raw;n=len(b.plan.space_ids);assert np.array_equal(ij,b.candidates().numpy())
 pick,degree=proposal(scores,ij,static['types'],n);a,c=ij[pick].T
 w=expit(scores[pick]).astype(np.float32);A=sparse.csr_matrix((np.r_[w,w],(np.r_[a,c],np.r_[c,a])),shape=(n,n))
 mass=np.asarray(A.sum(1)).ravel();W=A.toarray();adj=(W>0).astype(np.float32);common=adj@adj.T;weighted=W@W.T
 ss=np.zeros((n,n),np.float32);ss[ij[:,0],ij[:,1]]=ss[ij[:,1],ij[:,0]]=np.clip(scores,-8,8)/8
 deg=degree.astype(np.float32);D=max(1,math.ceil(math.sqrt(n)));M=np.log1p(float(max(1,n)))
 # Common neighbor matrices exclude the queried direct edge because no self loops. Direct edge status/score is explicit and shared.
 q=np.stack([ss,adj,W,np.minimum.outer(deg,deg)/D,np.maximum.outer(deg,deg)/D,np.log1p(common)/M,np.log1p(weighted)/M,np.minimum.outer(mass,mass)/D],axis=-1)
 assert np.allclose(q,q.transpose(1,0,2)) and np.isfinite(q).all()
 ctx=b.pair_features;ctx.softbits=torch.from_numpy(q.astype(np.float32));ctx.proposal=(torch.tensor(np.r_[a,c]),torch.tensor(np.r_[c,a]),torch.tensor(np.r_[w,w]),torch.tensor(degree,dtype=torch.float32))
 labels=candidate_labels(b,ij);true=labels==1
 # Audit only; labels never used for proposal or model encoding.
 return {'sample':b.plan.sample_id,'rooms':n,'edge_budget':len(pick),'covered':int((degree>0).sum()),'max_degree':int(degree.max()),'positive':int(true.sum()),'proposal_positive':int(true[pick].sum()),'proposal_negative':int((labels[pick]==0).sum()),'proposal_unknown':int((labels[pick]<0).sum()),'twohop_true':int((true & (common[ij[:,0],ij[:,1]]>0)).sum()),'twohop_other':int(((labels!=1)&(common[ij[:,0],ij[:,1]]>0)).sum()),'source_independent_score':True}
class SoftNet(nn.Module):
 uses_pair_features=True
 def __init__(self,arm):
  super().__init__();self.arm=arm;self.first=nn.Linear(153,64);self.second=nn.Linear(64,64);self.msg=nn.Linear(64,64);self.gate=nn.Linear(55,1);self.decode=nn.Sequential(nn.Linear(128+55,64),nn.ReLU(),nn.Linear(64,1))
 def avg(self,h,src,dst,w):
  den=torch.zeros(len(h),dtype=h.dtype);den.index_add_(0,dst,w);out=torch.zeros_like(h);out.index_add_(0,dst,h[src]*w[:,None]);return torch.where((den>0)[:,None],out/den.clamp_min(1e-8)[:,None],h)
 def prop(self,h,ctx):
  if self.arm=='SoftMLP':return h
  a,b,r,w,has=ctx.typed;havg=self.avg(h,a,b,w*ctx.confidence/(1+ctx.degree[a]/4).sqrt())
  a,b,w,degree=ctx.proposal;soft=self.avg(h,a,b,w/(1+degree[a]/4).sqrt())
  return .7*h+.1*havg+.2*soft
 def encode(self,features,adjacency):
  _,ctx=adjacency;h=self.first(node62(features)).relu();base=self.second(h);z=self.msg(self.prop(h,ctx)).relu();z=self.second(self.prop(z,ctx));return base,z,ctx
 def score_pairs(self,encoding,pairs):
  a,z,ctx=encoding;bit=torch.cat((ctx.select(pairs),ctx.softbits[pairs[:,0],pairs[:,1]]),dim=1);gate=torch.sigmoid(self.gate(bit));left,right=((1-gate[:,None])*a[pairs]+gate[:,None]*z[pairs]).unbind(1)
  return self.decode(torch.cat(((left-right).abs(),left*right,bit),dim=1)).squeeze(-1)
 def forward(self,features,adjacency,pairs):return self.score_pairs(self.encode(features,adjacency),pairs)
def mk(a):return SoftNet(a)
def qa(data,k,static,scores):
 result={};baseline={}
 for split,bats in data.items():result[split]=[add_soft(b,scores[b.plan.sample_id],static[b.plan.sample_id]) for b in bats]
 for b in data['test']:
  sid=b.plan.sample_id;ij=b.candidates().numpy()
  with np.load(SEMBASE/f'fold{k}'/f'Onehot62MLP_{SEEDS[0]}.npz',allow_pickle=False) as arc:
   assert np.array_equal(ij,arc[sid+'_pairs']) and np.array_equal(candidate_labels(b,ij),arc[sid+'_labels']) and np.array_equal(np.array(b.plan.space_ids),arc[sid+'_ids'])
 q=next((b for b in data['test'] if b.plan.sample_id=='30'),data['test'][0]);params={}
 for name in ('Onehot62MLP','Onehot62GCN'):
  m=S.mk(name);p=SEMBASE/f'fold{k}'/f'{name}_{SEEDS[0]}.pt';m.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));m.eval()
  with torch.inference_mode():
   _,ss=score_candidate_chunks(m,q)
   with np.load(p.with_suffix('.npz'),allow_pickle=False) as arc:
    diff=float(np.abs(ss.numpy()-arc[q.plan.sample_id+'_scores']).max());assert diff<=1e-6
  baseline[name]={'sample':q.plan.sample_id,'max_delta':diff}
 b=data['val'][0];ij=b.candidates()
 for a in MAIN:
  torch.manual_seed(SEEDS[0]);m=mk(a);m.eval();params[a]=sum(p.numel() for p in m.parameters())
  with torch.no_grad():
   s=m(b.features,b.graph_for(m),ij);assert torch.allclose(s,m(b.features,b.graph_for(m),ij.flip(1)),atol=1e-7,rtol=1e-6)
 torch.manual_seed(SEEDS[0]);g=mk('SoftGCN');torch.manual_seed(SEEDS[0]);z=mk('SoftMLP');g.arm='SoftMLP'
 with torch.no_grad():assert torch.equal(g(b.features,b.graph_for(g),ij),z(b.features,b.graph_for(z),ij))
 assert len(set(params.values()))==1
 return {'param':params,'baseline_62_readback':baseline,'same_initial_weights_zero_message_matches_MLP':True,'endpoint_swap':True,'proposal_coverage':result}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True);out=Path(args.out)
 ds,idx,meta,fs,frozen,count=C.load_all();old=read_json(BASE/'manifest.json');assert old['counts']==count and fs==old['outer_folds'] and old['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 blocks=idx['blocks'];assert [(blocks[k]['start'],blocks[k]['stop']) for k in ('type','level','known','scope','functional_zone')]==[(0,42),(42,48),(48,49),(49,59),(59,74)]
 geometry=compactness_qa(meta);print('GEOMETRY',geometry,flush=True)
 m={'compactness_qa':geometry,'counts':count,'source_groups':len({ds.source_group(i) for i in meta}),'outer_folds':fs,'seeds':SEEDS,'config':CFG,'main':MAIN,'sensitivity':SENS,'sensitivity_seed':SEEDS[0],'baseline_reference':str(SEMBASE.relative_to(ROOT)),'semantic_baseline_manifest_sha':sha(SEMBASE/'manifest.json'),'base_manifest_sha':sha(BASE/'manifest.json'),'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'node_class_schema':{'type':blocks['type']['codes'],'level':blocks['level']['codes'],'zone':blocks['functional_zone']['codes'][:14]},'semantic_dims':SEM,'total_input_dims':DIMS,'other_features':91,'proposal_budget':'2N','soft_pair_dimensions':8,'first_stage':'three_inner_group_crossfit_logistic_L2_0.001','historic_geometry_indices':GEO,'pair_features':47,'dependency_sha':{str(p.relative_to(ROOT)):sha(p) for p in [E/'courtyard-corrected-v1/experiment.py',E/'local-pair-propagation-v1/experiment.py',ROOT/'training/engine.py']}}
 if args.replay:assert read_json(out/'manifest.json')==json.loads(json.dumps(m))
 else:out.mkdir(parents=True,exist_ok=False);write(out/'manifest.json',m)
 print('COUNTS',count,flush=True)
 static={sid:static_case(r,idx) for sid,r in meta.items()};print('STATIC',len(static),flush=True)
 for k in map(int,args.folds.split(',')):
  sets={'test':fs[k],'val':fs[(k+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))}
  gg={a:{ds.source_group(i) for i in ids} for a,ids in sets.items()};assert not any(gg[a]&gg[b] for a,b in [('train','val'),('train','test'),('val','test')])
  folder=out/f'fold{k}'
  if args.replay:
   proof=read_json(folder/'stage1/crossfit.json');assert sha(folder/'stage1/crossfit_scores.npz')==proof['prediction_sha']
   with np.load(folder/'stage1/crossfit_scores.npz',allow_pickle=False) as f:scores={sid:(f[sid+'_pairs'],f[sid+'_logits']) for sid in meta}
  else:
   folder.mkdir();scores=crossfit(static,ds,sets,folder/'stage1');print('CROSSFIT',k,flush=True)
  data,orig,diag=X.data_for(ds,sets,meta,idx);check=qa(data,k,static,scores)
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
  write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check['param'],check['baseline_62_readback'],flush=True);rank=ValidationRanking(va)
  results={}
  for seed in SEEDS:
   for arm in MAIN+(SENS if seed==SEEDS[0] else ()):
    torch.manual_seed(seed);model=mk(arm);t=time.monotonic();epoch,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{arm}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'));r=dict(best_epoch=epoch,history=h,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),parameters=sum(p.numel() for p in model.parameters()) if arm!='NoGeomFrequency' else 0,seconds=round(time.monotonic()-t,2))
    if arm=='SoftGCN':
     model.arm='SoftMLP'
     r['same_weight_no_message']=X.score(model,te,ds,None)
     model.arm='SoftGCN'
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),r['seconds'],flush=True)
  write(folder/'complete.json',{'count':len(results)})
 if not args.replay:write(out/'complete.json',{'folds':args.folds,'seeds':SEEDS})
if __name__=='__main__':main()

