"""Frozen H inference from actual 46-room task inventory, without target layout or labels."""
from pathlib import Path
import sys,json,hashlib,importlib.util,copy,inspect
from collections import Counter,defaultdict
import numpy as np
import torch
P=Path(__file__).resolve().parent;Z=P.parents[1];M=Z.parent/'m-MediGraph'
sys.path.insert(0,str(M))
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
T=load('typed_real',M/'experiments/typed-propagation-v1/experiment.py');O=T.ORG;OLD=O.OLD
from training.data import ResearchDataset,ResearchPlan,DATASET,read_json
from semantics_p1 import extract_space,index_names
from prior_rules_p1 import Space,build_edges
from build_v2 import hist_by_source,fitted,graph_v2
from evaluation.relation_metrics import score_candidate_chunks
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def classify(name):
 # Only task's explicit lexical labels, original 42-use vocabulary. Do not infer from ID or finished plan.
 tests=[('triage',('分诊',)),('registration',('挂号','收费')),('toilet',('卫生间',)),('hall',('候诊','等候')),('consultation',('诊室',)),('observation',('观察','留观')),('imaging',('超声','影像')),('examination',('心电',)),('laboratory',('检验','标本接收','采血')),('pharmacy_counter',('取药',)),('medication_preparation',('配液','调剂')),('pharmacy',('药库',)),('treatment',('处置','换药','治疗')),('nurse_station',('护士站',)),('staff_support',('更衣','休息')),('service_work_area',('工作',)),('waste_handling',('污物','污洗')),('hospital_logistics',('清洁接收','保洁')),('storage',('医材库',)),('building_services',('机房','配电')),('service',('自助服务','母婴室'))]
 for typ,tokens in tests:
  if any(t in name for t in tokens):return typ,tokens
 return 'unknown',()
def program_nodes(project):
 decisions=read_json(DATASET/'semantic_decisions.json');names=index_names(decisions['name_review']);result=[];evidence={}
 for k,r in sorted(project['rooms'].items()):
  typ,why=classify(r['name']);level='open_space' if typ=='hall' else 'room'
  raw=dict(name=r['name'],type=typ,level=level,scope='unclassified');v=extract_space(raw,[],{},names,decisions)
  # No target completed zone. Explicit program grouping is used by decision layer independently;
  # model receives same name/type/level-derived H proxy as training. This avoids silently changing H distribution.
  row=dict(space_id=k,name=r['name'],**{a:v[a] for a in ('type','level','known','scope','functional_zone')})
  result.append(row);evidence[k]=dict(task_name=r['name'],task_service=r['service'],task_zone=r['zone'],classification_rule=why,semantic_evidence=v['evidence'])
 return result,evidence
def make_plan(nodes,index):
 ids=tuple(r['space_id'] for r in nodes)
 p=ResearchPlan('MEDIUM-DESIGN-46','A',ids,O.encode_rows(nodes,index),(),(),())
 return OLD.pure_proxy(p,{'nodes':nodes},index)
def batch(p,nodes,fit,index):
 gg,oo,ss=fit;ff=OLD.hist_features(p,gg);org=O.profile(p,oo)
 b,d=O.hierarchical(p,ff,org,nodes,ss,index);graph,en=graph_v2(nodes,nodes,ss);b,typed=T.make_typed(b,graph)
 return b,d|dict(typed=typed),graph,en
