"""Independent hierarchical design prior; no training, no geometry predictor."""
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import json,hashlib,sys,math,re,random
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from training.data import ResearchDataset,read_json,DATASET
from prior_rules_p1 import Space,build_edges,RULE_FAMILY
BASE=ROOT.parent/'p-平面标注与数据处理'
CLEAN=BASE/'geometry-clean-v2-20261225'/'full-final'
HIER=BASE/'hierarchy-v1-20261225'/'full'
FOLD=ROOT/'experiments'/'clean-v2-three-models'/'run01'/'manifest.json'
BOARDS={f'Z{i:02}':('B01' if i<=5 else 'B02' if i<=10 else 'B03') for i in range(1,15)}
BOARD_LABELS={'B01':'普通门诊核心功能','B02':'独立医疗业务功能','B03':'建筑共享与运行保障功能'}
# Lexical evidence only: existing department names, NOT a taxonomy or new semantic node class.
TOKENS=tuple(sorted(set('心血管内科 神经内科 消化内科 呼吸内科 内分泌科 肾内科 风湿免疫科 血液科 感染科 心胸外科 神经外科 普通外科 泌尿外科 肝胆外科 胃肠外科 甲乳外科 口腔颌面外科 骨科 创伤科 烧伤科 肛肠科 眼科 耳鼻咽喉科 耳鼻喉科 口腔科 皮肤科 整形科 儿科 新生儿科 妇科 产科 妇产科 内科 外科 全科医疗科 全科门诊 老年科 中医科 针灸科 康复科 急诊科 急诊 发热门诊 感染门诊 预防保健科 体检中心 健康管理中心 检验科 病理科 影像科 放射科 超声科 核医学科 输血科 药剂科 麻醉科 手术室 消毒供应中心 内镜中心 血液透析中心 生殖医学科 精神科 心理科 肿瘤科 营养科 乳腺科'.split()),key=lambda s:(-len(s),s)))
CLINICAL={'consultation','examination','treatment','imaging','rehabilitation','observation','resuscitation','operating_room','isolation','laboratory','ward'}
SUPPORT={'nurse_station','patient_preparation','medication_preparation','equipment_room','auxiliary_room','storage','staff_support','office','service_work_area'}
CIRC={'corridor','entrance','vestibule','vertical_core'}
def write(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def department(name):
 hits=[]
 for token in TOKENS:
  for m in re.finditer(re.escape(token),name):
   if any(m.start()>=a and m.end()<=b for a,b,_ in hits):continue
   hits.append((m.start(),m.end(),token))
 vals=sorted({t for _,_,t in hits})
 return (vals[0] if len(vals)==1 else None,vals)
def flags(r):
 n=r['name'];t=r['type'];d,amb=department(n)
 return {'dep':d,'ambiguous':amb if len(amb)>1 else [],'wait':t=='hall' and ('候诊' in n or '等候' in n),'public_hall':t=='hall' and any(k in n for k in ('门诊大厅','医院大厅','主入口大厅','医疗街','公共大厅')),'intake':t in ('registration','triage') or (t=='service' and any(k in n for k in ('导医','分诊','咨询台'))),'clinical':t in CLINICAL,'support':t in SUPPORT,'circ':t in CIRC,'staff':any(k in n for k in ('医护','医生','护士','职工','医务','医师','工作人员')) and t in SUPPORT|CIRC|{'toilet'},'logistics':any(k in n for k in ('污物','污洗','清洁','后勤','配送','物流','洁净','消毒','库房')) and t in SUPPORT|CIRC|{'hospital_logistics','waste_handling','sterile_supply'},'infectious':r['scope']=='infectious_outpatient' or r['functional_zone']=='Z07' or d in ('发热门诊','感染门诊','感染科')}
def tp(a,b):return tuple(sorted((a,b)))
def legacy(nodes):
 s=[Space(*(r[k] for k in ('type','level','known','scope','functional_zone'))) for r in nodes]
 ed,truncated=build_edges(s)
 return [(nodes[i]['space_id'],nodes[j]['space_id'],r) for i,j,r in ed],truncated
def make_graph(nodes,support):
 # whitelist pure fields, IDs used only for joining.
 nodes=[{k:r[k] for k in ('space_id','name','type','level','known','scope','functional_zone')} for r in nodes]
 idx={r['space_id']:r for r in nodes};assert len(idx)==len(nodes)
 fl={i:flags(r) for i,r in idx.items()}; deps=defaultdict(list);unknown=[]
 for i,f in fl.items():
  if f['dep']:deps[f['dep']].append(i)
  else:unknown.append({'id':i,'name':idx[i]['name'],'reason':'ambiguous_literal' if f['ambiguous'] else 'no_explicit_department_name','alternatives':f['ambiguous']})
 old,trunc=legacy(nodes)
 edges={};virt={};hier=[]
 def add(a,b,kind,reason,confidence,source='design_name_type_rule'):
  if a==b or (fl[a]['infectious'] != fl[b]['infectious']):return
  key=tp(a,b);r=edges.setdefault(key,{'source':key[0],'target':key[1],'relations':[]})
  item={'type':kind,'reason':reason,'confidence':confidence,'source':source}
  n=support.get(tp(idx[a]['type'],idx[b]['type']),0)
  if n>=3:item['training_observed_region_source_support']=n
  if item not in r['relations']:r['relations'].append(item)
 def vnode(id,kind,label):virt[id]={'id':id,'kind':kind,'label':label,'is_real_room':False}
 def h(a,b,kind,reason,confidence):hier.append({'source':a,'target':b,'type':kind,'reason':reason,'confidence':confidence,'source_kind':'explicit_semantics_not_access'})
 for a,b,r in old:add(a,b,'legacy_'+RULE_FAMILY[r],r,'existing_rule','prior_rules_p1')
 # Known zone/board membership is not room-room linkage.
 for i,r in idx.items():
  z=r['functional_zone'];d=fl[i]['dep']
  if z in BOARDS:
   zn='virtual:zone:'+z;bn='virtual:board:'+BOARDS[z]
   vnode(zn,'zone',z);vnode(bn,'board',BOARD_LABELS[BOARDS[z]])
   h(i,zn,'belongs_to','原名称/用途推导的功能分区','medium')
   h(zn,bn,'belongs_to','既有14区到三板块映射','high')
  if d:
   dn='virtual:department:'+d;vnode(dn,'named_department_intent',d)
   h(i,dn,'belongs_to','原名称专科字面命中，不等于成品科室物理组团','medium')
 # One named department may contain several function zones; no invented zone assignment; link observed role membership upward.
 for d,ids in deps.items():
  for z in sorted({idx[i]['functional_zone'] for i in ids}&BOARDS.keys()):
   h('virtual:department:'+d,'virtual:zone:'+z,'classification_context','成员已有功能分类，非物理归属','medium')
  # Unique heterotypic anchors only; no complete same-zone or same-department clique.
  for anchor_role,target_role,relation in [('wait','clinical','clinical_workflow'),('intake','clinical','clinical_workflow'),('circ','clinical','circulation'),('staff','clinical','staff_support'),('logistics','support','logistics')]:
   aa=[i for i in ids if fl[i][anchor_role]];bb=[i for i in ids if fl[i][target_role] and not fl[i][anchor_role]]
   if len(aa)!=1:continue
   a=aa[0]
   if len(bb)>24:continue
   for b in bb:
    if idx[a]['type']!=idx[b]['type']:add(a,b,relation,f'同名科室 {d}：明确异类功能角色，不等于直接通行','medium')
 # Explicit unique public hall -> intake/wayfinding/shared waiting interfaces.
 halls=[i for i,f in fl.items() if f['public_hall'] and not f['infectious']]
 if len(halls)==1:
  a=halls[0];bb=[i for i,f in fl.items() if (f['intake'] or f['wait']) and not f['infectious'] and i!=a]
  if len(bb)<=24:
   for b in bb:add(a,b,'public_service','唯一字面公共门诊大厅与导诊/候诊服务关系，非门洞','medium')
 # Small unambiguous inventory: known N, one explicit waiting/corridor anchor; competing literal departments abstain.
 if len(nodes)<=40 and len(deps)<=1:
  for anchor_role,target_role,relation in [('wait','clinical','clinical_workflow'),('circ','clinical','circulation')]:
   aa=[i for i,f in fl.items() if f[anchor_role] and not f['infectious']];bb=[i for i,f in fl.items() if f[target_role] and not f['infectious'] and not f[anchor_role]]
   if len(aa)==1 and 0<len(bb)<=16:
    for b in bb:add(aa[0],b,relation,'小规模库存仅一明确角色锚点；规划关系待设计确认','low')
 # Explicit staff/logistics corridor by name anchors only, never arbitrary room-room pairs.
 for role,relation in [('staff','staff_support'),('logistics','logistics')]:
  aa=[i for i,f in fl.items() if f[role] and f['circ']];bb=[i for i,f in fl.items() if f[role] and not f['circ']]
  if len(aa)==1 and 0<len(bb)<=20:
   for b in bb:
    if not fl[aa[0]]['dep'] or not fl[b]['dep'] or fl[aa[0]]['dep']==fl[b]['dep']:
     add(aa[0],b,relation,'唯一明确专用交通角色与对应服务库存，非实际流线','medium')
 # Unique entrance / corridor pair only when names give matching medical service intent: not geometry.
 for d,ids in deps.items():
  entrances=[i for i in ids if idx[i]['type']=='entrance'];corridors=[i for i in ids if idx[i]['type']=='corridor']
  if len(entrances)==1 and len(corridors)==1:add(entrances[0],corridors[0],'circulation','同名业务入口与同名通道角色','medium')
 # Unresolved functional intent virtual buckets: deliberately NOT counted as room-only coverage.
 for role,lab in [('wait','候诊服务意图'),('intake','导诊与登记意图'),('circ','公共交通意图'),('staff','医护服务意图'),('logistics','后勤服务意图')]:
  ids=[i for i,f in fl.items() if f[role]]
  if ids:
   vid='virtual:intent:'+role;vnode(vid,'role_intent',lab)
   for i in ids:h(i,vid,'role_intent','库存名称/用途角色；无空间通行保证','low')
 # Category-level cooperation is permitted only when both virtual endpoints are backed by actual inventory.
 # These explicit semantic priors never create a room edge or a claim of a walkable connection.
 for a,b,k,reason in [
 ('Z01','Z02','public_service','公共服务与门诊诊察的就诊组织意图'),
 ('Z02','Z03','clinical_workflow','诊察与检查检验医技的转诊协作意图'),
 ('Z02','Z04','clinical_workflow','诊察与治疗处置康复的业务协作意图'),
 ('Z02','Z05','clinical_workflow','诊察与药事服务的取药协作意图'),
 ('Z11','Z02','staff_support','已知医护办公与诊察区服务意图'),
 ('Z11','Z03','staff_support','已知医护办公与医技区服务意图'),
 ('Z12','Z04','logistics','医疗辅助后勤与治疗处置的物资服务意图'),
 ('Z12','Z03','logistics','医疗辅助后勤与医技的物资服务意图'),
 ('Z14','Z01','circulation','交通与公共服务的出入组织意图')]:
  x,y='virtual:zone:'+a,'virtual:zone:'+b
  if x in virt and y in virt:h(x,y,k,reason+'；非实际门/路线','low')
 for a,b,k,reason in [
 ('intake','wait','public_service','导诊登记到候诊的服务意图'),
 ('wait','circ','circulation','候诊与交通的组织意图'),
 ('staff','circ','staff_support','医护服务与交通协调意图，不共享患者路径假设'),
 ('logistics','circ','logistics','后勤服务与交通协调意图，未确定路线')]:
  x,y='virtual:intent:'+a,'virtual:intent:'+b
  if x in virt and y in virt:h(x,y,k,reason,'low')
 for r in edges.values():r['relations'].sort(key=lambda x:(x['type'],x['reason']))
 # Exact stable duplicate dedup.
 hierarchy={json.dumps(x,ensure_ascii=False,sort_keys=True):x for x in hier}
 return {'room_ids':sorted(idx),'rooms':{i:idx[i] | {'department_literal':fl[i]['dep'],'department_alternatives':fl[i]['ambiguous']} for i in sorted(idx)},'room_edges':[edges[k] for k in sorted(edges)],'virtual_nodes':[virt[k] for k in sorted(virt)],'hierarchy_edges':[hierarchy[k] for k in sorted(hierarchy)],'unknown_department':sorted(unknown,key=lambda r:r['id']),'legacy_edge_count':len(old),'legacy_truncated_edge_candidates':trunc}
def check_invariance(nodes,support):
 a=make_graph(nodes,support)
 # node order and forbidden field perturbations, plus ID renaming equivalence after inverse remap.
 alt=[r|{'polygon_px':[[999,888]],'reviewed_access':True,'observed_region_ids':['FAKE'],'candidate_group_id':'LEAK'} for r in reversed(nodes)]
 b=make_graph(alt,support);assert a==b
 nmap={r['space_id']:f'new_{j:05}' for j,r in enumerate(reversed(nodes))};inv={v:k for k,v in nmap.items()}
 c=make_graph([r|{'space_id':nmap[r['space_id']]} for r in nodes],support)
 def er(x,back):return {tp(back.get(d['source'],d['source']),back.get(d['target'],d['target'])):d['relations'] for d in x['room_edges']}
 assert er(a,{})==er(c,inv)
 # Verify exact invariance of membership intents under arbitrary ID renaming.
 def he(x,back):return {(back.get(d['source'],d['source']),back.get(d['target'],d['target']),d['type'],d['reason'],d['confidence']) for d in x['hierarchy_edges']}
 assert he(a,{})==he(c,inv)
 return a
def stats(ids,edges,positive,negative):
 n=len(ids);adj={i:set() for i in ids};over=Counter()
 for a,b in edges:
  adj[a].add(b);adj[b].add(a);over['positive' if tp(a,b) in positive else 'negative' if tp(a,b) in negative else 'unknown']+=1
 unseen=set(ids);components=[]
 while unseen:
  q=[unseen.pop()];count=0
  while q:
   a=q.pop();count+=1
   for b in adj[a]&unseen:unseen.remove(b);q.append(b)
  components.append(count)
 return {'nodes':n,'edges':len(edges),'active':sum(bool(v) for v in adj.values()),'isolated':sum(not v for v in adj.values()),'density':len(edges)/max(1,n*(n-1)/2),'max_degree':max(map(len,adj.values()),default=0),'components':len(components),'largest_component':max(components,default=0),'overlap':dict(over)}
def history_by_source(ids,rooms,ds):
 groups=defaultdict(set)
 for sid in ids:
  path=HIER/'observed'/f'{sid}.json';o=read_json(path);typ={r['space_id']:r['type'] for r in rooms[sid]}
  for region in o['regions']:
   tt=sorted({typ[i] for i in region['member_space_ids'] if i in typ})
   groups[ds.source_group(sid)].update(tp(a,b) for a,b in combinations(tt,2))
 return groups
def count_support(groups,exclude=None):
 c=Counter()
 for g,ps in groups.items():
  if g!=exclude:c.update(ps)
 return c
def main():
 out=HERE/'output-v1-final';assert not out.exists();out.mkdir()
 ds=ResearchDataset();allplans=sum((list(ds.plans(s)) for s in ('train','val','test')),[])
 rooms={};truth={};hashes={};classes={};sids=[]
 for p in allplans:
  sid=p.sample_id;pr=HIER/'design_proxy'/f'{sid}.json';cl=CLEAN/sid/'display_geometry.json';dd=read_json(cl);eligible={r['id'] for r in dd['rooms']}
  proxy=read_json(pr);ns=[r for r in proxy['nodes'] if r['space_id'] in eligible]
  assert len(ns)==len(eligible) and set(eligible)<=set(p.space_ids)
  pos={tp(p.space_ids[i],p.space_ids[j]) for i,j in p.positive_pairs if p.space_ids[i] in eligible and p.space_ids[j] in eligible}
  neg={tp(p.space_ids[i],p.space_ids[j]) for i,j in p.negative_pairs if p.space_ids[i] in eligible and p.space_ids[j] in eligible}
  assert pos=={tp(*e) for e in dd['display_reviewed_access_edges']}
  rooms[sid]=ns;truth[sid]=(pos,neg);hashes[sid]={'proxy':sha(pr),'clean':sha(cl)};classes[sid]=p.sample_class;sids.append(sid)
 assert sum(map(len,rooms.values()))==10374 and sum(len(t[0]) for t in truth.values())==10474 and sum(len(t[1]) for t in truth.values())==10843
 fs=read_json(FOLD)['outer_folds'];allstats={};typestats=defaultdict(Counter);oldsum=Counter();newsum=Counter();fam=Counter();virtual_fam=Counter();uns=Counter();history_hashes={}
 all_history=history_by_source(sids,rooms,ds);history_hashes={i:sha(HIER/'observed'/f'{i}.json') for i in sids}
 for sid in sorted(sids):
  n=rooms[sid];g=check_invariance(n,count_support(all_history))
  g['sample_id']=sid;g['sample_class']=classes[sid];g['mode']='display_all_sources_not_evaluation';write(out/'display'/f'{sid}.json',g)
  p,q=truth[sid];old,_=legacy(n);oe={tp(a,b) for a,b,_ in old};ne={tp(e['source'],e['target']) for e in g['room_edges']}
  so=stats(g['room_ids'],oe,p,q);sn=stats(g['room_ids'],ne,p,q)
  virtualroom={e['source'] for e in g['hierarchy_edges'] if e['source'] in g['rooms']}
  named=sum(r['department_literal'] is not None for r in g['rooms'].values())
  entry={'class':classes[sid],'old':so,'new':sn,'virtual_room_covered':len(virtualroom),'named_department_rooms':named,'ambiguous_named':sum(bool(x['alternatives']) for x in g['unknown_department']),'virtual_nodes':len(g['virtual_nodes']),'hierarchy_edges':len(g['hierarchy_edges']),'old_truncated':g['legacy_truncated_edge_candidates']}
  allstats[sid]=entry
  oldsum.update({k:so[k] for k in ('nodes','edges','active','isolated','components')});newsum.update({k:sn[k] for k in ('nodes','edges','active','isolated','components')})
  active_o=set(x for e in oe for x in e);active_n=set(x for e in ne for x in e)
  for id,r in g['rooms'].items():
   ty=typestats[r['type']];ty['nodes']+=1;ty['old_active']+=id in active_o;ty['new_active']+=id in active_n;ty['virtual_active']+=id in virtualroom
   uns['unknown_zone']+=r['functional_zone']=='unknown';uns['unknown_scope']+=r['scope']=='unknown'
  for e in g['hierarchy_edges']:virtual_fam[e['type']]+=1
  for e in g['room_edges']:
   for rel in e['relations']:fam[rel['type']]+=1
 print('DISPLAY COMPLETE',dict(oldsum),dict(newsum),flush=True)
 fold_summary={}
 for k in range(5):
  val=(k+1)%5;sets={'test':fs[k],'val':fs[val],'train':sorted(sum([fs[i] for i in range(5) if i not in(k,val)],[]))}
  gs={s:{ds.source_group(i) for i in ids} for s,ids in sets.items()};assert not any(gs[a]&gs[b] for a,b in [('test','train'),('val','train'),('test','val')])
  hist=history_by_source(sets['train'],rooms,ds);assert set(hist)<=gs['train'];counts=count_support(hist)
  rows={}
  for split,ids in sets.items():
   for sid in ids:
    excluded=ds.source_group(sid) if split=='train' else None
    c=count_support(hist,excluded) if excluded else counts
    graph=make_graph(rooms[sid],c);graph.update(sample_id=sid,sample_class=classes[sid],mode='fold_train_only_history',fold=k,split=split,excluded_training_source=excluded,history_source_groups=sorted(g for g in hist if g!=excluded))
    # Held-out observations never read by this fold construction, history changes confidence evidence only.
    assert set(graph['history_source_groups'])<=gs['train']
    if split!='train':assert ds.source_group(sid) not in graph['history_source_groups']
    write(out/f'fold{k}'/split/f'{sid}.json',graph)
   rows[split]={'sample_ids':ids,'source_groups':sorted(gs[split])}
  fold_summary[str(k)]=rows;print('FOLD COMPLETE',k,flush=True)
 summary={'old':dict(oldsum),'new':dict(newsum),'old_empty_graphs':sum(v['old']['edges']==0 for v in allstats.values()),'new_empty_graphs':sum(v['new']['edges']==0 for v in allstats.values()),'virtual_room_covered':sum(v['virtual_room_covered'] for v in allstats.values()),'named_department_rooms':sum(v['named_department_rooms'] for v in allstats.values()),'ambiguous_named':sum(v['ambiguous_named'] for v in allstats.values()),'relation_counts':dict(fam),'hierarchy_relation_counts':dict(virtual_fam),'feature_unknown':dict(uns),'type_coverage':{k:dict(v) for k,v in typestats.items()},'source_preserved':{'nodes':10374,'positive':10474,'negative':10843},'all_plans':allstats,'folds':fold_summary,'hashes':hashes,'historical_observed_hashes':history_hashes,'code_sha':sha(Path(__file__)),'protocol_sha':sha(HERE/'PROTOCOL.md'),'qa':'110 cases order/ID renaming and forbidden node-field perturbation invariance, frozen labels and fold source isolation passed'}
 write(out/'summary.json',summary)
 print('ALL COMPLETE',summary['old_empty_graphs'],summary['new_empty_graphs'],flush=True)
if __name__=='__main__':main()


