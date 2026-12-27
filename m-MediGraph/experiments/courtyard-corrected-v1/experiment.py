"""Courtyard-corrected frozen controlled rerun. Raw supervision projected independently."""
from pathlib import Path
import sys,json,hashlib,importlib.util,copy,time,argparse
from collections import defaultdict,Counter
from dataclasses import replace
import numpy as np
import torch
HERE=Path(__file__).resolve().parent; ROOT=HERE.parents[1]; E=HERE.parent
sys.path.insert(0,str(ROOT))
def importfile(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
X=importfile('frozen_local_v13',E/'local-pair-propagation-v1/experiment.py')
ORG=X.ORG; OLD=ORG.OLD
from training.data import ResearchDataset,DATASET,read_json
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import score_candidate_chunks,candidate_labels
from build_v2 import hist_by_source,fitted,graph_v2
SEEDS=X.SEEDS; CFG=X.CFG; MODES=('Frequency','LocalMLP','LocalGCN')
PATCH=ROOT.parent/'p-平面标注与数据处理/courtyard-audit-v1-20261226/candidate-overlay.json'
EXPECTED={'rooms':10356,'positive':10475,'negative':10843,'candidates':914943,'unknown':893625}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def pairset(p,typ):
 return {tuple(sorted((p.space_ids[a],p.space_ids[b]))) for a,b in getattr(p,typ+'_pairs')}
def fix_30(p0,index,ds):
 # Source record and existing reviewed edge, not a hand-authored label or generated geometry.
 source=read_json(PATCH); patch=source['patch'][0];assert patch['sample_id']=='30' and patch['add_space_id']=='S071'
 viewpath=ORG.ORG/'30/training-view.json';geopath=ORG.INTEG/'30/integrated.json';proxypath=ORG.HIER/'design_proxy/30.json';cleanpath=OLD.CLEAN/'30/display_geometry.json'
 obj=read_json(viewpath); integ=read_json(geopath);pr=read_json(proxypath);clean=read_json(cleanpath)
 oldview=obj['views']['expanded_complete_candidate'];ids0=set(oldview['space_ids']);ids=ids0|{'S071'}
 assert len(ids0)==91 and 'S071' not in ids0 and len(ids)==92
 assert {r['id'] for r in clean['rooms']}==ids0
 original=ORG.load(p0,index,ds)
 assert set(original['p'].space_ids)==ids0
 p=OLD.induced(p0,[i for i in p0.space_ids if i in ids])
 expected_add={tuple(sorted(e)) for e in patch['add_original_positive_pairs']}
 assert pairset(p,'positive')-pairset(original['p'],'positive')==expected_add
 assert pairset(p,'negative')==pairset(original['p'],'negative')
 room={r['space_id']:r for r in integ['rooms']}; sourcegeom=room['S071']['geometry']
 assert sourcegeom==patch['source_geometry']
 prox={r['space_id']:r for r in pr['nodes']};raw=prox['S071']
 assert raw['type']=='landscape' and raw['known']=='confirmed'
 # Candidate label derived from public platform label and original public-service scope; 
 # not an observed target organization or coordinate; preserve source and uncertain roof separately.
 side=dict(raw,name='景观平台',type='service',level='open_space',known='unknown',scope='shared_public_service',functional_zone='Z01',group_key=['shared_public_service','Z01'],derivation_evidence={'type':'candidate_semantic_public_platform','level':'annotation.level','known':'provisional_function_review_roof_unknown','scope':'raw_annotation.public_service','functional_zone':'candidate_public_amenity'})
 prox['S071']=side
 nodes=[prox[i] for i in p.space_ids]
 p=OLD.pure_proxy(p,{'nodes':nodes},index)
 # Recompute geometric historical outcomes from polygons across entire corrected sample.
 # Used ONLY for training-source historical profiles, never held-out inputs.
 shapes=[OLD.shape(room[i]['geometry']['polygon_px']) for i in p.space_ids]; valid=[x for x in shapes if x];assert valid
 bounds=np.array([r[5] for r in valid]);origin=bounds[:,:2].min(0);width=float(bounds[:,2].max()-origin[0]);total=sum(r[0] for r in valid); assert width>0 and total>0
 obs={r['region_id']:r for r in integ['observed_regions']};idrow={i:j for j,i in enumerate(p.space_ids)}
 geo=[];rids=[]
 for i,r in zip(p.space_ids,shapes):
  reg=room[i]['observed_region_ids'];rids.append(tuple(sorted(reg))); ext=[np.nan,np.nan]
  if len(reg)==1 and reg[0] in obs:
   mm=[idrow[x] for x in obs[reg[0]]['member_space_ids'] if x in idrow];assert idrow[i] in mm
   ext=[len(mm)/len(ids),sum(shapes[x][0] for x in mm if shapes[x] is not None)/total]
  geo.append([np.nan]*4+ext if r is None else [r[0]/total,r[1],r[2],r[3]]+ext)
 # Existing observed grouping only for train-side history; restored node is standalone (no fabricated group relation).
 hist={r['space_id']:r for r in obj['records']}
 rec={'space_id':'S071','primary_organization_id':'candidate:30:S071:public_platform','primary_organization_name':'景观平台','role':'shared_anchor_or_support','functional_zone':'Z01','board':'B01','source_name':raw['name'],'source_type':raw['type'],'candidate_type':'service','source_zone':raw['functional_zone'],'original_scope':room['S071']['baseline_semantics']['raw']['scope'],'source_level':'open_space','historical_status':'candidate_indoor_public_platform','reason':'explicit_public_platform_raw_scope; reviewed_walkable; roof_unknown; no new links','original_observed_region_ids':room['S071']['observed_region_ids'],'expanded_eligible':True,'strict_eligible':False}
 hist['S071']=rec;groups=defaultdict(list)
 for i in p.space_ids:groups[hist[i]['primary_organization_id']].append(i)
 org=[]
 for i in p.space_ids:
  r=hist[i];mem=groups[r['primary_organization_id']];same=sum(prox[x]['type']==prox[i]['type'] for x in mem)
  org.append([len(mem)/len(ids),len(mem),same/len(mem),float(bool(r['original_observed_region_ids']))])
 semantics={r['space_id']:r['baseline_semantics'] for r in integ['rooms']}
 # Historical confirmed labels kept exactly, candidate zone never promoted as original known anchor.
 assert semantics['S071']['functional_zone']=='not_applicable'
 hashes={'clean':sha(cleanpath),'integrated':sha(geopath),'proxy':sha(proxypath),'training_view':sha(viewpath),'candidate_overlay':sha(PATCH)}
 frozen={'original_raw':raw,'original_baseline_semantics':semantics['S071'],'candidate_semantics':side,'historical_organization_record':rec,'space_ids':list(p.space_ids),'positive_pairs':sorted(pairset(p,'positive')),'negative_pairs':sorted(pairset(p,'negative')),'new_unknown_pairs':len(ids0)-1,'source_hashes':hashes,'geometry_unchanged':True,'area_metric_valid':False}
 return {'p':p,'geo':np.array(geo),'org':np.array(org),'observed':rids,'nodes':nodes,'original':semantics,'hashes':hashes,'fold':obj['outer_fold']},frozen
def recheck(old,new):
 for split in old:
  for a,b in zip(old[split],new[split],strict=True):
   assert a.plan.space_ids==b.plan.space_ids and torch.equal(a.candidates(),b.candidates()) and torch.equal(a.labels,b.labels) and torch.equal(a.pairs,b.pairs)
   assert torch.equal(a.features,b.features) and torch.equal(a.pair_features.bits,b.pair_features.bits[:,:,:20])
 b=next(x for x in new['val'] if len(x.pair_features.typed[0]));dim=b.features.shape[1];w=b.pair_features.bits.shape[-1]
 assert (dim,w)==(165,47)
 torch.manual_seed(SEEDS[0]);m=X.LocalNet(dim,w,False);torch.manual_seed(SEEDS[0]);g=X.LocalNet(dim,w,True)
 assert torch.equal(m.first.weight,g.first.weight) and torch.equal(m.decode[0].weight,g.decode[0].weight)
 with torch.no_grad():
  p=b.candidates();assert torch.allclose(g(b.features,b.graph_for(g),p),g(b.features,b.graph_for(g),p.flip(1)),atol=1e-7,rtol=1e-6)
  ctx=b.pair_features;t=ctx.typed;z=torch.empty(0,dtype=torch.long);ctx.typed=(z,z,z,torch.empty(0),torch.zeros(len(b.features),dtype=torch.bool));assert torch.allclose(g(b.features,b.graph_for(g),p),m(b.features,b.graph_for(m),p),atol=1e-7,rtol=1e-6);ctx.typed=t
  delta=float((g(b.features,b.graph_for(g),p)-m(b.features,b.graph_for(m),p)).abs().max());assert delta>1e-9
 return dict(sample=b.plan.sample_id,dims=dim,pair_width=w,endpoint_swap=True,empty_graph_matches_MLP=True,propagation_delta=delta,parameters={'LocalMLP':sum(p.numel() for p in m.parameters()),'LocalGCN':sum(p.numel() for p in g.parameters())})
def load_all():
 ds=ResearchDataset();idx=read_json(DATASET/'features/node_features_index.json');ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[])
 meta={};freeze=None
 for p in ps:
  if p.sample_id=='30':meta[p.sample_id],freeze=fix_30(p,idx,ds)
  else:meta[p.sample_id]=ORG.load(p,idx,ds)
 old=read_json(X.BASE/'manifest.json')
 assert all(meta[i]['hashes']==h for i,h in old['input_hashes'].items() if i!='30')
 plans=[r['p'] for r in meta.values()];counts={'rooms':sum(len(p.space_ids) for p in plans),'positive':sum(len(p.positive_pairs) for p in plans),'negative':sum(len(p.negative_pairs) for p in plans),'candidates':sum(len(p.space_ids)*(len(p.space_ids)-1)//2 for p in plans)}
 counts['unknown']=counts['candidates']-counts['positive']-counts['negative'];assert counts==EXPECTED,counts
 fs=old['outer_folds'];assert len(fs)==5 and all(meta[s]['fold']==i for i,f in enumerate(fs) for s in f)
 return ds,idx,meta,fs,freeze,counts
def mk(mode):
 return OLD.Freq() if mode=='Frequency' else X.LocalNet(165,47,mode=='LocalGCN')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--qa-only',action='store_true');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 out=Path(args.out);ds,idx,meta,fs,frozen,counts=load_all()
 manifest=dict(counts=counts,outer_folds=fs,source_group_count=len({ds.source_group(i) for i in meta}),seeds=SEEDS,config=CFG,models=MODES,feature_names=X.NAMES,code_sha=sha(Path(__file__)),source=ds.split_sha256,protocol_sha=sha(HERE/'PROTOCOL.md'),dependencies={str(p.relative_to(ROOT)):sha(p) for p in [E/'local-pair-propagation-v1/experiment.py',E/'organization-v1-training/experiment.py',E/'clean-v2-three-models/experiment.py',E/'design-hierarchical-prior-v1/build_v2.py',E/'design-hierarchical-prior-v1/build.py',ROOT/'training/engine.py',ROOT/'training/data.py']},input_hashes={i:r['hashes'] for i,r in meta.items()})
 if args.replay:
  assert json.loads((out/'manifest.json').read_text(encoding='utf8'))==json.loads(json.dumps(manifest))
 else:
  out.mkdir(parents=True,exist_ok=False);write(out/'manifest.json',manifest);write(out/'frozen_case30.json',frozen)
 print('COUNTS VERIFIED',counts,flush=True)
 for k in map(int,args.folds.split(',')):
  sets={'test':fs[k],'val':fs[(k+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))}
  group={a:{ds.source_group(i) for i in ids} for a,ids in sets.items()};assert not any(group[a]&group[b] for a,b in [('train','val'),('train','test'),('val','test')])
  i=sets['val'][0];rs=meta[i]['nodes'];h=hist_by_source(sets['train'],{j:meta[j]['nodes'] for j in sets['train']},{j:meta[j]['original'] for j in sets['train']},ds);st=fitted(h)
  clean,_=graph_v2(rs,rs,st);mut=[r|dict(geometry=['fake'],actual_edges=['fake'],observed_region_ids=['fake'],primary_organization_id='fake') for r in rs];alter,_=graph_v2(mut,mut,st);assert clean==alter
  data,orig,diag=X.data_for(ds,sets,meta,idx);check=recheck(orig,data);check['forbidden_target_perturbation_invariance']=True
  folder=out/f'fold{k}'
  if args.replay:
   assert folder.exists()
   q=next((b for b in data['test'] if b.plan.sample_id=='30'),data['test'][0]);r=read_json(folder/'results.json');res={}
   for mode in MODES:
    key=f'{mode}_{SEEDS[0]}';m=mk(mode);path=folder/(key+'.pt');m.load_state_dict(torch.load(path,map_location='cpu',weights_only=True));m.eval() if hasattr(m,'eval') else None
    with torch.inference_mode():
     ij,score=score_candidate_chunks(m,q);bad=replace(q,plan=replace(q.plan,positive_pairs=(),negative_pairs=()),pairs=torch.empty((0,2),dtype=torch.long),labels=torch.empty(0));ij2,score2=score_candidate_chunks(m,bad);assert torch.equal(ij,ij2) and torch.equal(score,score2)
     arc=np.load(path.with_suffix('.npz'),allow_pickle=False);sid=q.plan.sample_id;assert np.array_equal(ij.numpy(),arc[sid+'_pairs']) and np.array_equal(candidate_labels(q,ij.numpy()),arc[sid+'_labels']);delta=float(np.max(np.abs(score.numpy()-arc[sid+'_scores'])));assert delta<=1e-6
     res[key]=dict(sample=sid,max_delta=delta,supervision_not_input=True)
   write(folder/'readback.json',res);print('READBACK',k,res,flush=True);continue
  folder.mkdir();write(folder/'data.json',dict(sets=sets,qa=check,graph=diag));print('QA',k,check,flush=True)
  if args.qa_only:continue
  tr,va,te=(data[s] for s in ('train','val','test'));rank=ValidationRanking(va);results={}
  # Export actual normalized H graph for every outer case for corrected typed RRF scoring.
  for b in te:
   sid=b.plan.sample_id;gg,_=graph_v2(meta[sid]['nodes'],meta[sid]['nodes'],st);gg.update(ids=list(b.plan.space_ids),sample_class=b.plan.sample_class);write(folder/'graphs'/f'{sid}.json',gg)
  for seed in SEEDS:
   for mode in MODES:
    torch.manual_seed(seed);model=mk(mode);t=time.monotonic()
    epoch,history=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{mode}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'))
    r=dict(best_epoch=epoch,history=history,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),seconds=round(time.monotonic()-t,3),parameters=sum(p.numel() for p in model.parameters()) if mode!='Frequency' else 0)
    if mode=='LocalGCN':
     r['gates']=torch.sigmoid(model.node_gate.detach()).tolist();states=[b.pair_features.typed for b in te]
     for b in te:
      z=torch.empty(0,dtype=torch.long);b.pair_features.typed=(z,z,z,torch.empty(0),torch.zeros(len(b.features),dtype=torch.bool))
     r['empty_graph_control']=X.score(model,te,ds,None)
     for b,s in zip(te,states):b.pair_features.typed=s
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),'seconds',r['seconds'],flush=True)
  write(folder/'complete.json',dict(count=len(results)))
 if not args.replay:write(out/'complete.json',dict(folds=args.folds,seeds=SEEDS,qa_only=args.qa_only))
if __name__=='__main__':main()

