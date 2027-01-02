import re, json, pathlib, hashlib, math, heapq, collections, itertools, sys, time
import numpy as np
from shapely.geometry import Polygon
from shapely.strtree import STRtree
from shapely.ops import unary_union
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as Patch
from PIL import Image
ROOT=pathlib.Path(r'D:\AA2024胡时利\thesis-writing')
P=ROOT/'p-平面标注与数据处理'
OUT=P/'organization-history-v1-20261225'
C=P/'geometry-clean-v2-20261225/full-final'
I=P/'annotation-qa-v1-20261225/integrated'
H=P/'hierarchy-v1-20261225/full/observed'
def load(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pair(a,b):return tuple(sorted((a,b)))
# Keyword dictionary is anchor terminology, not an additional taxonomy; names remain observed or candidate.
KEYS=[
('儿科','儿科|小児|儿童|兒科|小儿'),('口腔科','口腔|牙科|牙周|歯科|歯|齿科'),('妇产科','妇产|妇科|产科|婦人科|産科|围产|孕产|孕妇'),('眼科','眼科|視力|视力|验光'),('耳鼻喉科','耳鼻|五官'),('皮肤科','皮肤|皮膚'),('骨科','骨科|整形外科'),('内科','内科|內科|心内|消化内|呼吸内|神经内'),('外科','外科|外傷'),('中医科','中医门诊|中醫|针灸|鍼灸|推拿'),('康复科','康复|リハビリ|物理治疗'),('发热/感染','发热|感染|肠道门诊|传染|发熱門診'),('急诊','急诊|救急|急診|抢救|急救|留观'),('体检/保健','体检|健康体檢|健診|健康管理|预防保健'),('影像科','影像|放射|CT|ＭＲＩ|MRI|核磁|DR|X光|X线|Ｘ線|レントゲン|攝影|摄影|超声|超音波|B超|造影'),('检验科','检验|化验|临检|採血|采血|标本|生化|血液检查'),('药事','药房|藥房|調剤|调剂|药库|藥庫|取药|候药|配药'),('输液/治疗','输液|輸液|注射|肌注|治疗中心'),('中心供应','消毒供应|中心供应|滅菌|无菌供应'),('行政教学','行政|教学|教室|培训|示教'),('住院','住院|病房|入院|病棟'),('手术介入','手术|手術|介入'),('后勤','垃圾|污物|洗衣|物流|餐饮|厨房'),('设备','机房|機械室|设备间|設備|配电|强电|弱电|管井'),('公共服务','门诊大厅|門診大廳|导医|挂号收费|挂号大厅|受付|登记大厅|接待大厅')]
def terms(n):
 return [a for a,b in KEYS if re.search(b,n or '',re.I)]
def namekey(n,z):
 t=terms(n)
 return t[0] if len(t)==1 else None
CLIN={'consultation','examination','imaging','laboratory','treatment','observation','resuscitation','pharmacy','pharmacy_counter','procedure','operating_room'}
TRANS={'corridor','hall','vertical_core','entrance','vestibule','waiting'}
def org(d,h,c,mask=None):
 sid=d['sample_id']; ids={a['id'] for a in c['rooms']}; rooms={r['space_id']:r for r in d['rooms'] if r['space_id'] in ids}
 ids=sorted(ids); zone={k:rooms[k]['suggested']['zone'] for k in ids}
 confirmed={k:rooms[k]['baseline_semantics']['functional_zone'] for k in ids}
 typ={k:rooms[k]['baseline_semantics']['type'] for k in ids}
 nm={k:rooms[k]['geometry']['name'] or rooms[k]['suggested']['name'] for k in ids}
 tag={k:namekey(nm[k],zone[k]) for k in ids}
 polys={k:Polygon(rooms[k]['geometry']['polygon_px']).buffer(0) for k in ids}
 bounds=d['floor']['observed_coverage_bounds_px']; W=max(bounds[2]-bounds[0],1)
 centers={k:np.array(rooms[k]['geometry']['centroid_px']) for k in ids}
 access={pair(*e) for e in c['display_reviewed_access_edges']}; adj={k:{} for k in ids}; edge_type=collections.defaultdict(set)
 def link(a,b,cost,ev):
  if a not in adj or b not in adj or a==b:return
  edge_type[pair(a,b)].add(ev);adj[a][b]=min(adj[a].get(b,99),cost);adj[b][a]=min(adj[b].get(a,99),cost)
 for a,b in access:link(a,b,.85,'reviewed_access')
 for r in d['relations']['raw_typed']:
  a,b=r.get('source'),r.get('target'); t=r['type']
  if a in ids and b in ids and t in ('shared_wall','service'):link(a,b,1.25 if t=='service' else 1.7,'raw_'+t)
 tree=STRtree([polys[k] for k in ids]); eps=.012*W
 for i,a in enumerate(ids):
  candidates=[]
  for j in tree.query(polys[a].buffer(eps)):
   j=int(j)
   if j==i:continue
   b=ids[j];gap=polys[a].distance(polys[b])
   if gap>eps:continue
   near=polys[a].boundary.intersection(polys[b].buffer(eps)).length
   if near < .002*W:continue
   candidates.append((gap,-near,b))
  for gap,_,b in sorted(candidates)[:6]:link(a,b,2.4+2*gap/eps,'geometry_neighbour_not_access')
 shared={}
 for k in ids:
  z=zone[k];n=nm[k];t=typ[k]
  cross={zone[b] for b in adj[k] if pair(k,b) in access}
  if z=='Z14' and (t in TRANS or len(cross)>=2):shared[k]='circulation'
  elif z=='Z01' and t in {'hall','registration','service','waiting','retail_service'}:shared[k]='public_service'
  elif t in {'vertical_core','entrance'} and (len(cross)>=2 or z=='Z14'):shared[k]='circulation'
  elif z in ('Z03','Z05') and len(cross-{z,'Z14'})>=2:shared[k]='shared_medical_service'
  elif z in ('Z12','Z13') and len(cross-{z,'Z14'})>=2:shared[k]='logistics_support'
 observed=[]; membership=collections.defaultdict(list)
 for reg in d['observed_regions']:
  mem=sorted(set(reg['member_space_ids'])&set(ids));full=mem[:]
  if mask is not None:mem=[k for k in mem if k not in mask]
  if not mem:continue
  rid=reg['region_id'];lab=reg['label'];rz=(reg.get('region_review') or {}).get('functional_zone')
  observed.append({'id':rid,'name':lab,'members':mem,'full_members':full,'zone':rz,'source':'original_svg_observed_region_not_verified_department','tag':namekey(lab,rz)})
  for k in mem:membership[k].append(rid)
 seeds=[]
 for r in observed:
  seeds.append({'id':r['id'],'name':r['name'],'members':r['members'],'tag':r['tag'],'zone':r['zone'],'basis':'observed_region','kind':'observed_region'})
 if mask is None:
  # Two particularly small clinics verified against the original published plan and labelled access graph.
  manual={'85':('妇科诊疗单元',['S005','S012','S013','S014'],'S002'),
          '86':('心理咨询与治疗单元',['S007','S009','S011','S012'],'S004')}
  if sid in manual:
   label,mem,accesshub=manual[sid]
   assert set(mem)<=set(ids)
   seeds.append({'id':f'candidate:{sid}:source_reviewed_clinical_unit','name':label,'members':mem,'tag':None,'zone':'Z02','basis':'source_plan_label_and_project_name_visual_review_shared_waiting_anchor','kind':'inferred_named','shared_access_anchor_id':accesshub})
  # Named departmental anchors grouped only if directly locally related or close, never by name across whole floor.
  anchor=set(k for k in ids if k not in set(itertools.chain.from_iterable(s['members'] for s in seeds)) and k not in membership and k not in shared and tag[k] and (typ[k] in CLIN|TRANS or re.search('门诊|科室|中心|诊区|病房|科|廊|診療',nm[k])))
  un=set(anchor)
  while un:
   k=min(un);un.remove(k);mem=[k];q=[k]
   while q:
    a=q.pop()
    for b in list(adj[a]):
     if b in un and tag[b]==tag[k] and zone[b]==zone[k]:un.remove(b);mem.append(b);q.append(b)
   seeds.append({'id':f'candidate:{sid}:named:{len(seeds)+1:03d}','name':tag[k],'members':sorted(mem),'tag':tag[k],'zone':zone[k],'basis':'explicit_room_or_local_circulation_name_and_local_evidence','kind':'inferred_named'})
  # Local corridors and waiting spaces give meaningful unique organization even with generic names.
  anchored=set(itertools.chain.from_iterable(s['members'] for s in seeds))
  for k in ids:
   if k in anchored or k in membership or k in shared or typ[k] not in {'corridor','waiting','hall'}:continue
   if zone[k]=='Z14':continue
   local=[b for b in adj[k] if b not in shared and pair(k,b) in access and (zone[b]==zone[k] or confirmed[b]=='unknown')]
   if sum(typ[b] in CLIN for b in local)<2:continue
   if any(b in anchored for b in local):continue
   seeds.append({'id':f'candidate:{sid}:local:{len(seeds)+1:03d}','name':nm[k]+'服务单元','members':[k],'tag':tag[k],'zone':zone[k],'basis':'local_corridor_waiting_serves_multiple_clinical_rooms','kind':'inferred_local'})
  # A shared corridor can serve a set of nearby same-function rooms without becoming part of a department.
  # The branch has no presumed specialty. Require actual access to the same anchor and local spatial adjacency.
  anchored=set(itertools.chain.from_iterable(s['members'] for s in seeds))
  for k in sorted(shared):
   if typ[k] not in {'corridor','waiting','hall'}:continue
   pool={b for b in adj[k] if b not in shared and b not in anchored and pair(k,b) in access and zone[b] not in ('Z01','Z14')}
   while pool:
    a=min(pool);pool.remove(a); mem=[a];q=[a]
    while q:
     b=q.pop()
     for x in adj[b]:
      if x in pool and zone[x]==zone[b] and (not tag[b] or not tag[x] or tag[b]==tag[x]):
       pool.remove(x);mem.append(x);q.append(x)
    if len(mem)>=2 and any(typ[b] in CLIN for b in mem):
     j=len(seeds);seeds.append({'id':f'candidate:{sid}:sharedbranch:{j+1:03d}','name':nm[k]+'旁 '+d['functional_zones'][zone[a]]['label']+'局部分支','members':sorted(mem),'tag':None,'zone':zone[a],'basis':'same_shared_access_anchor_local_adjacent_rooms','kind':'inferred_shared_branch','shared_access_anchor_id':k})
     anchored.update(mem)
  # Shared nodes are separate anchors, not artificial departmental instances.
 for k in ids:
  if k in shared and k not in membership:
   seeds.append({'id':f'anchor:{sid}:{k}','name':nm[k],'members':[k],'tag':tag[k],'zone':zone[k],'basis':shared[k],'kind':'shared_anchor'})
 fixed=collections.defaultdict(list)
 for j,s in enumerate(seeds):
  for k in s['members']:fixed[k].append(j)
 # Multi source shortest path per anchor, no transit through shared hubs or different observed regions.
 costs=collections.defaultdict(list)
 for j,s in enumerate(seeds):
  dist={k:0 for k in s['members']}; prev={k:None for k in dist};heap=[(0,k) for k in dist];heapq.heapify(heap)
  while heap:
   ct,k=heapq.heappop(heap)
   if ct!=dist[k] or ct>7:continue
   route=[k]; r=k
   while prev.get(r) is not None:r=prev[r];route.append(r)
   route=route[::-1]
   costs[k].append((ct,j,route))
   if k in shared and s['kind']!='shared_anchor' and k not in s['members']:continue
   for b,base in adj[k].items():
    if b in fixed and j not in fixed[b]:continue
    if s['kind']!='shared_anchor' and b in shared:continue
    if s['kind']=='shared_anchor' and (typ[b] in CLIN or tag[b] and tag[b]!=s['tag']):continue
    if tag[b] and s['tag'] and tag[b]!=s['tag'] and typ[b] in CLIN|TRANS:continue
    zn=s['zone']; zpen=0 if not zn or zone[b]==zn else (.5 if confirmed[b]=='unknown' else 1.9)
    nc=ct+base+zpen
    if nc<dist.get(b,99) and nc<=7:dist[b]=nc;prev[b]=k;heapq.heappush(heap,(nc,b))
 assignments={}; chosen=collections.defaultdict(list)
 for k in ids:
  poss=sorted(costs[k]);m=membership[k]
  if len(m)==1: j=next(j for j,s in enumerate(seeds) if s['id']==m[0]); conf='observed_region_membership'; why='original_svg'; margin=None
  elif len(m)>1: j=None;conf='conflicting_observed_membership';why='multiple_original_regions';margin=None
  elif not poss: j=None;conf='unassigned';why='no_supported_anchor_path';margin=None
  else:
   best,j,route=poss[0];margin=poss[1][0]-best if len(poss)>1 else None
   conf='candidate_medium' if best<=3.5 and (margin is None or margin>=1.0) and seeds[j]['kind']!='shared_anchor' else 'candidate_low'
   why='weighted_local_paths'
   if best==0:why=seeds[j]['basis'];conf='candidate_medium' if seeds[j]['kind'] in ('inferred_named','inferred_local') else ('candidate_low' if seeds[j]['kind']=='inferred_shared_branch' else 'shared_role')
  aid=seeds[j]['id'] if j is not None else None
  assignments[k]={'space_id':k,'name':nm[k],'source_type':typ[k],'source_zone':confirmed[k],'suggested_zone':zone[k],'board':rooms[k]['suggested']['board'],'observed_region_ids':m,'candidate_organization_id':aid,'status':conf,'evidence':why,'retrospective_only':True,'alternative_anchors':[{'id':seeds[t]['id'],'cost':round(v,2)} for v,t,_ in poss[:3]],'score_margin':margin,'selected_evidence_path':next(({'node_ids':r,'step_evidence':[sorted(edge_type[pair(a,b)]) for a,b in zip(r,r[1:])]} for v,t,r in poss if t==j),None)}
  if j is not None:chosen[j].append(k)
 # Unassigned residual candidate group only connected local components with meaningful >=2 spaces, separated by zone.
 if mask is None:
  un={k for k,v in assignments.items() if v['status']=='unassigned'}
  while un:
   k=min(un);un.remove(k);mem=[k];q=[k]
   while q:
    a=q.pop()
    for b in adj[a]:
     if b in un and zone[a]==zone[b] and (pair(a,b) in access or ('raw_shared_wall' in edge_type[pair(a,b)] or 'raw_service' in edge_type[pair(a,b)])) and (not tag[a] or not tag[b] or tag[a]==tag[b]):un.remove(b);mem.append(b);q.append(b)
   if len(mem)<2:
    # An isolated but explicitly named support or equipment room is a typed functional anchor, not a department.
    if tag[k] and (zone[k] in ('Z12','Z13') or typ[k] in ('building_services','building_control')):
     j=len(seeds);seeds.append({'id':f'anchor:{sid}:support:{k}','name':nm[k],'members':[k],'tag':tag[k],'zone':zone[k],'basis':'explicit_support_name_isolated_not_department','kind':'shared_anchor'});chosen[j]=[k]
     assignments[k].update(candidate_organization_id=seeds[j]['id'],status='shared_role',evidence='explicit_support_name_isolated_not_department')
    continue
   j=len(seeds);s={'id':f'candidate:{sid}:residual:{j+1:03d}','name':d['functional_zones'][zone[k]]['label']+'局部候选单元','members':[],'tag':None,'zone':zone[k],'basis':'reviewed_access_component_same_zone_no_department_name','kind':'unlabelled_local_candidate'};seeds.append(s);chosen[j]=mem
   for a in mem:assignments[a].update(candidate_organization_id=s['id'],status='candidate_low',evidence=s['basis'])
 result=[]
 for j,s in enumerate(seeds):
  mem=sorted(chosen[j]);kind=s['kind']
  if not mem:continue
  if len(mem)==1 and kind not in ('shared_anchor','observed_region'):
   # Retain named room as anchor, do not count as department/group.
   kind='single_named_anchor_not_group'
  u=unary_union([polys[k] for k in mem]);result.append({**s,'kind':kind,'members':mem,'original_anchor_member_ids':s['members'],'member_zone_distribution':dict(collections.Counter(zone[k] for k in mem)),'board_distribution':dict(collections.Counter(assignments[k]['board'] for k in mem)),'geometry':{'bbox_px':list(u.bounds),'annotated_union_area_px2':u.area,'centroid_px':[u.centroid.x,u.centroid.y],'not_building_or_department_boundary':True,'metric_area_m2':None}})
 links=collections.defaultdict(list)
 for a,b in access:
  ga,gb=assignments[a]['candidate_organization_id'],assignments[b]['candidate_organization_id']
  if ga and gb and ga!=gb:links[(*pair(ga,gb),'reviewed_access_interface')].append([a,b])
 for r in d['relations']['raw_typed']:
  a,b=r.get('source'),r.get('target')
  if a not in ids or b not in ids or r['type'] not in ('service','shared_wall'):continue
  ga,gb=assignments[a]['candidate_organization_id'],assignments[b]['candidate_organization_id']
  if ga and gb and ga!=gb:links[(*pair(ga,gb),'raw_'+r['type']+'_interface')].append([a,b,r['id']])
 return {'sample_id':sid,'schema':'historical_organization_review.v1','status':'retrospective_inference_not_design_time_inputs','source_group':h['source_group'],'project':d['project'],'sample_class':c['sample_class'],'taxonomy_version':d['taxonomy_version'],'observed_regions':d['observed_regions'],'organizations':result,'room_assignments':list(assignments.values()),'interfaces':[{'source':a,'target':b,'type':t,'evidence_room_pairs':vv} for (a,b,t),vv in sorted(links.items())],'original_reviewed_access_edges':c['display_reviewed_access_edges'],'raw_typed_relations':d['relations']['raw_typed'],'shared_anchors':shared,'excluded_background_rooms':sorted(set(r['space_id'] for r in d['rooms'])-set(ids)),'source':c['source'],'geometry_source':'geometry-clean-v2 original polygons; unchanged','warning':'observed SVG region is not an independently verified department. Candidate assignments are retrospective; no direct-access edges inferred. Not permissible as target design-time model features.'}
def render(o,d,c,path):
 ids={r['id']:r for r in c['rooms']}; orgs={r['id']:r for r in o['organizations']}; assign={r['space_id']:r for r in o['room_assignments']}; groups=[r for r in o['organizations'] if r['kind'] not in ('shared_anchor','single_named_anchor_not_group')]
 colors=['#e7bdc0','#bed7d2','#ddd1af','#c8c9de','#d6b6a5','#a3c1d4','#b8d1b0','#e3cfdb','#c8d8bc','#c6b2b5','#cfcae1','#b4c9d4']
 palette={r['id']:colors[i%len(colors)] for i,r in enumerate(groups)}
 fig,ax=plt.subplots(figsize=(12,7));plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei'];plt.rcParams['axes.unicode_minus']=False
 for k,r in ids.items():
  a=assign[k]; fill=palette.get(a['candidate_organization_id'],'#eeeeee'); edge='#45535a' if a['status']=='observed_region_membership' else '#a4a7aa'
  ax.add_patch(Patch(r['polygon_px'],closed=True,facecolor=fill,edgecolor=edge,linewidth=.6 if a['status']=='observed_region_membership' else .35,hatch='//' if a['status']=='unassigned' else None))
  if len(ids)<=80: ax.text(*r['interior_point_px'],k[1:],fontsize=5.0,ha='center',va='center',color='#303638')
 for i,r in enumerate(groups):
  if len(r['members'])<2:continue
  x,y=r['geometry']['centroid_px'];ax.text(x,y,str(i+1),ha='center',va='center',fontsize=8,weight='bold',bbox=dict(boxstyle='circle,pad=.22',fc='white',ec='#525b61',lw=.5))
 ax.autoscale();ax.set_aspect('equal');ax.invert_yaxis();ax.axis('off')
 fig.text(.04,.94,f"{o['sample_id']}  {o['project']}  / 历史组织候选图",fontsize=15,color='#283b45',weight='bold')
 fig.text(.04,.90,f"室内 {len(ids)} 个空间 · 原SVG区域 {len(o['observed_regions'])} · 有成员的区域/候选单元 {len(groups)} · 灰色为共享锚或未明确；斜线=无可靠归属",fontsize=9,color='#454545')
 # Accompanying table separate for all labels. For readability display first 16 group labels.
 txt='\n'.join(f'{i+1:02d}  {r["name"][:21]}  ({len(r["members"])})' for i,r in enumerate(groups[:16]))
 fig.text(.77,.84,txt or '无多房间候选单元',fontsize=8,va='top',color='#333333')
 if len(groups)>16:fig.text(.77,.10,f'其余 {len(groups)-16} 个见成员清单',fontsize=8)
 fig.text(.04,.035,'原图、房间多边形和审定通行关系未修改。颜色表示历史观察/推断分组，不能作为设计前已知组团。',fontsize=8,color='#555555')
 fig.subplots_adjust(left=.04,right=.75,top=.87,bottom=.07)
 fig.savefig(path/'organization.svg',bbox_inches='tight');fig.savefig(path/'organization.png',dpi=140,bbox_inches='tight');plt.close(fig)
def run():
 OUT.mkdir(exist_ok=True); manifests=[]; allstats=collections.Counter(); valstats=collections.Counter(); freeze={}
 for f in sorted(I.glob('*/integrated.json'),key=lambda f:int(f.parent.name)):
  sid=f.parent.name;d=load(f);h=load(H/(sid+'.json'));c=load(C/sid/'display_geometry.json')
  for src in (f,H/(sid+'.json'),C/sid/'display_geometry.json'):
   freeze[str(src.relative_to(ROOT))]=sha(src)
  for src in c['source'].values():
   if isinstance(src,dict) and src.get('path'):freeze[src['path']]=src['sha256'];assert sha(ROOT/src['path'])==src['sha256']
  o=org(d,h,c); path=OUT/'full'/sid;path.mkdir(parents=True,exist_ok=True)
  assert len(o['room_assignments'])==c['room_count']; assert o['original_reviewed_access_edges']==c['display_reviewed_access_edges']
  # Independent within-plan holdout with original explicit membership hidden; names are original, full graph is retrospective. 
  valid={k:r['region_id'] for r in d['observed_regions'] if len(set(r['member_space_ids'])&{x['id'] for x in c['rooms']})>=3 for k in r['member_space_ids'] if k in {x['id'] for x in c['rooms']}}
  cnt=collections.Counter(k for r in d['observed_regions'] for k in r['member_space_ids']);valid={k:v for k,v in valid.items() if cnt[k]==1}
  mask={k for k in valid if int(hashlib.sha256((sid+k).encode()).hexdigest(),16)%4==0}
  if mask:
   v=org(d,h,c,mask); vv={a['space_id']:a for a in v['room_assignments']}; rows=[]
   for k in sorted(mask):
    pred=vv[k]['candidate_organization_id']; correct=pred==valid[k]
    rows.append({'id':k,'true_observed_region':valid[k],'predicted_region_or_anchor':pred,'correct':correct});valstats['hidden']+=1;valstats['correct']+=correct;valstats['assigned_observed']+=bool(pred and pred.startswith('obs:'));valstats['samples']+=0
   valstats['samples']+=1;save(path/'masked_region_validation.json',rows)
  save(path/'organization.json',o)
  import csv
  with (path/'room-membership.tsv').open('w',encoding='utf-8-sig',newline='') as fo:
   wr=csv.writer(fo,delimiter='\t');wr.writerow(['space_id','name','source_zone','suggested_zone','board','organization_id','status','evidence','observed_region_ids'])
   for a in o['room_assignments']:wr.writerow([a['space_id'],a['name'],a['source_zone'],a['suggested_zone'],a['board'],a['candidate_organization_id'],a['status'],a['evidence'],';'.join(a['observed_region_ids'])])
  render(o,d,c,path)
  stats=collections.Counter(a['status'] for a in o['room_assignments']);stats.update({'room_count':len(o['room_assignments']),'observed_regions':len(o['observed_regions']),'reviewed_edges':len(o['original_reviewed_access_edges']),'organization_groups':sum(len(x['members'])>1 and x['kind']!='shared_anchor' for x in o['organizations']),'shared_anchors':sum(x['kind']=='shared_anchor' for x in o['organizations']),'single_named_not_groups':sum(x['kind']=='single_named_anchor_not_group' for x in o['organizations']),'interfaces':len(o['interfaces'])})
  allstats.update(stats);manifests.append({'sample_id':sid,'project':o['project'],'source_group':o['source_group'],'counts':dict(stats),'files':{x.name:sha(x) for x in path.iterdir() if x.is_file()}})
  save(OUT/'progress.json',{'completed':len(manifests),'totals':dict(allstats),'validation':dict(valstats),'samples':manifests})
  print(sid,len(manifests),dict(stats),flush=True)
 assert len(manifests)==110 and allstats['room_count']==10374 and allstats['reviewed_edges']==10474
 for f,s in freeze.items():assert sha(ROOT/f)==s,(f,'changed')
 save(OUT/'source-freeze.json',freeze);save(OUT/'manifest.json',{'status':'PASS','samples':manifests,'totals':dict(allstats),'within_plan_mask_validation':dict(valstats),'source_files_hash_verified':len(freeze),'limitations':['automated retrospective inference, not independently verified names of all departments','mask validation uses original completed geometry and reviewed access, not design-before prediction','no changes to source labels, polygons or reviewed edges']})
if __name__=='__main__':run()


