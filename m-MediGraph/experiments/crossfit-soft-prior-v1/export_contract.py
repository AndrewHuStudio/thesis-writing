"""Rebuild case34 research-only candidate contract from real frozen first/second-stage predictions."""
from pathlib import Path
import hashlib,json,sys,importlib.util
import numpy as np
P=Path(__file__).resolve().parent;E=P.parent
def imp(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
M=imp('soft_contract_read',P/'experiment.py');A=imp('candidate_budget_ref',E/'topology-candidate-allocation-v1/experiment.py')
read=lambda p:json.loads(p.read_text(encoding='utf8'))
fold=0;seed=20261207;sid='34';R=P/'run01'/f'fold{fold}';doc=read(E/'courtyard-corrected-v1/run01'/f'fold{fold}'/'graphs'/f'{sid}.json');doc['sample_id']=sid
stage=read(R/'stage1/crossfit.json');name=stage['case_model'][sid];assert name=='outer_train'
with np.load(R/'stage1/crossfit_scores.npz',allow_pickle=False) as f:ij=f[sid+'_pairs'];ss=f[sid+'_logits']
files={a:R/f'{a}_{seed}.npz' for a in ('SoftMLP','SoftGCN')};data={}
for a,p in files.items():
 with np.load(p,allow_pickle=False) as f:
  assert np.array_equal(ij,f[sid+'_pairs']);ids=f[sid+'_ids'];data[a]=f[sid+'_scores']
types=[doc['rooms'][i]['type'] for i in ids];n=len(ids);assert n==131
pick,degree=M.proposal(ss,ij,types,n)
rows=[{'source':str(ids[ij[i,0]]),'target':str(ids[ij[i,1]]),'first_stage_logit':float(ss[i]),'soft_message_weight':float(M.expit(ss[i])),'status':'learned_soft_prior_not_a_confirmed_access_edge'} for i in pick]
assert len(rows)==262 and (degree>0).all()
result=read(R/'results.json');candidates={}
for a,sc in data.items():
 orders,cat=A.env['orderings'](sc,ij,ids,seed,doc);picks,stages=A.allocate(orders,cat,ij,n,4*n);rank=np.empty(len(sc),int);rank[orders['global']]=np.arange(1,len(sc)+1)
 candidates[a]={'checkpoint_sha':result[f'{a}_{seed}']['checkpoint_sha'],'score_npz_sha':result[f'{a}_{seed}']['prediction_sha'],'candidate_edges':[{'source':str(ids[ij[i,0]]),'target':str(ids[ij[i,1]]),'rank':j,'global_rank':int(rank[i]),'ranking_logit':float(sc[i]),'category':A.CATS[int(cat[i])],'selection_reason':st,'status':'unconfirmed_candidate'} for j,(i,st) in enumerate(zip(picks,stages),1)]}
 assert len(candidates[a]['candidate_edges'])==524
out={'schema':'research-crossfit-soft-prior-topology-v1','not_production_contract':True,'case_id':sid,'room_count':n,'stage1':{'method':'design_proxy_logistic','fold':fold,'fit':'outer_train','weights_sha':stage['models'][name]['weight_sha'],'prediction_sha':stage['prediction_sha'],'training_source_count':len(stage['models'][name]['train_sources']),'target_source_excluded':True,'proposed_edges':rows},'nodes':[doc['rooms'][id]|{'semantic_provenance':doc['semantic_completion'][id]} for id in ids],'organization_virtual_nodes':doc['virtual_nodes'],'prior_hierarchy_edges':doc['hierarchy_edges'],'prior_room_hypotheses':doc['room_edges'],'stage2':{'seed':seed,'original_node_features':153,'original_pair_features':47,'soft_pair_features':8,'budget':'4N','allocation':'covered_quota_v1','research_models':candidates,'recommendation':'No independently proven GCN advantage; compare SoftMLP and SoftGCN in later authorized design-task validation.'},'score_calibration':'none; scores and sigmoid weights are not verified probabilities','hard_constraints':{'provided':False,'rules':[]},'actual_access_labels_included':False,'actual_geometry_included':False}
p=P/'Soft-prior-Topology-case34.json'
if p.exists():assert read(p)==out,"Export mismatch"
else:p.write_text(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
r=read(p);known={q['space_id'] for q in r['nodes']}
for edges in [r['stage1']['proposed_edges']]+[r['stage2']['research_models'][a]['candidate_edges'] for a in candidates]:
 assert len({tuple(sorted((e['source'],e['target']))) for e in edges})==len(edges) and all(e['source'] in known and e['target'] in known for e in edges)
print('READBACK',sid,n,len(rows),[(a,len(z['candidate_edges'])) for a,z in candidates.items()])
