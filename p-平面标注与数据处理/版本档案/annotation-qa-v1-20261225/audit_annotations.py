import argparse,collections,hashlib,json,math,pathlib,re,sys,xml.etree.ElementTree as E
from shapely.geometry import Polygon,Point
from shapely.strtree import STRtree
from PIL import Image,ImageDraw,ImageFont
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pair(a,b):return tuple(sorted((a,b)))
# Existing 14 zones only. Name matching produces provisional review suggestions, never ground truth.
RULES=[
('Z01',r'公共卫生间|公共厕所|公共候诊|门诊大厅|导医台|导诊台|自助服务|便民服务',{'toilet','hall','service','registration','triage','vestibule'}),
('Z02',r'(内科|外科|儿科|妇科|口腔科|眼科|耳鼻喉|皮肤科|专科).*(候诊|护士站|诊廊|治疗|医办)',{'hall','nurse_station','corridor','staff_support','office','treatment'}),
('Z03',r'(影像|放射|磁共振|CT|MRI|X光|检验|采血|超声|心电|内镜).*(控制|准备|设备|库房|候诊|工作|室)',{'service_work_area','patient_preparation','equipment_room','storage','hall','office','examination','auxiliary_room'}),
('Z04',r'输液|注射|换药|清创|雾化|康复|透析|治疗候诊',{'hall','nurse_station','patient_preparation','observation','staff_support','examination','auxiliary_room'}),
('Z05',r'药库|配药|调剂|药品库|药房|候药|取药|发药',{'storage','medication_preparation','service_work_area','hall','service','auxiliary_room','office'}),
('Z06',r'急诊|急救|抢救',{'triage','observation','office','toilet','hall','nurse_station','corridor','patient_preparation','staff_support'}),
('Z07',r'发热|感染门诊|肠道门诊|隔离诊疗',{'isolation','hall','nurse_station','corridor','vestibule','toilet','staff_support'}),
('Z08',r'体检|健康管理|健康咨询|预防接种|健康评估|保健门诊',{'examination','hall','staff_support','office','service','corridor'}),
('Z09',r'住院|病区|入院|出院',{'hall','office','service','registration','nurse_station','staff_support','corridor','toilet'}),
('Z10',r'手术|介入|术前|术后复苏',{'patient_preparation','observation','staff_support','equipment_room','service_work_area','corridor','hall','storage'}),
('Z11',r'行政办公|行政办公室|会议室|示教室|教学培训|财务室',{'office','conference','education','staff_support'}),
('Z12',r'污物|污洗|清洁间|消毒供应|物资供应|物流',{'storage','auxiliary_room','service_work_area','staff_support','equipment_room','service'}),
('Z13',r'配电间|空调机房|消防控制|管井|弱电机房',{'equipment_room','auxiliary_room','service_work_area'}),
('Z14',r'医疗街|医院街|公共走廊|公共通道|公共楼梯|公共交通核|公共电梯|主入口门斗',{'hall','corridor','entrance','vestibule','vertical_core'})]
def svg_names(path):
 result={}
 for _,e in E.iterparse(path,('end',)):
  if 'data-space-name' in e.attrib and 'id' in e.attrib:
   sid=e.attrib['id'];assert sid not in result
   result[sid]={'name':e.attrib['data-space-name'],'type':e.attrib.get('data-space-type')}
  e.clear()
 return result
def component(nodes,edges):
 adj={n:set() for n in nodes}
 for a,b in edges:adj[a].add(b);adj[b].add(a)
 comps=[];seen=set()
 for n in sorted(nodes):
  if n in seen:continue
  stack=[n];seen.add(n);curr=[]
  while stack:
   k=stack.pop();curr.append(k)
   for z in adj[k]-seen:seen.add(z);stack.append(z)
  comps.append(sorted(curr))
 return adj,sorted(comps,key=lambda x:(-len(x),x))
def font(size):
 return ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',size)