def main():
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 root=M/'experiments';base=root/'organization-v1-training/run01';typed=root/'typed-propagation-v1/run01';fold=0;seed=20261207
 ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json');fs=read_json(base/'manifest.json')['outer_folds'];sets={'test':fs[fold],'val':fs[(fold+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in (fold,(fold+1)%5)],[]))}
 # Only train source sidecars are loaded for all fitting, plus ONE archival test case for identical-readback QA.
 allp={p.sample_id:p for split in ('train','val','test') for p in ds.plans(split)}
 meta={sid:O.load(allp[sid],index,ds) for sid in sets['train']};m=read_json(base/'manifest.json')
 assert {i:r['hashes'] for i,r in meta.items()}=={i:m['input_hashes'][i] for i in sets['train']}
 gh=[(r['p'],ds.source_group(i),r['geo']) for i,r in meta.items()];oh=[(r['p'],ds.source_group(i),r['org']) for i,r in meta.items()]
 hist=hist_by_source(sets['train'],{i:r['nodes'] for i,r in meta.items()},{i:r['original'] for i,r in meta.items()},ds)
 fit=(OLD.hist_fit(gh),O.profile_fit(oh),fitted(hist))
 qa_id=sets['test'][0];q=O.load(allp[qa_id],index,ds);qb,qd,qgraph,qe=batch(q['p'],q['nodes'],fit,index)
 pfile=Z/'workspace/acceptance/06-1223/medium/input.json';project=read_json(pfile)['project'];nodes,ev=program_nodes(project);p=make_plan(nodes,index);b,d,graph,en=batch(p,nodes,fit,index)
 assert len(nodes)==46 and len(b.candidates())==1035 and b.features.shape[1]==qb.features.shape[1]
 alt=[r|{'polygon_px':[1,2,3],'actual_edges':['fake'],'observed_region_ids':['fake'],'primary_organization_id':'fake'} for r in nodes]
 b2,_,_,_=batch(p,alt,fit,index);assert torch.equal(b.features,b2.features) and torch.equal(b.adjacency,b2.adjacency) and torch.equal(b.pair_features.bits,b2.pair_features.bits)
 # Retrieve exactly same rank policy as archived experiment, not recalibrated after scores.
 src=(root/'candidate-retrieval-v1/replay.py').read_text(encoding='utf8');x=src.index("traffic=");y=src.index('rows=[];examples=')
 env={'np':np};exec(compile(src[x:y],'<frozen-retrieval>','exec'),env)
 doc=dict(sample_id=p.sample_id,rooms={r['space_id']:r for r in en},room_edges=graph['room_edges'])
 from build import department
 for r in doc['rooms'].values():r['department_literal']=department(r['name'])[0]
 paths={'Frequency':base/f'fold{fold}/hierarchical_Frequency_{seed}.pt','MLP':typed/f'fold{fold}/self_only_{seed}.pt','GCN':typed/f'fold{fold}/typed_residual_fixed_{seed}.pt'}
 dims=b.features.shape[1];width=b.pair_features.bits.shape[-1];models={'Frequency':OLD.Freq(),'MLP':OLD.Net(dims,width,False),'GCN':T.Typed(dims,width,'typed_residual_fixed')}
 output=dict(task_sha=sha(pfile),training_sources=sorted({ds.source_group(i) for i in sets['train']}),training_ids=sets['train'],fold=fold,seed=seed,input_scope='original task room labels only plus fold-train fitted historical features; program services separately available to topology',nodes=nodes,enriched=en,evidence=ev,shape=[len(b.features),dims,width],graph=d,feature_perturbation_invariant=True,pairs_n=1035,budget=184,models={},hierarchy_graph=graph)
 for name,model in models.items():
  path=paths[name];state=torch.load(path,map_location='cpu',weights_only=True);model.load_state_dict(state)
  if isinstance(model,torch.nn.Module):model.eval()
  with torch.inference_mode():
   pair,logit=score_candidate_chunks(model,qb);npz=np.load(path.with_suffix('.npz'),allow_pickle=False)
   expected=npz[qa_id+'_scores'];diff=float(np.max(np.abs(expected-logit.numpy())));assert np.allclose(expected,logit.numpy(),atol=2e-6,rtol=1e-5), (name,diff)
   ij,logits=score_candidate_chunks(model,b);_,swap=score_candidate_chunks(model,b,reverse=True);assert torch.allclose(logits,swap,atol=1e-7,rtol=1e-6)
   ij=ij.numpy();scores=logits.numpy();orders,cat=env['orderings'](scores,ij,np.array(p.space_ids),seed,doc);pick=env['select'](orders,cat,'typed_RRF',184)
   assert len(set(pick))==184
   rank={int(i):k+1 for k,i in enumerate(pick)}
   pairs=[dict(a=p.space_ids[i],b=p.space_ids[j],logit=float(scores[k]),probability=float(torch.sigmoid(logits[k])),category=int(cat[k]),candidate_rank=rank.get(k)) for k,(i,j) in enumerate(ij)]
   deg=np.bincount(ij[pick].ravel(),minlength=46);out=dict(checkpoint_sha=sha(path),archive_replay_sample=qa_id,archive_max_delta=diff,endpoint_swap=True,coverage=int((deg>0).sum()),max_degree=int(deg.max()),selected_category_counts=dict(Counter(int(cat[k]) for k in pick)),pairs=pairs,selected=[pairs[int(k)] for k in pick])
   if name=='Frequency':
    _,support=model.scoring(model.encode(b.features,b.graph_for(model)),b.candidates());out['backoff']=dict(Counter(map(int,support)));out['selected_backoff']=dict(Counter(int(support[k]) for k in pick))
   output['models'][name]=out;print(name,'archive difference',diff,'coverage',out['coverage'],'selected cats',out['selected_category_counts'],flush=True)
 write(P/'inference.json',output);print('H actual',output['shape'],d,'train sources',len(output['training_sources']),flush=True)
if __name__=='__main__':main()
