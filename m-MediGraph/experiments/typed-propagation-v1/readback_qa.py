"""Independent readback audit of saved checkpoints and predictions; no inference or fitting."""
import hashlib,json,math
from pathlib import Path
import numpy as np
P=Path(__file__).parent/'run01'
def sha(x):return hashlib.sha256(x.read_bytes()).hexdigest()
rows=0;max_error=0;total=0
for k in range(5):
 f=P/f'fold{k}';doc=json.loads((f/'results.json').read_text(encoding='utf8'));assert len(doc)==12
 ref=None
 for name,r in doc.items():
  a=f/(name+'.npz');b=f/(name+'.pt');assert sha(a)==r['prediction_sha'] and sha(b)==r['checkpoint_sha']
  z=np.load(a,allow_pickle=False);ids=sorted({x.rsplit('_',1)[0] for x in z.files})
  current={};hits=pos=neg=unk=nn=cand=budget_sum=0
  for sid in ids:
   pairs=z[sid+'_pairs'];labels=z[sid+'_labels'];s=z[sid+'_scores'];rooms=z[sid+'_ids']
   assert len(pairs)==len(labels)==len(s)==len(rooms)*(len(rooms)-1)//2
   assert (pairs[:,0]<pairs[:,1]).all() and np.isin(labels,[-1,0,1]).all() and np.isfinite(s).all()
   current[sid]=hashlib.sha256(pairs.tobytes()+labels.tobytes()+rooms.tobytes()).hexdigest()
   budget=min(len(rooms),len(s));budget_sum+=budget;cut=np.partition(s,len(s)-budget)[len(s)-budget]
   above=s>cut;tied=s==cut;slots=budget-int(above.sum())
   hits+=float(((labels==1)&above).sum())+float(((labels==1)&tied).sum())*slots/int(tied.sum())
   pos+=int((labels==1).sum());neg+=int((labels==0).sum());unk+=int((labels<0).sum());nn+=len(rooms);cand+=len(s)
  if ref is None:ref=current;total+=cand
  else:assert ref==current
  outer=r['outer']['overall'];assert (pos,neg+pos,budget_sum)==(outer['positive'],outer['labeled'],outer['budget'])
  err=abs(hits/pos-outer['recall']);assert err<1e-10
  max_error=max(max_error,err);rows+=1
print('READBACK PASS',rows,total,'max recall delta',max_error)
(P/'readback_qa.json').write_text(json.dumps({'records':rows,'one_outer_pass_candidate_count':total,'max_recomputed_recall_error':max_error,'all_checkpoint_prediction_hashes_match':True,'same_pairs_labels_ids_per_fold':True},indent=2))



