from pathlib import Path
import sys,importlib.util,json,torch
P=Path(__file__).resolve().parent;R=P/'run01';sp=importlib.util.spec_from_file_location('enc_replay',P/'experiment.py');X=importlib.util.module_from_spec(sp);sys.modules[sp.name]=X;sp.loader.exec_module(X)
torch.set_num_threads(1);rows=[]
for k in range(5):
 for arm in ('Embed28MLP','Embed28GCN','Cap28MLP','Cap28GCN'):
  for seed in X.SEEDS if arm.startswith('Embed28') else X.SEEDS[:1]:
   torch.manual_seed(seed);m=X.mk(arm);p=R/f'fold{k}'/f'{arm}_{seed}.pt';ckpt=torch.load(p,map_location='cpu',weights_only=True)
   v={n:float((ckpt[n]-m.state_dict()[n]).abs().max()) for n in ('emb_type','emb_level','emb_zone')};assert min(v.values())>1e-8
   rows.append(dict(fold=k,seed=seed,model=arm,embedding_max_deltas=v))
assert len(rows)==40
(P/'embedding_weight_check.json').write_text(json.dumps({'runs':len(rows),'all_embedding_tables_updated':True,'rows':rows},indent=2,ensure_ascii=False),encoding='utf8')
print('ACTUAL EMBEDDINGS UPDATED',len(rows),flush=True)
