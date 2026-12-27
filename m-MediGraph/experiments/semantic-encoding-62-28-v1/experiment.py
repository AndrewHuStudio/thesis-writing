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
def categoricals(x):
 assert x.shape[-1]==165
 return x[:,:42],x[:,42:48],x[:,59:73]
class Compressed(X.LocalNet):
 def __init__(self,arm):
  self.arm=arm;self.mode=arm[:-3];self.hidden=66 if self.mode=='Cap28' else 64
  super().__init__(DIMS[self.mode],47,arm.endswith('GCN'))
  if self.hidden!=64:
   h=self.hidden;self.first=nn.Linear(DIMS[self.mode],h);self.second=nn.Linear(h,h);self.decode=nn.Sequential(nn.Linear(2*h+47,h),nn.ReLU(),nn.Linear(h,1))
  if self.mode!='Onehot62':
   self.emb_type=nn.Parameter(torch.empty(42,16));self.emb_level=nn.Parameter(torch.empty(6,4));self.emb_zone=nn.Parameter(torch.empty(14,8))
   for p in (self.emb_type,self.emb_level,self.emb_zone):nn.init.xavier_uniform_(p)
 def transform(self,base):
  a,b,c=categoricals(base)
  if self.mode=='Onehot62':sem=torch.cat((a,b,c),dim=1)
  else:sem=torch.cat((a@self.emb_type,b@self.emb_level,c@self.emb_zone),dim=1)
  assert sem.shape[-1]==SEM[self.mode]
  return torch.cat((sem,base[:,74:]),dim=-1)
 def encode(self,features,adjacency):return super().encode(self.transform(features),adjacency)
def mk(arm):
 return Compressed(arm)
