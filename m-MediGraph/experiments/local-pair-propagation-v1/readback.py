"""Independent checkpoint/selection/frozen labels and new score readback. No training."""
from pathlib import Path
import sys,json,hashlib,importlib.util
from dataclasses import replace
import numpy as np
import torch
P=Path(__file__).resolve().parent;sp=importlib.util.spec_from_file_location('local_pair_readback',P/'experiment.py');X=importlib.util.module_from_spec(sp);sys.modules[sp.name]=X;sp.loader.exec_module(X)
from training.data import ResearchDataset,DATASET,read_json
from evaluation.relation_metrics import score_candidate_chunks
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
sha=X.sha
def main():
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 root=P/'run01';m=read(root/'manifest.json');assert m['counts']=={'rooms':10355,'positive':10474,'negative':10843,'candidates':914852,'unknown':893535}
 validated=[]
 for k in range(5):
  fold=root/f'fold{k}';r=read(fold/'results.json');assert len(r)==6 and read(fold/'complete.json')['count']==6
  for name,v in r.items():
   f=fold/(name+'.pt');n=fold/(name+'.npz');assert sha(f)==v['checkpoint_sha'] and sha(n)==v['prediction_sha']
   vals=[x['validation_budget']['recall'] for x in v['history']];assert len(vals)==15 and vals.index(max(vals))+1==v['best_epoch']
   seed=name.rsplit('_',1)[-1];old=np.load(X.TBASE/f'fold{k}'/f'self_only_{seed}.npz',allow_pickle=False);new=np.load(n,allow_pickle=False)
   for key in old.files:
    if not key.endswith('_scores'):assert np.array_equal(old[key],new[key])
   validated.append(dict(fold=k,key=name,earliest_best_validation_epoch=v['best_epoch'],checkpoint_sha=v['checkpoint_sha'],prediction_sha=v['prediction_sha'],pair_contract_equal=True))
 # Independently rebuild exact fold0 heldout batch from original data and verify both new stored weights.
 ds=ResearchDataset();idx=read_json(DATASET/'features/node_features_index.json');allp={p.sample_id:p for s in ('train','val','test') for p in ds.plans(s)};sets=read(root/'fold0/data.json')['sets'];meta={i:X.ORG.load(allp[i],idx,ds) for s in sets.values() for i in s};data,orig,diag=X.data_for(ds,sets,meta,idx)
 q=data['test'][0];results={}
 for name in X.MODES:
  for seed in X.SEEDS:
   key=f'{name}_{seed}';f=root/'fold0'/(key+'.pt');model=X.LocalNet(165,47,name.endswith('GCN'));model.load_state_dict(torch.load(f,map_location='cpu',weights_only=True));model.eval()
   with torch.inference_mode():
    ids,score=score_candidate_chunks(model,q);bad=replace(q,plan=replace(q.plan,positive_pairs=(),negative_pairs=()),pairs=torch.empty((0,2),dtype=torch.long),labels=torch.empty(0));ij,other=score_candidate_chunks(model,bad);assert torch.equal(ids,ij) and torch.equal(score,other)
    arc=np.load(f.with_suffix('.npz'),allow_pickle=False);err=float(np.max(np.abs(score.numpy()-arc[q.plan.sample_id+'_scores'])));assert err<=1e-6;results[key]=dict(sample=q.plan.sample_id,archive_max_delta=err,supervision_mutation_scores_equal=True)
 X.write(P/'readback.json',dict(run_count=len(validated),checks=validated,rebuild_new_checkpoint=results,parameter_counts=read(root/'fold0/data.json')['qa']['parameters']))
 print('READBACK',len(validated),results,flush=True)
if __name__=='__main__':main()