def crop_sheet(root,out,sid,obs,qa,priority,max_items=20):
 source=obs['source']['svg']['path']; imgpath=root/obs['nodes'][0]['geometry'].get('source_image','') if False else None
 geometry=read(root/obs['source']['geometry']);img=Image.open(root/geometry['source']['image']['path']).convert('RGB')
 nodes={n['space_id']:n for n in obs['nodes']}
 page=Image.new('RGB',(1600,200+math.ceil(len(priority)/4)*315),'white');dr=ImageDraw.Draw(page)
 dr.text((50,30),f'{sid}  房间名称与分区人工复核 | 原图局部',font=font(36),fill='#26363d')
 dr.text((50,88),'胭脂红线 = 原标注轮廓；读不清时不推断用途。原图像素裁切，未重绘。',font=font(22),fill='#555b60')
 for i,item in enumerate(priority):
  n=nodes[item['space_id']]; p=n['geometry']['polygon_px']; a,b,A,B=n['geometry']['bbox_px']; margin=max(16,0.10*max(A-a,B-b));box=(max(0,math.floor(a-margin)),max(0,math.floor(b-margin)),min(img.width,math.ceil(A+margin)),min(img.height,math.ceil(B+margin)))
  cp=img.crop(box);d=ImageDraw.Draw(cp);d.line([(x-box[0],y-box[1]) for x,y in p]+[(p[0][0]-box[0],p[0][1]-box[1])],fill='#a35959',width=max(2,int(max(cp.size)/190)))
  cp.thumbnail((365,232));xx=35+(i%4)*390;yy=157+(i//4)*315;page.paste(cp,(xx+(365-cp.width)//2,yy))
  dr.text((xx,yy+238),item['space_id']+' '+item['display_name'][:18],font=font(18),fill='#26363d')
  t=' / '.join(item['candidate_zones']) if item['candidate_zones'] else '需判读'
  dr.text((xx,yy+267),'分区候选：'+t,font=font(17),fill='#a35959')
 page.save(out/f'qa-crops-{sid}.png')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',required=True,type=pathlib.Path);ap.add_argument('--output',required=True,type=pathlib.Path);ap.add_argument('--ids',nargs='*');ap.add_argument('--previews',nargs='*',default=[]);a=ap.parse_args()
 root=a.root.resolve();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False);(out/'samples').mkdir()
 ds=root/'m-MediGraph/datasets';base=root/'p-平面标注与数据处理/hierarchy-v1-20261225/full';m=read(ds/'manifest.json');tax=read(ds/'taxonomy.json');hm=read(base/'manifest.json');hi={s['sample_id']:s for s in hm['samples']};freeze={}
 for s in m['samples']:
  for v in s['files'].values():assert sha(root/v['path'])==v['sha256'];freeze[v['path']]=v['sha256']
 for f in [ds/'taxonomy.json',ds/'space_semantics.jsonl',ds/'splits.json',ds/'manifest.json',ds/'access_review/direct_access.jsonl',ds/'access_review/supervision_scope.jsonl',base/'manifest.json']:freeze[str(f.relative_to(root))]=sha(f)
 zones=tax['functional_zones'];types=tax['space_types'];stats=[];queue=[];relqueue=[];all_candidates=collections.Counter()
 for s in m['samples']:
  sid=s['sample_id']
  if a.ids and sid not in a.ids:continue
  of=base/'observed'/f'{sid}.json';assert sha(of)==hi[sid]['files']['observed'];freeze[str(of.relative_to(root))]=sha(of)
  obs=read(of);nodes={n['space_id']:n for n in obs['nodes']};index=set(nodes);svg=svg_names(root/s['files']['svg']['path'])
  raw=obs['raw_typed_relations'];review={pair(*r) for r in obs['frozen_reviewed_direct_access']['access']};raw_access={pair(q['source'],q['target']) for q in raw if q['type']=='access'};assert all(x in index and y in index for x,y in review)
  adj,comps=component(index,review);poly={k:Polygon(n['geometry']['polygon_px']) for k,n in nodes.items()}
  reg={r['region_id']:r for r in obs['regions']};rooms=[];candidate_count=0;name_missing=0;svg_issue=0
  for k,n in nodes.items():
   sem=n['semantics'];name=sem['raw']['name'] or '';missing=sem['type']=='unknown' or not name.strip() or name=='名称未确认'
   if missing:name_missing+=1
   z=sem['functional_zone'];evidence=[];disp=name.strip() if not missing else (zones[z]['label']+' · 未识别空间 '+k if z not in {'unknown','not_applicable'} else '未识别空间 '+k)
   if z=='unknown':
    for zid,pat,tt in RULES:
     if sem['type'] in tt and re.search(pat,name,re.I):evidence.append(dict(zone=zid,basis='name_type_lexical_candidate',source_name=name,confidence='provisional',source='taxonomy_definition'))
    for rid in n['observed_region_ids']:
     r=reg[rid];rv=r.get('region_review') or {};zid=rv.get('functional_zone')
     if zid in zones and zid not in {'unknown','not_applicable'}:evidence.append(dict(zone=zid,basis='source_svg_review_region',region_id=rid,label=r['label'],confidence='historical_context_review_required'))
    # Actual reviewed edge context may prioritize human inspection, never supply test features/labels.
    neighbor=[nodes[j]['semantics']['functional_zone'] for j in adj[k] if nodes[j]['semantics']['scope']==sem['scope'] and sem['scope'] not in {'unknown','not_applicable'} and nodes[j]['semantics']['functional_zone'] not in {'unknown','not_applicable','Z14'}]
    if len(neighbor)>=2 and len(set(neighbor))==1:evidence.append(dict(zone=neighbor[0],basis='historical_reviewed_access_context',neighbor_ids=sorted(j for j in adj[k] if nodes[j]['semantics']['scope']==sem['scope'] and nodes[j]['semantics']['functional_zone']==neighbor[0]),confidence='weak_review_hint_only'))
   cz=sorted({v['zone'] for v in evidence})
   if cz:candidate_count+=1;all_candidates.update(cz)
   svg_row=svg.get(k);svg_agrees=svg_row is not None and svg_row['name']==n['geometry']['name'] and svg_row['type']==n['geometry']['type']
   if not svg_agrees:svg_issue+=1
   needs=missing or z=='unknown' or sem['known']=='unknown' or not svg_agrees or sem.get('context_conflicts')
   pr=0 if not svg_agrees else 1 if missing and z=='unknown' else 2 if missing or len(cz)>1 else 3 if z=='unknown' else 4
   rr=dict(space_id=k,display_name=disp,name_status='placeholder_not_identified' if missing else 'existing_source_name',type=sem['type'],level=sem['level'],scope=sem['scope'],functional_zone=z,known=sem['known'],semantics_evidence=sem['evidence'],raw_name=name,source_svg_label=svg_row,svg_matches_annotation=svg_agrees,observed_region_ids=n['observed_region_ids'],candidate_zones=cz,candidate_evidence=evidence,priority=pr,manual_visual_review_required=bool(needs),visual_confirmed_this_round=False,source_bbox_px=n['geometry']['bbox_px'])
   rooms.append(rr)
   if needs:queue.append(dict(sample_id=sid,**rr))
  bounds=obs['floor']['observed_coverage_bounds_px'];diag=math.hypot(bounds[2]-bounds[0],bounds[3]-bounds[1]);threshold=max(5,diag*.015)
  opening_flags=[];entrance_flags=[];no_opening=[];typed_pair_hints=[]
  for q in raw:
   t=q['type'];b=q['target'];aa=q['source']
   if t=='access':
    if not q.get('openings'):no_opening.append(dict(relation_id=q['id'],space_pair=[aa,b],note='原未定位开口，不等于错误'))
    for op in q.get('openings',[]):
     pt=Point(op['position_px']);da=poly[aa].distance(pt);db=poly[b].distance(pt)
     if max(da,db)>threshold:opening_flags.append(dict(relation_id=q['id'],opening_id=op['id'],space_pair=[aa,b],position_px=op['position_px'],distance_to_annotation_polygons_px=[da,db],triage_threshold_px=threshold,reason='opening_far_from_one_annotated_polygon_visual_review'))
   elif t=='entrance':
    pt=Point(q['position_px']);dd=poly[b].distance(pt)
    if dd>threshold:entrance_flags.append(dict(relation_id=q['id'],target=b,position_px=q['position_px'],distance_px=dd,triage_threshold_px=threshold))
   elif t in {'service','shared_wall'} and pair(aa,b) not in review:typed_pair_hints.append(dict(relation_id=q['id'],type=t,space_pair=[aa,b],status='not_direct_access_do_not_promote_without_door_evidence'))
  isolated=[k for k in sorted(index) if not adj[k] and nodes[k]['semantics']['type'] not in {'landscape','courtyard'}]
  gap_candidates=[]
  pp=[poly[k] for k in sorted(index)];kk=sorted(index);tree=STRtree(pp);gap=max(1,min(12,diag*.003))
  # Geometry-near candidates: triage only. Explicit typed pairs excluded; reviewed labels remain unaltered.
  raw_pairs={pair(q['source'],q['target']) for q in raw if q['source'] is not None}
  for i,g in enumerate(pp):
   for j in tree.query(g.buffer(gap),predicate='intersects'):
    j=int(j)
    if j<=i:continue
    pa=pair(kk[i],kk[j])
    if pa in raw_pairs or pa in review:continue
    if g.distance(pp[j])<=gap and g.intersection(pp[j]).area<1e-3:
     gap_candidates.append(dict(space_pair=list(pa),distance_px=g.distance(pp[j]),status='geometry_near_only_not_access_evidence'))
  rr=dict(sample_id=sid,partition=obs['partition'],project=s['project'],source_files=s['files'],visual_status='automatic_source_label_and_geometry_audit_only_no_full_visual_adjudication',rooms=rooms,relations=dict(raw_typed=raw,frozen_reviewed_direct_access=obs['frozen_reviewed_direct_access'],frozen_supervision_scope=obs['frozen_supervision_scope'],existing_review_added=[list(x) for x in sorted(review-raw_access)],existing_review_removed_or_withheld=[list(x) for x in sorted(raw_access-review)],opening_geometry_flags=opening_flags,entrance_geometry_flags=entrance_flags,access_without_located_opening=no_opening,shared_wall_service_not_direct_access=typed_pair_hints,geometry_near_unlabelled=gap_candidates,graph_components=comps,non_background_isolated_nodes=isolated,new_verified_relations=[],status='no_new_visual_ground_truth_added'))
  f=out/'samples'/f'{sid}.json';write(f,rr)
  stat=dict(sample_id=sid,partition=obs['partition'],nodes=len(rooms),unknown_name_type=name_missing,unknown_zone=sum(r['functional_zone']=='unknown' for r in rooms),unknown_scope=sum(r['scope']=='unknown' for r in rooms),candidate_zone_nodes=candidate_count,manual_review_nodes=sum(r['manual_visual_review_required'] for r in rooms),svg_mismatches=svg_issue,raw_relations=len(raw),reviewed_access=len(review),raw_access_without_openings=len(no_opening),opening_flags=len(opening_flags),entrance_flags=len(entrance_flags),geometry_near_unlabelled=len(gap_candidates),isolated_nonbackground=len(isolated),graph_components=len(comps),sha256=sha(f))
  stats.append(stat)
  for v in opening_flags+entrance_flags:relqueue.append(dict(sample_id=sid,priority='opening_or_entrance_geometry_review',**v))
  for k in isolated:relqueue.append(dict(sample_id=sid,priority='isolated_node_review_not_error',space_id=k))
  if sid in a.previews:
   priority=sorted([r for r in rooms if r['manual_visual_review_required']],key=lambda r:(r['priority'],r['space_id']))[:12]
   if priority:crop_sheet(root,out,sid,obs,rr,priority)
 total=collections.Counter()
 for s in stats:
  for k,v in s.items():
   if isinstance(v,int):total[k]+=v
 report=dict(schema='mediplan.annotation_qa.v1',source_samples=110,processed_samples=len(stats),taxonomy_version=tax['version'],totals=dict(total),candidate_zone_counts=dict(all_candidates),source_unchanged=all(sha(root/f)==h for f,h in freeze.items()),samples=stats,visual_adjudication='only representative image crops inspected; all 110 original images not independently manually read in full',new_verified_labels=0,new_verified_relations=0)
 write(out/'manifest.json',report);write(out/'source-freeze.json',freeze);write(out/'room_review_queue.json',sorted(queue,key=lambda r:(r['priority'],r['sample_id'],r['space_id'])));write(out/'relation_review_queue.json',relqueue)
 print(json.dumps({k:v for k,v in report.items() if k!='samples'},ensure_ascii=False))
if __name__=='__main__':main()