def qa(data,k):
 d={}
 for split,bats in data.items():
  ct=Counter()
  for b in bats:
   assert b.features.shape[1]==165 and b.pair_features.bits.shape[-1]==47
   n=len(b.plan.space_ids);a,z,c=categoricals(b.features);assert all(torch.all(x[:n].sum(1)<=1) for x in (a,z,c));assert torch.all((b.features==0)|(b.features==1))
   r=a.shape[0]-n;ct.update({'real':n,'virtual':r,'unknown_type':int((a[:n].sum(1)==0).sum()),'unknown_level':int((z[:n].sum(1)==0).sum()),'zone_unknown_or_na':int((c[:n].sum(1)==0).sum()),'dropped_na':int(b.features[:n,73].sum()),'virtual_multihot_type':int((a[n:].sum(1)>1).sum()),'virtual_multihot_level':int((z[n:].sum(1)>1).sum()),'virtual_multihot_zone':int((c[n:].sum(1)>1).sum()),'scope_nonzero':int(b.features[:n,49:59].sum()),'known_flag':int(b.features[:n,48].sum()),'scope_pair_same':int(torch.triu(b.pair_features.bits[:,:,2],diagonal=1).sum()),'scope_pair_both':int(torch.triu(b.pair_features.bits[:,:,3],diagonal=1).sum())})
  d[split]=dict(ct)
 # All outer candidates, labels and IDs equal original corrected archive; no changed prior or data fitting.
 f=BASE/f'fold{k}'/f'LocalMLP_{SEEDS[0]}.npz'
 with np.load(f,allow_pickle=False) as arc:
  for b in data['test']:
   sid=b.plan.sample_id;ij=b.candidates().numpy();assert np.array_equal(ij,arc[sid+'_pairs']) and np.array_equal(candidate_labels(b,ij),arc[sid+'_labels']) and np.array_equal(np.array(b.plan.space_ids),arc[sid+'_ids'])
 # Exact old 74-dim baseline score readback on a real held-out case for each fold.
 q=next((b for b in data['test'] if b.plan.sample_id=='30'),data['test'][0]);baseline={}
 for name in ('LocalMLP','LocalGCN'):
  key=f'{name}_{SEEDS[0]}';p=BASE/f'fold{k}'/(key+'.pt');m=X.LocalNet(165,47,name.endswith('GCN'))
  m.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));m.eval()
  with torch.inference_mode():
   _,scores=score_candidate_chunks(m,q);arc=np.load(p.with_suffix('.npz'),allow_pickle=False);delta=float(np.abs(scores.numpy()-arc[q.plan.sample_id+'_scores']).max());assert delta<=1e-6
   baseline[name]={'sample':q.plan.sample_id,'max_delta':delta}
 # Check exact zero mapping, dropped direct-node fields perturbation, endpoint reversal and graph message-off identity.
 b=data['val'][0];ij=b.candidates();changed=b.features.clone();changed[:,48:59]=1-changed[:,48:59];changed[:,73]=1-changed[:,73]
 params={};checks={}
 for arm in MAIN+SENS:
  torch.manual_seed(SEEDS[0]);m=mk(arm);params[arm]=sum(p.numel() for p in m.parameters());m.eval()
  with torch.no_grad():
   z=m.transform(b.features);assert torch.equal(z[:,SEM[m.mode]:],b.features[:,74:])
   zero=b.features.clone();zero[:,:48]=0;zero[:,59:73]=0;assert torch.all(m.transform(zero)[:,:SEM[m.mode]]==0)
   if m.mode!='Onehot62':
    # Single-hot matrix multiplication equals direct embedding lookup; virtual multi-hot sums all active category vectors.
    a,c,e=categoricals(b.features);check=torch.cat((a@m.emb_type,c@m.emb_level,e@m.emb_zone),dim=1);assert torch.equal(check,z[:,:28])
   assert torch.equal(z,m.transform(changed))
   x=m(b.features,b.graph_for(m),ij);assert torch.equal(x,m(changed,b.graph_for(m),ij))
   assert torch.allclose(x,m(b.features,b.graph_for(m),ij.flip(1)),atol=1e-7,rtol=1e-6)
   checks[arm]={'semantic':SEM[m.mode],'total_input':DIMS[m.mode],'hidden':m.hidden,'unknown_zero':True,'dropped_fields_node_only_invariance':True,'endpoint_swap':True}
 return {'sample':b.plan.sample_id,'param':params,'encoding_checks':checks,'baseline_74_readback':baseline,'scope_and_known_residual_evidence':d}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True);out=Path(args.out)
 ds,idx,meta,fs,frozen,count=C.load_all();old=read_json(BASE/'manifest.json');assert old['counts']==count and fs==old['outer_folds'] and old['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 blocks=idx['blocks'];assert [(blocks[k]['start'],blocks[k]['stop']) for k in ('type','level','known','scope','functional_zone')]==[(0,42),(42,48),(48,49),(49,59),(59,74)]
 m={'counts':count,'source_groups':len({ds.source_group(i) for i in meta}),'outer_folds':fs,'seeds':SEEDS,'config':CFG,'main':MAIN,'sensitivity':SENS,'sensitivity_seed':SEEDS[0],'baseline_reference':str(BASE.relative_to(ROOT)),'base_manifest_sha':sha(BASE/'manifest.json'),'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'node_class_schema':{'type':blocks['type']['codes'],'level':blocks['level']['codes'],'zone':blocks['functional_zone']['codes'][:14]},'semantic_dims':SEM,'total_input_dims':DIMS,'other_features':91,'pair_features':47,'dependency_sha':{str(p.relative_to(ROOT)):sha(p) for p in [E/'courtyard-corrected-v1/experiment.py',E/'local-pair-propagation-v1/experiment.py',ROOT/'training/engine.py']}}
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
    key=f'{arm}_{SEEDS[0]}';model=mk(arm);p=folder/(key+'.pt');model.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));model.eval()
    with torch.inference_mode():
     ij,sco=score_candidate_chunks(model,b);arc=np.load(p.with_suffix('.npz'),allow_pickle=False);sid=b.plan.sample_id;delta=float(np.max(np.abs(arc[sid+'_scores']-sco.numpy())));assert delta<=1e-6 and np.array_equal(ij.numpy(),arc[sid+'_pairs'])
     # Verify no target truth fed to encoder or decoder.
     bad=replace(b,plan=replace(b.plan,positive_pairs=(),negative_pairs=()),pairs=torch.empty((0,2),dtype=torch.long),labels=torch.empty(0));ij2,sco2=score_candidate_chunks(model,bad);assert torch.equal(ij,ij2) and torch.equal(sco,sco2)
     valid[key]={'sample':sid,'delta':delta,'label_mutation_invariant':True}
   write(folder/'readback.json',valid);print('REPLAY',k,valid,flush=True);continue
  folder.mkdir();write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check['param'],check['baseline_74_readback'],flush=True);rank=ValidationRanking(va)
  results={}
  for seed in SEEDS:
   for arm in MAIN+(SENS if seed==SEEDS[0] else ()):
    torch.manual_seed(seed);model=mk(arm);t=time.monotonic();epoch,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{arm}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'));r=dict(best_epoch=epoch,history=h,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),parameters=sum(p.numel() for p in model.parameters()),seconds=round(time.monotonic()-t,2))
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),r['seconds'],flush=True)
  write(folder/'complete.json',{'count':len(results)})
 if not args.replay:write(out/'complete.json',{'folds':args.folds,'seeds':SEEDS})
if __name__=='__main__':main()

