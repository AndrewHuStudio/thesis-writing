"""Organization data training; reuse frozen grouped protocol and prior audited runner."""
import argparse,hashlib,importlib.util,sys,json,math,warnings
from pathlib import Path
from collections import defaultdict,Counter
from dataclasses import replace
import numpy as np
import torch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'experiments'/'design-hierarchical-prior-v1'))
from build_v2 import hist_by_source,fitted,graph_v2
def loadmod(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
OLD=loadmod('clean_previous',ROOT/'experiments'/'clean-v2-three-models'/'experiment.py')
from training.data import ResearchDataset,prepare_plan,read_json,DATASET
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from models.relation import normalized_adjacency
from prior_rules_p1 import RULE_FAMILY
BASE=ROOT.parent/'p-平面标注与数据处理';ORG=BASE/'organization-eligibility-v1-20261225'/'full'
HIER=BASE/'hierarchy-v1-20261225'/'full';INTEG=BASE/'annotation-qa-v1-20261225'/'integrated'
MODES=('baseline','hierarchical','observed_condition');CFG=OLD.CFG;SEEDS=OLD.SEEDS
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,o):p.write_text(json.dumps(o,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
def tp(a,b):return tuple(sorted((a,b)))
def load(orig,index,ds):
 p,f,boxes,centers,region,hashes=OLD.readplan(orig,index)
 op=ORG/orig.sample_id/'training-view.json';doc=read_json(op);view=doc['views']['expanded_complete_candidate'];ids=set(view['space_ids'])
 assert doc['source_group']==ds.source_group(orig.sample_id) and ids<=set(p.space_ids)
 ii=[j for j,i in enumerate(p.space_ids) if i in ids]
 p=OLD.induced(p,[p.space_ids[j] for j in ii])
 a=HIER/'design_proxy'/f'{p.sample_id}.json';source=read_json(a);p=OLD.pure_proxy(p,source,index)
 assert {tp(p.space_ids[i],p.space_ids[j]) for i,j in p.positive_pairs}=={tp(*e) for e in view['positive_pairs']}
 assert {tp(p.space_ids[i],p.space_ids[j]) for i,j in p.negative_pairs}=={tp(*e) for e in view['negative_pairs']}
 proxy={r['space_id']:r for r in source['nodes']}
 rows=[proxy[i] for i in p.space_ids]
 hist={r['space_id']:r for r in doc['records']}
 groups=defaultdict(list)
 for i in p.space_ids:groups[hist[i]['primary_organization_id']].append(i)
 # Training-source-only organizational outcomes (historical candidate groups may depend on observed graph).
 # Never include target group data in design inference; source profiles only.
 org=[];observed=[]
 for i in p.space_ids:
  r=hist[i];mem=groups[r['primary_organization_id']]
  same=sum(proxy[x]['type']==proxy[i]['type'] for x in mem)
  obs=tuple(sorted(r['original_observed_region_ids']))
  org.append([len(mem)/len(ids),len(mem),same/len(mem),float(bool(obs))])
  observed.append(obs)
 inte=read_json(INTEG/p.sample_id/'integrated.json');original={r['space_id']:r['baseline_semantics'] for r in inte['rooms']}
 return {'p':p,'geo':f[ii,:6],'org':np.array(org),'observed':observed,'nodes':rows,'original':original,'hashes':hashes|{'training_view':sha(op)},'fold':doc['outer_fold']}
def type_codes(p):
    x=p.node_features[:,:42]
    return np.where(x.sum(1)==1,x.argmax(1),-1)
def profile_fit(records):
 per=defaultdict(list)
 for p,g,a in records:
  t=type_codes(p)
  for k,v in zip(t,a):per[(g,int(k))].append(v)
 by=defaultdict(list)
 for (g,k),vs in per.items():by[k].append(np.median(vs,axis=0))
 pri={}
 for k,vs in by.items():
  if len(vs)>=3:pri[k]=np.median(vs,axis=0)
 q=np.quantile(np.concatenate([r[2] for r in records]),[1/3,2/3],axis=0)
 return pri,q
def profile(p,fit_):
 pri,q=fit_;x=np.array([pri.get(int(k),np.full(len(q[0]),np.nan)) for k in type_codes(p)])
 return OLD.bin_features(x,q)
def encode_rows(nodes,index):
 x=np.zeros((len(nodes),74),np.uint8)
 for i,r in enumerate(nodes):
  for k,b in index['blocks'].items():
   if r[k] in b['codes']:x[i,b['start']+b['codes'].index(r[k])]=1
 return x
def sem_pair(x,base):
 bits=OLD.semantic_context(replace(base,node_features=x))
 return bits
def room_pairs(graph,ids):
 idx={r:i for i,r in enumerate(ids)};t=np.zeros((len(ids),len(ids),5),np.uint8)
 kinds=('clinical_workflow','public_service','circulation','staff_support','logistics');ed=[]
 for e in graph['room_edges']:
  i,j=sorted((idx[e['source']],idx[e['target']]));ed.append((i,j,'hierarchical'))
  for r in e['relations']:
   if r['type'] in kinds:
    z=kinds.index(r['type']);t[i,j,z]=t[j,i,z]=1
 return t,tuple(sorted(set(ed)))
def hierarchical(p,geo_bits,org_bits,nodes,st,index,observed=None):
 graph,en=graph_v2(nodes,nodes,st)
 # Preserve original masked proxy fields plus tentative proposed semantic fields; uncertainty flag provided.
 emap={r['space_id']:r for r in en};en=[emap[i] for i in p.space_ids];x=encode_rows(en,index)
 n=len(p.space_ids);idx={i:j for j,i in enumerate(p.space_ids)}
 vnodes={v['id']:v['kind'] for v in graph['virtual_nodes']};links=[(e['source'],e['target']) for e in graph['hierarchy_edges']]
 if observed is not None:
  for i,rs in zip(p.space_ids,observed):
   for r in rs:
    key='virtual:observed:'+r;vnodes[key]='observed_region';links.append((i,key))
 vkeys=sorted(vnodes);virt={k:n+j for j,k in enumerate(vkeys)};allidx=idx|virt
 memberships={i:set() for i in idx};members=defaultdict(set)
 for a,b in links:
  if a in idx and b in virt:memberships[a].add(b);members[b].add(a)
  if b in idx and a in virt:memberships[b].add(a);members[a].add(b)
 # Shared binary descriptors exposed to Frequency, MLP and GCN.
 flags=np.zeros((n,9),np.uint8);group_presence=np.zeros((n,42),np.uint8);pair=np.zeros((n,n,8),np.uint8)
 virtualkinds=('zone','named_department_intent','role_intent','board','observed_region')
 for i,id in enumerate(p.space_ids):
  mm=memberships[id]
  for j,k in enumerate(virtualkinds):flags[i,j]=int(any(vnodes[v]==k for v in mm))
  flags[i,5]=int(graph['semantic_completion'][id]['old_zone']!=en[i]['functional_zone'])
  maxsize=max((len(members[v]) for v in mm),default=0)
  flags[i,6:]=[int(maxsize>=a) for a in (2,8,20)]
  others=set().union(*(members[v] for v in mm)) if mm else set()
  if others:group_presence[i]=x[[idx[k] for k in sorted(others)],:42].max(0)
 for i,id in enumerate(p.space_ids):
  a=memberships[id]
  for j in range(i+1,n):
   b=memberships[p.space_ids[j]];common=a&b
   bits=[int(any(vnodes[v]==k for v in common)) for k in virtualkinds]+[int(bool(a) and bool(b)),int(bool(common)),int(bool(a) or bool(b))]
   pair[i,j]=pair[j,i]=bits
 rb,ed=room_pairs(graph,p.space_ids);ctx=np.concatenate([sem_pair(x,p),rb,pair],axis=-1)
 real=np.concatenate([x,geo_bits,org_bits,flags,group_presence],axis=1)
 # Group nodes encode OR of own members and declared kind; graph context is shared, only propagation differs.
 d=real.shape[1];vv=np.zeros((len(vkeys),d),np.uint8)
 for j,k in enumerate(vkeys):
  if members[k]:vv[j]=real[[idx[i] for i in sorted(members[k])]].max(0)
  kind=vnodes[k]
  if kind in virtualkinds:vv[j,74+24+16+virtualkinds.index(kind)]=1
 edges={(i,j,'room') for i,j,_ in ed}
 for a,b in links:
  if a in allidx and b in allidx and a!=b:
   i,j=sorted((allidx[a],allidx[b]));edges.add((i,j,'hierarchy'))
 actual=replace(p,node_features=real,prior_edges=ed)
 b=OLD.batch(actual,ctx)
 allfeat=torch.tensor(np.concatenate([real,vv],axis=0),dtype=torch.float32)
 adjacency=normalized_adjacency(len(allfeat),tuple(sorted(edges)),torch.device('cpu'))
 b=replace(b,features=allfeat,adjacency=adjacency)
 return b,{'real_nodes':n,'virtual_nodes':len(vkeys),'room_edges':len(ed),'all_edges':len(edges),'tentative_zones':int(flags[:,5].sum()),'observed_memberships':int(flags[:,4].sum()),'room_active':len({i for a,b,_ in ed for i in (a,b)})}
def data_for(ds,sets,meta,index):
 train=sets['train']
 gr={sid:meta[sid]['nodes'] for sid in train};ori={sid:meta[sid]['original'] for sid in train}
 h=hist_by_source(train,gr,ori,ds)
 gh=[(meta[i]['p'],ds.source_group(i),meta[i]['geo']) for i in train]
 oh=[(meta[i]['p'],ds.source_group(i),meta[i]['org']) for i in train]
 groups={ds.source_group(i) for i in train}
 allg=OLD.hist_fit(gh);allo=profile_fit(oh);allsem=fitted(h)
 crossg={g:OLD.hist_fit([r for r in gh if r[1]!=g]) for g in groups};crosso={g:profile_fit([r for r in oh if r[1]!=g]) for g in groups};crosss={g:fitted(h,g) for g in groups}
 result={m:{} for m in MODES};diag={m:{} for m in MODES}
 for split,ids in sets.items():
  for m in MODES:result[m][split]=[];diag[m][split]=[]
  for i in ids:
   row=meta[i];p=row['p'];g=ds.source_group(i)
   gg=crossg[g] if split=='train' else allg;oo=crosso[g] if split=='train' else allo;ss=crosss[g] if split=='train' else allsem
   ff=OLD.hist_features(p,gg);org=profile(p,oo)
   b=OLD.batch(OLD.append(p,ff),OLD.semantic_context(p))
   result['baseline'][split].append(b);diag['baseline'][split].append(OLD.desc(p))
   hb,hd=hierarchical(p,ff,org,row['nodes'],ss,index)
   ob,od=hierarchical(p,ff,org,row['nodes'],ss,index,row['observed'])
   result['hierarchical'][split].append(hb);diag['hierarchical'][split].append(hd)
   result['observed_condition'][split].append(ob);diag['observed_condition'][split].append(od)
   # H does not receive target org or observed fields; perturbing node payload leaves graph features invariant.
   if split!='train':
    alt=[r|{'actual_edges':['fake'],'geometry':['fake'],'primary_organization_id':'fake','candidate_type':'fake','observed_region_ids':['fake']} for r in row['nodes']]
    h2,_=hierarchical(p,ff,org,alt,ss,index)
    assert torch.equal(hb.features,h2.features) and torch.equal(hb.pair_features.bits,h2.pair_features.bits) and torch.equal(hb.adjacency,h2.adjacency)
 return result,diag
def qa(d):
 for split in d['baseline']:
  for a,b,c in zip(*(d[m][split] for m in MODES),strict=True):
   for q in (b,c):assert a.plan.space_ids==q.plan.space_ids and torch.equal(a.pairs,q.pairs) and torch.equal(a.labels,q.labels) and torch.equal(a.candidates(),q.candidates())
 b=next(x for x in d['hierarchical']['val'] if x.features.shape[0]>len(x.plan.space_ids))
 width=b.pair_features.bits.shape[-1];dims=b.features.shape[1];m=OLD.Net(dims,width,False);g=OLD.Net(dims,width,True);g.load_state_dict(m.state_dict())
 with torch.no_grad():
  ctx=b.graph_for(g);pairs=b.candidates()
  assert torch.equal(m(b.features,ctx,pairs),g(b.features,(torch.eye(len(b.features)),ctx[1]),pairs))
  assert torch.allclose(g(b.features,ctx,pairs),g(b.features,ctx,pairs.flip(1)),atol=1e-7,rtol=1e-6)
  delta=float((g(b.features,ctx,pairs)-m(b.features,ctx,pairs)).abs().max());assert delta>1e-7
 return {'sample':b.plan.sample_id,'identity_swap_and_candidate_match':True,'graph_effect':delta,'real_nodes':len(b.plan.space_ids),'augmented_nodes':len(b.features),'target_org_geometry_perturbation':True}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['qa','run']);ap.add_argument('--out',required=True);args=ap.parse_args()
 out=Path(args.out);out.mkdir(parents=True,exist_ok=False);torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
 ds=ResearchDataset();index=read_json(DATASET/'features/node_features_index.json')
 ps=sum((list(ds.plans(s)) for s in ('train','val','test')),[]);meta={p.sample_id:load(p,index,ds) for p in ps}
 assert sum(len(x['p'].space_ids) for x in meta.values())==10355
 ps=[x['p'] for x in meta.values()];counts={'rooms':sum(len(p.space_ids) for p in ps),'positive':sum(len(p.positive_pairs) for p in ps),'negative':sum(len(p.negative_pairs) for p in ps),'candidates':sum(len(p.space_ids)*(len(p.space_ids)-1)//2 for p in ps)}
 counts['unknown']=counts['candidates']-counts['positive']-counts['negative']
 assert counts=={'rooms':10355,'positive':10474,'negative':10843,'candidates':914852,'unknown':893535},counts
 fs=read_json(ROOT/'experiments'/'clean-v2-three-models'/'run01'/'manifest.json')['outer_folds'];assert all(meta[s]['fold']==i for i,f in enumerate(fs) for s in f)
 manifest={'counts':counts,'outer_folds':fs,'config':CFG,'seeds':SEEDS,'input_hashes':{i:r['hashes'] for i,r in meta.items()},'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'source_split':ds.split_sha256,'dependencies':{str(x.relative_to(ROOT)):sha(x) for x in (ROOT/'experiments'/'clean-v2-three-models'/'experiment.py',ROOT/'experiments'/'design-hierarchical-prior-v1'/'build.py',ROOT/'experiments'/'design-hierarchical-prior-v1'/'build_v2.py',ROOT/'training'/'engine.py',ROOT/'models'/'relation.py')}}
 write(out/'manifest.json',manifest);print('COUNTS VERIFIED',counts,flush=True)
 for k in range(5):
  v=(k+1)%5;sets={'test':fs[k],'val':fs[v],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,v)],[]))}
  gg={s:{ds.source_group(i) for i in ids} for s,ids in sets.items()};assert not any(gg[a]&gg[b] for a,b in [('train','val'),('train','test'),('val','test')])
  d,diag=data_for(ds,sets,meta,index);check=qa(d)
  folder=out/f'fold{k}';folder.mkdir();write(folder/'data.json',{'sets':sets,'qa':check,'graph_summary':diag,'features':{m:[d[m]['train'][0].features.shape[1],d[m]['train'][0].pair_features.bits.shape[-1]] for m in MODES}})
  print('QA',k,check,flush=True)
  if args.mode=='qa':continue
  results={}
  for mode in MODES:
   tr,va,te=(d[mode][s] for s in ('train','val','test'));rank=ValidationRanking(va)
   for seed in SEEDS:
    for name in ('Frequency','MLP','GCN'):
     torch.manual_seed(seed);model=OLD.Freq() if name=='Frequency' else OLD.Net(tr[0].features.shape[1],tr[0].pair_features.bits.shape[-1],name=='GCN')
     e,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{mode}_{name}_{seed}'
     torch.save(model.state_dict(),folder/(key+'.pt'))
     r={'best_epoch':e,'history':h,'val':OLD.score(model,va,ds),'outer':OLD.score(model,te,ds,folder/(key+'.npz')),'checkpoint_sha':sha(folder/(key+'.pt')),'prediction_sha':sha(folder/(key+'.npz'))}
     if name=='GCN':r['identity_control']=OLD.score(model,tuple(replace(b,adjacency=torch.eye(len(b.features))) for b in te),ds)
     results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,e,round(r['outer']['overall']['recall'],5),flush=True)
  write(folder/'complete.json',{'count':len(results)})
 write(out/'complete.json',{'folds':5,'mode':args.mode})
if __name__=='__main__':main()


