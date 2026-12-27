"""Design-only functional hierarchy, matched relation-residual propagation test."""
from pathlib import Path
import sys, json, hashlib, importlib.util, argparse, copy, time, math
from collections import defaultdict,Counter
from dataclasses import replace
import numpy as np
import torch
from torch import nn
HERE=Path(__file__).resolve().parent; E=HERE.parent; ROOT=HERE.parents[1]; sys.path.insert(0,str(ROOT))
def imp(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
C=imp('courtyard_frozen_v1',E/'courtyard-corrected-v1/experiment.py')
X=C.X; ORG=C.ORG; OLD=C.OLD; T=X.T
from build_v2 import graph_v2,hist_by_source,fitted
from build import flags,BOARDS,CLINICAL,SUPPORT,CIRC
from training.engine import fit
from evaluation.ranking_diagnostics import ValidationRanking
from evaluation.relation_metrics import score_candidate_chunks,candidate_labels
from training.data import read_json
SEEDS=C.SEEDS;CFG=C.CFG
ROLES=('arrival','public_traffic','waiting','intake','clinical','care_support','staff_support','logistics','pharmacy','other_service')
KINDS=('department','zone','shared')
REL=tuple(T.RT)+('functional:to_group','functional:from_group','functional:to_domain','functional:from_domain',
  'functional:clinical_workflow:f','functional:clinical_workflow:r','functional:public_interface:f','functional:public_interface:r',
  'functional:staff_support:f','functional:staff_support:r','functional:logistics:f','functional:logistics:r','functional:pharmacy:f','functional:pharmacy:r')
RID={r:i for i,r in enumerate(REL)}
PAIR_NEW=('same_subgroup','same_department_subgroup','same_zone_subgroup','same_shared_subgroup','linked_subgroups','linked_named_department','public_to_department_group','both_grouped','both_small_subgroups','same_functional_role','both_explicit_departments','role_complement')
DIMS=165+42+len(ROLES)+len(KINDS)+2; WIDTH=47+len(PAIR_NEW)
MODES=('MatchedMLP','TypedGCN')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def role(r):
 t=r['type'];n=r['name'];fl=flags(r);s=r['scope']
 if t in ('entrance','vestibule'):return 'arrival'
 if t in ('corridor','vertical_core'):return 'public_traffic'
 if t=='hall' and fl['wait']:return 'waiting'
 if t in ('registration','triage') or fl['intake']:return 'intake'
 if t in ('pharmacy','pharmacy_counter','medication_preparation'):return 'pharmacy'
 if t in ('hospital_logistics','waste_handling','sterile_supply') or fl['logistics']:return 'logistics'
 if fl['staff'] or t in ('office','staff_support'):return 'staff_support'
 if t in CLINICAL:return 'clinical'
 if t in SUPPORT or t in ('toilet','building_services','building_control','equipment_room'):return 'care_support'
 if t in ('service','retail_service','hall'):return 'other_service'
 return None
def domain(r):
 fl=flags(r);z=r['functional_zone'];s=r['scope'];d=fl['dep']
 # department is admitted only by literal evidence; shared role requires explicitly shared scope or unambiguous public role/name.
 if d:return ('department',d,'virtual:department:'+d)
 if s=='shared_public_service' and z in ('Z01','Z14') and role(r) in ('arrival','public_traffic','waiting','intake','other_service'):return ('shared','public','virtual:zone:'+z)
 if z in BOARDS:return ('zone',z,'virtual:zone:'+z)
 return None
COMPLEMENTS=(
 ('arrival','intake','public_interface'),('arrival','public_traffic','public_interface'),('public_traffic','waiting','public_interface'),('public_traffic','intake','public_interface'),
 ('intake','waiting','clinical_workflow'),('waiting','clinical','clinical_workflow'),('clinical','care_support','clinical_workflow'),
 ('staff_support','clinical','staff_support'),('logistics','care_support','logistics'),('clinical','pharmacy','pharmacy'))
COMP={(a,b):r for a,b,r in COMPLEMENTS}
def group_key(r):
 d=domain(r);rl=role(r)
 return None if d is None or rl is None else (d[0],d[1],rl)
def build_groups(nodes):
 members=defaultdict(list);parent=defaultdict(set)
 for r in nodes:
  k=group_key(r)
  if k is not None:
   members[k].append(r['space_id']);parent[k].add(domain(r)[2])
 edges={}
 # Cross-role links only at functional-intent group level, never hard room access.
 by=defaultdict(list)
 for k in members:by[k[:2]].append(k)
 for _,ks in by.items():
  for a in ks:
   for b in ks:
    if (a[2],b[2]) in COMP:edges[a,b]=COMP[a[2],b[2]]
 shared=[k for k in members if k[0]=='shared' and k[2] in ('arrival','public_traffic','intake','waiting')]
 dept=[k for k in members if k[0]=='department' and k[2] in ('public_traffic','waiting','intake')]
 for a in shared:
  for b in dept:edges[a,b]='public_interface'
 return dict(members),dict(parent),edges
def normalize(src,dst,rid,conf,n):
 if not len(src):return torch.empty(0)
 a=src.numpy();b=dst.numpy();r=rid.numpy();c=conf.numpy()
 # Confidence and source degree used as relative, not absolute attenuation: normalize separately per receiver/relation.
 d=np.bincount(a,minlength=n);w=c/(1+d[a]/64.)**.5
 keys=b*len(REL)+r;tot=np.bincount(keys,weights=w,minlength=n*len(REL));active=(tot.reshape(n,len(REL))>0).sum(1)
 v=w/tot[keys]/active[b]
 assert np.allclose(np.bincount(b,weights=v,minlength=n)[active>0],1.,atol=1e-6)
 return torch.tensor(v,dtype=torch.float32)
def shuffle_types(src,dst,rid,conf,nreal,sid,n):
 # Fixed diagnostic permutation within endpoint role (room/virtual) directions; adjacency and label-free counts preserved.
 r=rid.numpy().copy();a=src.numpy();b=dst.numpy();rng=np.random.default_rng(20261207+int(sid))
 for x in (False,True):
  for y in (False,True):
   ii=np.flatnonzero(((a<nreal)==x)&((b<nreal)==y))
   if len(ii)>1:r[ii]=rng.permutation(r[ii])
 rr=torch.from_numpy(r);return rr,normalize(src,dst,rr,conf,n),int((rr!=rid).sum())
class Context(OLD.Context):
 pass
def augmented(base,graph,en):
 # Base H 165 and v13 47 candidate features are retained; add group summaries identically to both models.
 b,_=X.enrich(base,graph,en);ids=b.plan.space_ids;n=len(ids);index={i:j for j,i in enumerate(ids)}
 vn={v['id']:v['kind'] for v in graph['virtual_nodes']};vkeys=sorted(vn);vi={i:n+j for j,i in enumerate(vkeys)}
 byid={r['space_id']:r for r in en};members,parents,links=build_groups(en);keys=sorted(members);gix={k:j for j,k in enumerate(keys)}
 init_n=len(b.features);gidx={k:init_n+j for j,k in enumerate(keys)};nall=init_n+len(keys)
 feat=np.zeros((nall,DIMS),np.float32);feat[:init_n,:165]=b.features.numpy()
 membership=np.zeros((n,len(keys)),np.float32)
 for k,mem in members.items():
  ii=[index[z] for z in mem];memb=feat[ii,:165].mean(0);j=gidx[k];feat[j,:165]=memb
  vec=np.zeros(DIMS-165,np.float32);vec[:42]=memb[:42];vec[42+ROLES.index(k[2])]=1;vec[42+len(ROLES)+KINDS.index(k[0])]=1
  vec[-2]=min(1.,math.log1p(len(mem))/math.log(65));vec[-1]=float(len(mem)<=8)
  feat[j,165:]=vec;feat[ii,165:]=vec;membership[ii,gix[k]]=1
 assert np.all(membership.sum(1)<=1)
 # Explicit typed room-to-group membership and group-to-domain hierarchy.
 src,dst,rid,w,has=b.pair_features.typed;cf=b.pair_features.confidence
 edges={(int(a),int(z),int(r)):float(c) for a,z,r,c in zip(src,dst,rid,cf)}
 def emit(a,z,r,c):
  assert a!=z
  edges[a,z,RID[r]]=max(c,edges.get((a,z,RID[r]),0.))
 for k,mem in members.items():
  j=gidx[k];c=.8 if k[0]=='department' else .65
  for room in mem:emit(index[room],j,'functional:to_group',c);emit(j,index[room],'functional:from_group',c)
  for p in parents[k]:
   assert p in vi,(k,p);emit(j,vi[p],'functional:to_domain',c);emit(vi[p],j,'functional:from_domain',c)
 for (a,z),r in links.items():
  c=.75 if a[0]==z[0]=='department' else .5
  emit(gidx[a],gidx[z],f'functional:{r}:f',c);emit(gidx[z],gidx[a],f'functional:{r}:r',c)
 # Local pair descriptions: group relationships explicitly shared with matched MLP.
 M=membership;g=len(keys)
 same=(M@M.T)>0;kind_mats={kind:(M[:,[i for i,k in enumerate(keys) if k[0]==kind]]@M[:,[i for i,k in enumerate(keys) if k[0]==kind]].T)>0 for kind in KINDS}
 A=np.zeros((g,g),np.float32);AN=A.copy();AP=A.copy()
 for a,z in links:
  i,j=gix[a],gix[z];A[i,j]=A[j,i]=1
  if a[0]==z[0]=='department':AN[i,j]=AN[j,i]=1
  if set((a[0],z[0]))=={'shared','department'}:AP[i,j]=AP[j,i]=1
 grouped=M.sum(1)>0;small=np.array([bool(np.any(M[i])) and len(members[keys[int(M[i].argmax())]])<=8 for i in range(n)])
 roles=[role(byid[i]) for i in ids];dept=[flags(byid[i])['dep'] for i in ids]
 one=np.zeros((n,len(ROLES)),np.float32)
 for k,r in enumerate(roles):
  if r is not None:one[k,ROLES.index(r)]=1
 comp=np.zeros((len(ROLES),len(ROLES)),np.float32)
 for a,z in COMP:i,j=ROLES.index(a),ROLES.index(z);comp[i,j]=comp[j,i]=1.
 named=np.array([bool(d) for d in dept])
 new=np.stack((same,kind_mats['department'],kind_mats['zone'],kind_mats['shared'],(M@A@M.T)>0,(M@AN@M.T)>0,(M@AP@M.T)>0,grouped[:,None]&grouped[None,:],small[:,None]&small[None,:],(one@one.T)>0,named[:,None]&named[None,:],(one@comp@one.T)>0),axis=-1).astype(np.uint8)
 assert new.shape==(n,n,len(PAIR_NEW)) and np.array_equal(new,new.transpose(1,0,2))
 ctx=Context(np.concatenate([b.pair_features.bits.numpy(),new],axis=-1))
 e=np.array(sorted(edges),np.int64).reshape(-1,3);src,dst,rid=(torch.tensor(e[:,i].copy(),dtype=torch.long) for i in range(3));conf=torch.tensor([edges[tuple(row)] for row in e],dtype=torch.float32)
 weights=normalize(src,dst,rid,conf,nall);sh,sw,num=shuffle_types(src,dst,rid,conf,n,b.plan.sample_id,nall)
 ctx.rel=(src,dst,rid,weights);ctx.rel_shuffled=(src,dst,sh,sw);ctx.group_membership=M;ctx.groups=keys;ctx.new=new
 diag={'rooms':n,'virtual_old':init_n-n,'virtual_new':len(keys),'grouped':int(grouped.sum()),'group_membership_by_kind':dict(Counter(k[0] for k,mem in members.items() for _ in mem)),'group_links':len(links),'named_link':sum(a[0]==z[0]=='department' for a,z in links),'public_links':sum(set((a[0],z[0]))=={'shared','department'} for a,z in links),'typed_edges':len(e),'changed_labels_permutation':num,'pair_active':[float(new[:,:,i].mean()) for i in range(len(PAIR_NEW))]}
 # Report graph keeps original semantic room edges, augmented virtual functional groups separate from direct-access targets.
 graph=copy.deepcopy(graph);graph['functional_group_nodes']=[{'id':'functional:'+':'.join(k),'kind':k[0],'semantic_domain':k[1],'role':k[2],'members':mem,'source':'design_scope_zone_literal'} for k,mem in sorted(members.items())]
 graph['functional_group_links']=[{'source':'functional:'+':'.join(a),'target':'functional:'+':'.join(z),'relation':r,'is_physical_access':False} for (a,z),r in sorted(links.items())]
 # OLD adjacency is used solely as a placeholder by graph_for; custom typed sparse edges are obtained directly from ctx.
 return replace(b,features=torch.tensor(feat,dtype=torch.float32),pair_features=ctx),diag,graph
def data_for(ds,sets,meta,idx):
 train=sets['train'];groups={ds.source_group(i) for i in train}
 h=hist_by_source(train,{i:meta[i]['nodes'] for i in train},{i:meta[i]['original'] for i in train},ds)
 gh=[(meta[i]['p'],ds.source_group(i),meta[i]['geo']) for i in train];oh=[(meta[i]['p'],ds.source_group(i),meta[i]['org']) for i in train]
 allg=OLD.hist_fit(gh);allo=ORG.profile_fit(oh);alls=fitted(h)
 crossg={g:OLD.hist_fit([r for r in gh if r[1]!=g]) for g in groups};crosso={g:ORG.profile_fit([r for r in oh if r[1]!=g]) for g in groups};crosss={g:fitted(h,g) for g in groups}
 data={};diag={};export={}
 for split,ss in sets.items():
  data[split]=[];diag[split]={};export[split]={}
  for sid in ss:
   r=meta[sid];p=r['p'];g=ds.source_group(sid);gg=crossg[g] if split=='train' else allg;oo=crosso[g] if split=='train' else allo;st=crosss[g] if split=='train' else alls
   ff=OLD.hist_features(p,gg);org=ORG.profile(p,oo);b,_=ORG.hierarchical(p,ff,org,r['nodes'],st,idx)
   graph,en=graph_v2(r['nodes'],r['nodes'],st);b,_=T.make_typed(b,graph);bb,d,gr=augmented(b,graph,en);data[split].append(bb);diag[split][sid]=d;export[split][sid]=gr|{'sample_id':sid,'sample_class':p.sample_class,'ids':list(p.space_ids)}
   if split=='val' and sid==ss[0]:
    # Full design feature path invariance: source fitted coefficients fixed; forbidden target field and supervision mutation.
    alt=[x|{'geometry':'fake','reviewed_access':['fake'],'actual_edges':['fake'],'observed_region_ids':['fake'],'primary_organization_id':'fake','candidate_type':'fake'} for x in r['nodes']]
    altered=replace(p,positive_pairs=(),negative_pairs=());b2,_=ORG.hierarchical(altered,OLD.hist_features(altered,gg),ORG.profile(altered,oo),alt,st,idx);gr2,en2=graph_v2(alt,alt,st);b2,_=T.make_typed(b2,gr2);b2,_,_=augmented(b2,gr2,en2)
    assert torch.equal(bb.features,b2.features) and torch.equal(bb.pair_features.bits,b2.pair_features.bits)
    for a,z in zip(bb.pair_features.rel,b2.pair_features.rel):assert torch.equal(a,z)
 return data,diag,export
class RelBlock(nn.Module):
 def __init__(self,h):
  super().__init__();self.self_lin=nn.Linear(h,h);self.msg_lin=nn.Linear(h,h,bias=False)
  self.rel_scale=nn.Parameter(torch.zeros(len(REL),h));self.rel_bias=nn.Parameter(torch.zeros(len(REL),h))
  self.norm=nn.LayerNorm(h);self.gate=nn.Parameter(torch.tensor(0.)) # sigmoid .5, no cumulative tiny gate.
 def forward(self,h,ctx,mode):
  src,dst,rid,w=ctx.rel_shuffled if mode=='shuffled' else ctx.rel
  u=h[dst] if mode=='self' else h[src]
  msg=u*(1+torch.tanh(self.rel_scale[rid]))+self.rel_bias[rid]
  agg=torch.zeros_like(h);agg.index_add_(0,dst,msg*w[:,None])
  return self.norm(h+torch.relu(self.self_lin(h)+torch.sigmoid(self.gate)*self.msg_lin(agg)))
class MatchedNet(nn.Module):
 uses_pair_features=True
 def __init__(self,mode,hidden=64):
  super().__init__();self.mode=mode;self.first=nn.Linear(DIMS,hidden);self.blocks=nn.ModuleList([RelBlock(hidden),RelBlock(hidden)])
  self.decode=nn.Sequential(nn.Linear(4*hidden+WIDTH,hidden),nn.ReLU(),nn.Linear(hidden,1))
 def encode(self,features,adjacency):
  _,ctx=adjacency;h=torch.relu(self.first(features));base=h
  for layer in self.blocks:h=layer(h,ctx,self.mode)
  return base,h,ctx
 def score_pairs(self,enc,pairs):
  base,h,c=enc;a,b=base[pairs].unbind(1);x,y=h[pairs].unbind(1)
  return self.decode(torch.cat(((a-b).abs(),a*b,(x-y).abs(),x*y,c.select(pairs)),dim=1)).squeeze(-1)
 def forward(self,features,adjacency,pairs):return self.score_pairs(self.encode(features,adjacency),pairs)
def mk(mode):return MatchedNet('graph' if mode=='TypedGCN' else 'self')
def qa(data,k):
 p=next(b for b in data['val'] if len(b.pair_features.rel[0])>0)
 torch.manual_seed(SEEDS[0]);m=mk('MatchedMLP');torch.manual_seed(SEEDS[0]);g=mk('TypedGCN')
 assert all(torch.equal(a,b) for a,b in zip(m.state_dict().values(),g.state_dict().values()))
 assert sum(x.numel() for x in m.parameters())==sum(x.numel() for x in g.parameters())
 with torch.no_grad():
  ij=p.candidates();a=m(p.features,p.graph_for(m),ij);b=g(p.features,p.graph_for(g),ij);d=float((a-b).abs().max());assert d>1e-7
  assert torch.allclose(b,g(p.features,p.graph_for(g),ij.flip(1)),atol=1e-7,rtol=1e-6)
  g.mode='self';assert torch.equal(a,g(p.features,p.graph_for(g),ij))
 # Check all ordered full candidates/labels exactly equal corrected rerun.
 f=E/'courtyard-corrected-v1/run01'/f'fold{k}'/f'LocalMLP_{SEEDS[0]}.npz'
 with np.load(f,allow_pickle=False) as arc:
  for b in data['test']:
   sid=b.plan.sample_id;ij=b.candidates().numpy();assert np.array_equal(ij,arc[sid+'_pairs']) and np.array_equal(candidate_labels(b,ij),arc[sid+'_labels']) and np.array_equal(np.array(b.plan.space_ids),arc[sid+'_ids'])
 return {'sample':p.plan.sample_id,'dims':DIMS,'pair_width':WIDTH,'param_both':sum(x.numel() for x in m.parameters()),'shared_seed_same_weights':True,'message_off_equals_matched':True,'propagation_max_delta':d,'endpoint_swap':True,'all_target_geometry_supervision_invariance':True,'target_pairs_equal_corrected_archive':True}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);ap.add_argument('--folds',default='0,1,2,3,4');ap.add_argument('--replay',action='store_true');args=ap.parse_args()
 torch.set_num_threads(1);torch.use_deterministic_algorithms(True);out=Path(args.out)
 ds,idx,meta,fs,frozen,count=C.load_all();assert count==C.EXPECTED
 old=E/'courtyard-corrected-v1/run01/manifest.json';oldm=read_json(old);assert oldm['counts']==count and oldm['outer_folds']==fs and oldm['input_hashes']=={i:r['hashes'] for i,r in meta.items()}
 m={'counts':count,'outer_folds':fs,'source_groups':len({ds.source_group(i) for i in meta}),'seeds':SEEDS,'config':CFG,'models':MODES,'node_dims':DIMS,'pair_bits':WIDTH,'new_pair_features':PAIR_NEW,'typed_relations':REL,'base_manifest_sha':sha(old),'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'dependency_sha':{str(p.relative_to(ROOT)):sha(p) for p in (E/'courtyard-corrected-v1/experiment.py',E/'local-pair-propagation-v1/experiment.py',E/'typed-propagation-v1/experiment.py',ROOT/'training/engine.py')}}
 if args.replay:assert read_json(out/'manifest.json')==json.loads(json.dumps(m))
 else:out.mkdir(parents=True,exist_ok=False);write(out/'manifest.json',m)
 print('COUNTS',count,flush=True)
 for k in map(int,args.folds.split(',')):
  sets={'test':fs[k],'val':fs[(k+1)%5],'train':sorted(sum([fs[j] for j in range(5) if j not in(k,(k+1)%5)],[]))}
  gg={a:{ds.source_group(i) for i in ids} for a,ids in sets.items()};assert not any(gg[a]&gg[b] for a,b in [('train','val'),('train','test'),('val','test')])
  data,diag,graphs=data_for(ds,sets,meta,idx);check=qa(data,k);folder=out/f'fold{k}'
  tr,va,te=(data[s] for s in ('train','val','test'))
  if args.replay:
   b=next((b for b in te if b.plan.sample_id=='30'),te[0]);valid={}
   for arm in MODES:
    key=f'{arm}_{SEEDS[0]}';model=mk(arm);p=folder/(key+'.pt');model.load_state_dict(torch.load(p,map_location='cpu',weights_only=True));model.eval()
    with torch.inference_mode():
     ij,sco=score_candidate_chunks(model,b);arc=np.load(p.with_suffix('.npz'),allow_pickle=False);sid=b.plan.sample_id;delta=float(np.max(np.abs(arc[sid+'_scores']-sco.numpy())));assert delta<=1e-6 and np.array_equal(ij.numpy(),arc[sid+'_pairs'])
     valid[key]={'sample':sid,'delta':delta}
   write(folder/'readback.json',valid);print('REPLAY',k,valid,flush=True);continue
  folder.mkdir();write(folder/'data.json',dict(sets=sets,graph=diag,qa=check));print('QA',k,check,'groups',sum(x['grouped'] for x in diag['test'].values()),flush=True)
  for sid,gr in graphs['test'].items():write(folder/'graphs'/f'{sid}.json',gr)
  rank=ValidationRanking(va);results={}
  for seed in SEEDS:
   for arm in MODES:
    torch.manual_seed(seed);model=mk(arm);t=time.monotonic();epoch,h=fit(model,tr,va,CFG,seed,validation_ranking=rank);key=f'{arm}_{seed}'
    torch.save(model.state_dict(),folder/(key+'.pt'));r=dict(best_epoch=epoch,history=h,val=X.score(model,va,ds,None),outer=X.score(model,te,ds,folder/(key+'.npz')),checkpoint_sha=sha(folder/(key+'.pt')),prediction_sha=sha(folder/(key+'.npz')),parameters=sum(p.numel() for p in model.parameters()),seconds=round(time.monotonic()-t,2))
    if arm=='TypedGCN':
     r['gates']=[float(torch.sigmoid(block.gate.detach())) for block in model.blocks];model.mode='self';r['same_weight_message_off']=X.score(model,te,ds,None);model.mode='shuffled';r['same_weight_relation_shuffled']=X.score(model,te,ds,None);model.mode='graph'
    results[key]=r;write(folder/'results.json',results);print('RESULT',k,key,epoch,round(r['outer']['overall']['recall'],6),r['seconds'],flush=True)
  write(folder/'complete.json',{'count':len(results)})
 if not args.replay:write(out/'complete.json',{'folds':args.folds,'seeds':SEEDS})
if __name__=='__main__':main()


