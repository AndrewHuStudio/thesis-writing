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
S=imp('semantic_geometry_baseline',E/'semantic-encoding-62-28-v1/experiment.py')
SEMBASE=E/'semantic-encoding-62-28-v1/run01'
MAIN=('NoGeomMLP','NoGeomGCN','NoGeomFrequency');SENS=('NoBlockMLP','NoBlockGCN')
DIMS={'NoGeom':153,'NoBlock':153};SEM={'NoGeom':62,'NoBlock':62}
# Raw 165-dimensional historic block: six four-way bins. Preserve organizational member-count share (90:94).
GEO=list(range(74,90))+list(range(94,98))
def mask(x,full=False):
 z=x.clone();z[:,74:98]=0 if full else z[:,74:98]
 if not full:z[:,GEO]=0
 return z
class NoGeom(S.Compressed):
 def __init__(self,arm):
  super().__init__('Onehot62'+arm[-3:]);self.full=arm.startswith('NoBlock')
 def transform(self,base):
  return super().transform(mask(base,self.full))
class NoGeomFrequency(C.OLD.Freq):
 def encode(self,features,adjacency):
  # Frequency retains its original raw 74 semantic signature. Only historic geometry is removed.
  return super().encode(mask(features),adjacency)
def mk(arm):
 return NoGeomFrequency() if arm=='NoGeomFrequency' else NoGeom(arm)
def qa(data,k):
 result={}
 for split,bats in data.items():
  ct=Counter()
  for b in bats:
   x=b.features;n=len(b.plan.space_ids);z=mask(x);assert x.shape[-1]==165 and b.pair_features.bits.shape[-1]==47
   assert not z[:,GEO].count_nonzero() and torch.equal(z[:,90:94],x[:,90:94])
   assert torch.equal(z[:,:74],x[:,:74]) and torch.equal(z[:,98:],x[:,98:])
   ct['real']+=n;ct['virtual']+=len(x)-n;ct['masked_active']+=int(x[:,GEO].count_nonzero())
  result[split]=dict(ct)
 for b in data['test']:
  sid=b.plan.sample_id;ij=b.candidates().numpy()
  with np.load(SEMBASE/f'fold{k}'/f'Onehot62MLP_{SEEDS[0]}.npz',allow_pickle=False) as arc:
   assert np.array_equal(ij,arc[sid+'_pairs']) and np.array_equal(candidate_labels(b,ij),arc[sid+'_labels']) and np.array_equal(np.array(b.plan.space_ids),arc[sid+'_ids'])
 q=next((b for b in data['test'] if b.plan.sample_id=='30'),data['test'][0]); baseline={}
 for name in ('Onehot62MLP','Onehot62GCN','Frequency'):
  model=C.OLD.Freq() if name=='Frequency' else S.mk(name)
  p=(BASE if name=='Frequency' else SEMBASE)/f'fold{k}'/f'{name}_{SEEDS[0]}.pt'
  model.load_state_dict(torch.load(p,map_location='cpu',weights_only=True))
  if name!='Frequency':model.eval()
  with torch.inference_mode():
   _,scores=score_candidate_chunks(model,q)
   with np.load(p.with_suffix('.npz'),allow_pickle=False) as arc:
    delta=float(np.abs(scores.numpy()-arc[q.plan.sample_id+'_scores']).max());assert delta<=1e-6
  baseline[name]={'sample':q.plan.sample_id,'max_delta':delta}
 b=data['val'][0];ij=b.candidates();changed=b.features.clone();changed[:,GEO]=1-changed[:,GEO]
 checks={};params={}
 for arm in MAIN+SENS:
  torch.manual_seed(SEEDS[0]);m=mk(arm)
  if arm=='NoGeomFrequency':
   m.fit(data['train']);params[arm]=0
   assert m.encode(b.features,b.graph_for(m))[0]==m.encode(changed,b.graph_for(m))[0]
  else:
   m.eval();params[arm]=sum(p.numel() for p in m.parameters());assert m.first.in_features==153
   with torch.no_grad():
    assert torch.equal(m.transform(b.features),m.transform(changed))
    assert torch.equal(m(b.features,b.graph_for(m),ij),m(changed,b.graph_for(m),ij))
    assert torch.allclose(m(b.features,b.graph_for(m),ij),m(b.features,b.graph_for(m),ij.flip(1)),atol=1e-7,rtol=1e-6)
  checks[arm]={'geometry_perturbation_invariant':True,'effective_dims':145 if arm=='NoGeomFrequency' else (129 if arm.startswith('NoBlock') else 133)}
 return {'param':params,'encoding_checks':checks,'baseline_62_and_frequency_readback':baseline,'split_counts':result}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True);out=Path(args.out)
 ds,idx,meta,fs,frozen,count=C.load_all();old=read_json(BASE/'manifest.json');assert old['counts']==count and fs==old['outer_folds'] and old['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 blocks=idx['blocks'];assert [(blocks[k]['start'],blocks[k]['stop']) for k in ('type','level','known','scope','functional_zone')]==[(0,42),(42,48),(48,49),(49,59),(59,74)]
 m={'counts':count,'source_groups':len({ds.source_group(i) for i in meta}),'outer_folds':fs,'seeds':SEEDS,'config':CFG,'main':MAIN,'sensitivity':SENS,'sensitivity_seed':SEEDS[0],'baseline_reference':str(SEMBASE.relative_to(ROOT)),'semantic_baseline_manifest_sha':sha(SEMBASE/'manifest.json'),'base_manifest_sha':sha(BASE/'manifest.json'),'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'node_class_schema':{'type':blocks['type']['codes'],'level':blocks['level']['codes'],'zone':blocks['functional_zone']['codes'][:14]},'semantic_dims':SEM,'total_input_dims':DIMS,'other_features':91,'geometry_mask':GEO,'organization_member_share_preserved':[90,91,92,93],'sensitivity_mask':list(range(74,98)),'effective_node_dims':{'NoGeom':133,'NoBlock':129,'NoGeomFrequency':145},'pair_features':47,'dependency_sha':{str(p.relative_to(ROOT)):sha(p) for p in [E/'courtyard-corrected-v1/experiment.py',E/'local-pair-propagation-v1/experiment.py',ROOT/'training/engine.py']}}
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
  folder.mkdir();write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check['param'],check['baseline_62_and_frequency_readback'],flush=True);rank=ValidationRanking(va)
  results={}
  for seed in SEEDS:
   for arm in MAIN+(SENS if seed==SEEDS[0] else ()):
    torch.manual_seed(seed);model=mk(arm);t=time.monotonic();epoch,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{arm}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'));r=dict(best_epoch=epoch,history=h,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),parameters=sum(p.numel() for p in model.parameters()) if arm!='NoGeomFrequency' else 0,seconds=round(time.monotonic()-t,2))
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),r['seconds'],flush=True)
  write(folder/'complete.json',{'count':len(results)})
 if not args.replay:write(out/'complete.json',{'folds':args.folds,'seeds':SEEDS})
if __name__=='__main__':main()

