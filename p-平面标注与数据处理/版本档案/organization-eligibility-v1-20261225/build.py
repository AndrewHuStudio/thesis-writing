import pathlib, json, collections, hashlib, itertools, csv
import numpy as np, networkx as nx
from PIL import Image,ImageDraw,ImageFont
ROOT=pathlib.Path(r'D:\AA2024胡时利\thesis-writing')
P=ROOT/'p-平面标注与数据处理'; OLD=P/'organization-history-v1-20261225'; QA=P/'annotation-qa-v1-20261225/integrated'; O=P/'organization-eligibility-v1-20261225'
RUN=ROOT/'m-MediGraph/experiments/clean-v2-three-models/run01'
def load(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
# All 76 previously unresolved cases visually checked on original local crops.
# Named support anchors are not claimed as multi-room departments; distinct group keys are retained by local evidence.
manual={}
def row(s, ids, label,role,zone=None,why='',primary=None,confidence='visual_source_name'):
 for i in ids.split():manual[(s,i)]={'label':label,'role':role,'zone':zone,'reason':why,'primary':primary,'confidence':confidence}
row('06','S234','中医门诊诊疗锚','clinical_specialty_anchor',why='原图中医名称，独立面向门诊大厅')
row('10','S141','急诊药事服务锚','shared_medical_service',why='原图急诊药房，通向候诊区')
row('12','S034 S035','东北药事储藏单元','group_member','Z05','原图同色区域标注大输液储藏与西药库；均接东北通道及药事储藏，与药事功能相符','manual:12:northeast_pharmacy_storage','visual_local_candidate')
row('12','S073','CT检查服务锚','medical_technical_anchor',why='原图CT机房，受审定边连中段北通道')
row('12','S120','影像读片服务锚','medical_technical_anchor',why='原图读片室，毗邻影像空间及公共通道')
row('12','S145','灌肠治疗专业锚','clinical_specialty_anchor',why='原图灌肠房，通门诊西通道')
row('12','S181','输液治疗单元锚','clinical_specialty_anchor',why='原图成人、儿童输液区，通两条候诊支路')
row('14','S014','药事大输液储藏与废纸箱辅助锚','shared_medical_service',why='原图清楚标注复合储藏区域；不拆分原节点')
row('15','S273 S275','东翼教学单元','group_member','Z11','原图连续两间教室，同一公共通道、同一功能区域','manual:15:teaching_east','visual_local_candidate')
row('15','S305','西翼会议示教辅助锚','staff_support_anchor',why='原图会议示教，西纵翼通道；具体所属科室仍不明',confidence='visual_role_zone_provisional')
row('15','S382','西南翼会议示教辅助锚','staff_support_anchor',why='原图会议示教，西南翼通道；具体所属科室仍不明',confidence='visual_role_zone_provisional')
row('19','S035 S049','静点中心治疗与配药单元','group_member','Z04','原图配药与儿童输液，均与同一护士站直接相通，配药为该治疗区辅助而非独立药房','manual:19:infusion_unit','visual_local_candidate')
row('19','S037','东北门诊诊疗锚','clinical_specialty_anchor',why='原图诊室，与东北横向通道相接；科名未证')
row('19','S089','麻药管理服务锚','shared_medical_service',why='原图麻药室，功能名称清楚，未有已审定人员通行，不补边')
row('23','S042 S064','放射区诊疗及示教单元','group_member','Z03','原图同一放射区配色且两处原审定通行至放射通道候诊区','manual:23:radiology_support','visual_local_candidate')
row('24','S071','药事配液洁具辅助锚','staff_support_anchor',why='原图洗衣洁具，直接连维生素配置操作间，保持既有Z05')
row('29','S001','扇形翼1门诊粗粒度组团锚','coarse_program_anchor',why='原图为一处扇形多房间组合而非单间，联翼部连接大厅1区，原粒度保留')
row('29','S002','扇形翼3门诊粗粒度组团锚','coarse_program_anchor',why='原图为独立另一扇形组团，联大厅3区；与S001不合并')
row('29','S003','西药服务锚','shared_medical_service',why='原图西药区，受审定通挂号收费')
row('29','S006','中药服务锚','shared_medical_service',why='原图中药区，通挂号收费及楼梯交通核')
row('30','S003 S004 S023 S034','医护办公与内部配套单元','group_member','Z11','原图办公绿色区域，主任/医办、医护交通核、库房均对应医护办公区两支通道','manual:30:staff_office','visual_local_candidate')
row('31','S007','24小时发药服务锚','shared_medical_service',why='原图二十四小时发药，联北侧通道')
row('31','S041','独立楼梯与电梯交通锚','circulation_anchor','Z14','原图楼梯与电梯，现有候选Z13不合适，按论文交通核Z14；未审定门不新增','',confidence='visual_role_zone_provisional')
row('32','S039','影像MR检查锚','medical_technical_anchor',why='原图及原标注影像空间，保留原MIR名称，不强改图纸文字')
row('32','S040','影像MR配套锚','medical_technical_anchor',why='原影像区节点与公共候诊通道相接，具体MRI/配套用途保留原标注不推测')
row('35','S001','胎监兼氧吧诊疗锚','clinical_specialty_anchor',why='原图可见检查床及诊疗前侧通道；既有建议门诊分区，仅低置信',confidence='visual_role_zone_provisional')
row('35','S078','出入院办理服务锚','public_service_anchor',why='原图标签与桌椅服务区，通门厅，出入院办理Z09不并入普通门诊')
row('36','S004','餐厨后勤内部交通锚','logistics_circulation_anchor',why='原图后勤通道形制，原明示餐厨后勤通道，原Z12保留，不补边')
row('36','S084','120值班中心公共服务锚','staff_support_anchor',why='原编号区域及原名称，急诊值班公共区；原Z06保留，无审定边不新增')
row('36','S110','变电所设备服务锚','building_service_anchor',why='原编号区域配已有原标注变电所，原Z13保持')
row('36','S134','儿童输液治疗锚','clinical_specialty_anchor',why='原图一排输液席位，与儿童输液候诊通道受审定相通')
for i in 'S001 S002 S003 S005 S006 S007 S008 S011 S012 S135 S136 S140 S173 S174 S183 S184 S185 S186 S187'.split():
 manual[('36',i)]={'exclude':True,'reason':'原图局部无可辨功能文字或编号解释，原类型unknown且没有受审定直接通行；不能可靠区分辅助房间/设备/其他用途。保持原库，分组训练视图暂不纳入；不表示该空间不重要。'}
row('39','S066','输液中心护士站','group_member','Z06','原双区域护士站/输液中心；原图编号8；直接连输液中心S064及S065，主为输液中心，护士站观察区保留副归属','obs:svg:39:Z06','resolved_original_overlap')
row('39','S073','影像登记接口','shared_medical_service','Z03','原图编号19，原SVG明确登记接口单元；影像中心为副归属','obs:svg:39:Z18','resolved_original_overlap')
row('39','S076','放射登记接口','shared_medical_service','Z03','原图编号19，原SVG明确登记接口单元；放射科为副归属','obs:svg:39:Z18','resolved_original_overlap')
row('39','S090','超声中心护士站','group_member','Z03','原图编号8，直接连接超声内部通道S089，主超声中心，原护士站副归属','obs:svg:39:Z15','resolved_original_overlap')
row('39','S101','门诊配镜服务锚','public_service_anchor','Z01','原图编号3且原SVG有配镜中心独立子区，门诊大厅仅副归属','obs:svg:39:Z03','resolved_original_overlap')
row('39','S103','导诊咨询服务锚','public_service_anchor','Z01','原图编号2及原SVG明确导诊咨询独立区域，门诊大厅副归属','obs:svg:39:Z02','resolved_original_overlap')
row('54','S022','西侧护理诊室专业锚','clinical_specialty_anchor',why='原图Cabinet Infirmières F.O.D.，西侧四号通道，保持独立')
row('54','S027','东侧护理诊室专业锚','clinical_specialty_anchor',why='原图Cabinet Infirmières C.M.P.，东侧四号通道，保持独立')
row('56','S001 S006 S002 S007','足病门诊局部诊疗单元','group_member','Z04','原图Sas及Salle de soins、候诊、足病器械灭菌相邻且有实际通行，明确统一足病单元；纠正原候选设备名称，不新增通行','manual:56:podiatry','visual_local_candidate')
row('56','S008','医疗废物辅助锚','logistics_support_anchor',why='原图Dasri医疗废物间，即使无通行边也不能据面积删除')
row('79','S001','远程视频咨询诊疗锚','clinical_specialty_anchor',why='原图ビデオ・コンサル室，原受审定连候诊')
row('83','S004 S008 S010 S013','眼科临床诊疗与问诊检查单元','group_member',None,'原图明确処置室、診察室、問診コーナー、暗室，连中待合；眼科项目名明确，原分区分别保留','manual:83:ophthalmology','visual_local_candidate')
row('92','S011','联合诊室专业锚','clinical_specialty_anchor',why='原图联合诊室两把牙椅，连公共通道')
row('92','S015','医疗废物辅助锚','logistics_support_anchor',why='原图医废间，Z12明确，无原通行仍保留')
row('100','S008','肾脏相关诊疗支持锚','clinical_specialty_anchor',why='原图编号7与原标注Allied Health/Renal Ready Room，候诊直接连通；不杜撰专科细分')
# Preserve the provisional taxonomy when no reliable override; unknown type names already have separately recorded QA candidate.
NP={}
for outer in range(5):
 f=RUN/f'fold{outer}'/'design_Frequency_20261207.npz'
 with np.load(f,allow_pickle=False) as a:
  for key in a.files:
   if not key.endswith('_ids'):continue
   sid=key[:-4]; ids=a[key].tolist();pairs=a[sid+'_pairs']; labels=a[sid+'_labels']
   pos=[(ids[i],ids[j]) for i,j in pairs[labels==1]];neg=[(ids[i],ids[j]) for i,j in pairs[labels==0]]
   NP[sid]=(ids,pos,neg,outer)
assert len(NP)==110
def pair(a,b):return tuple(sorted((a,b)))
def summary(ids,p,n,orig_ids,orig_p,orig_n):
 graph=nx.Graph();graph.add_nodes_from(orig_ids);graph.add_edges_from(orig_p)
 removed=set(orig_ids)-set(ids);sub=graph.subgraph(ids);art=set(nx.articulation_points(graph));bridge_nodes=set(itertools.chain.from_iterable(nx.bridges(graph)))
 return {'nodes':len(ids),'positive':len(p),'negative':len(n),'candidate':len(ids)*(len(ids)-1)//2,'unknown':len(ids)*(len(ids)-1)//2-len(p)-len(n),'isolated':len(list(nx.isolates(sub))),'components':nx.number_connected_components(sub),'original_isolated':len(list(nx.isolates(graph))),'original_components':nx.number_connected_components(graph),'removed_nodes':len(removed),'removed_positive':len(orig_p)-len(p),'removed_negative':len(orig_n)-len(n),'removed_articulation_points':sorted(removed&art),'removed_bridge_edge_endpoints':sorted(removed&bridge_nodes)}
def main():
 allm=[];resolved=[];freeze={};counts=collections.defaultdict(collections.Counter);prior=collections.Counter()
 for f in sorted((OLD/'full').glob('*/organization.json'),key=lambda p:int(p.parent.name)):
  sid=f.parent.name;qf=QA/sid/'integrated.json';d=load(f);q=load(qf);qa={x['space_id']:x for x in q['rooms']};ids,pos,neg,fold=NP[sid];source={x['space_id']:x for x in d['room_assignments']}
  assert set(ids)==set(source);assert {pair(*e) for e in pos}=={pair(*e) for e in d['original_reviewed_access_edges']}
  freeze[str(f.relative_to(ROOT))]=sha(f); freeze[str(qf.relative_to(ROOT))]=sha(qf)
  records=[]; excluded=[]; original_groups={g['id']:g for g in d['organizations']}; observed={g['region_id']:g for g in d['observed_regions']}
  for k in ids:
   a=source[k];r=qa[k];s=r['suggested'];b=r['baseline_semantics'];old=a['candidate_organization_id'];x=manual.get((sid,k));base_name=r['geometry']['name']; oldstatus=a['status']
   if x and x.get('exclude'):
    assert oldstatus=='unassigned';excluded.append({'id':k,'reason':x['reason'],'source_type':b['type'],'source_zone':b['functional_zone'],'suggested_zone':s['zone'],'original_name':base_name,'source_scope':b['scope'],'source_level':b['level'],'original_role':a['role'],'room_location_px':a['geometry']['centroid_px'],'reviewed_access_neighbors':[j if i==k else i for i,j in pos if k in (i,j)]});resolved.append({'sample_id':sid,'space_id':k,'original_status':oldstatus,'decision':'exclude_expanded_and_strict',**x});continue
   if x:
    primary=x['primary'] or f'anchor:{sid}:review:{k}'
    zone=x['zone'] or s['zone'];role=x['role'];name=x['label'];status=x['confidence'];why=x['reason'];resolved.append({'sample_id':sid,'space_id':k,'original_status':oldstatus,'decision':'retain_as_reviewed_anchor_or_group','primary':primary,'zone':zone,**x})
   else:
    assert old and oldstatus not in ('unassigned','conflicting_observed_membership'),(sid,k,oldstatus)
    primary=old;zone=s['zone'];role=a['role'];name=a['organization_name'];status=oldstatus;why=a['evidence']
   assert zone in {f'Z{i:02d}' for i in range(1,15)}
   board=next(z['board'] for zz,z in q['functional_zones'].items() if zz==zone)
   st=s['type']; assert st!='unknown'
   display_name=s['name'] or base_name
   # strict candidate mask based on source semantic certainty + evidence, not model output
   path=a.get('selected_evidence_path') or {};steps=path.get('step_evidence',[])
   strong_path=bool(steps) and all(any(v in stp for v in ('reviewed_access','raw_service','raw_shared_wall')) for stp in steps)
   known_semantic=b['type']!='unknown' and b['functional_zone']!='unknown' and b['known']=='confirmed'
   good_status=status in ('observed_region_membership','shared_role','resolved_original_overlap','visual_source_name','visual_local_candidate') or (status=='candidate_medium' and (strong_path or why=='explicit_room_or_local_circulation_name_and_local_evidence'))
   strict=known_semantic and good_status and (not x or x.get('zone') is None or x['zone']==b['functional_zone'])
   records.append({'space_id':k,'primary_organization_id':primary,'primary_organization_name':name,'role':role,'functional_zone':zone,'board':board,'source_name':base_name,'display_name':display_name,'source_type':b['type'],'candidate_type':st,'source_zone':b['functional_zone'],'original_scope':b['scope'],'source_level':b['level'],'historical_status':status,'reason':why,'original_observed_region_ids':a['observed_region_ids'],'prior_organization_id':old,'prior_status':oldstatus,'scope_note':'historical source scope may remain unknown; no fabricated business-scope code','strict_eligible':strict,'expanded_eligible':True,'strict_exclusion_reason':None if strict else ('source_semantic_uncertainty' if not known_semantic else 'organization_evidence_insufficient_or_zone_override'),'geometry':a['geometry'],'design_time_feature_eligible':False})
  retained={x['space_id'] for x in records};strict_set={x['space_id'] for x in records if x['strict_eligible']}
  output={'schema':'historical_organization_eligibility.v1','sample_id':sid,'source_group':d['source_group'],'outer_fold':fold,'project':d['project'],'records':records,'excluded_expanded':excluded,'rule':'expanded accepts explicit historical candidate role/zone/group; strict requires known source type,zone,confirmed and source observed/visual or supported primary evidence. Neither is new verified truth; candidate masks retrospective only. No model-result-based filtering.'}
  groups=collections.defaultdict(list)
  for r in records:groups[r['primary_organization_id']].append(r)
  output['primary_organizations']=[{'id':g,'name':rs[0]['primary_organization_name'],'member_space_ids':[x['space_id'] for x in rs],'member_zones':dict(collections.Counter(x['functional_zone'] for x in rs)),'is_multi_space':len(rs)>1,'original_observed_group':observed.get(g),'original_organization':original_groups.get(g)} for g,rs in sorted(groups.items())]
  output['views']={}
  for key,mask in [('expanded_complete_candidate',retained),('strict_source_evidence',strict_set)]:
   pp=[list(e) for e in pos if set(e)<=mask];nn=[list(e) for e in neg if set(e)<=mask];order=[k for k in ids if k in mask]
   st=summary(order,pp,nn,ids,pos,neg); assert len(order)==len(set(order));assert not set(map(tuple,pp))&set(map(tuple,nn))
   viewed=[x for x in records if x['space_id'] in mask]
   assert all(x['primary_organization_id'] and x['functional_zone'].startswith('Z') and x['role'] and x['candidate_type']!='unknown' for x in viewed)
   st['complete_fields']=len(viewed);st['coverage']=1.0 if order else None
   output['views'][key]={'space_ids':order,'positive_pairs':pp,'negative_pairs':nn,'unknown_definition':'all within-plan unordered pairs excluding listed positive/negative; not negative','statistics':st,'removed_nodes':[k for k in ids if k not in mask]}
   for k,val in st.items():
    if isinstance(val,int):counts[key][k]+=val
    elif isinstance(val,list):counts[key][k]+=len(val)
  original=summary(ids,pos,neg,ids,pos,neg);prior.update({k:v for k,v in original.items() if isinstance(v,int)})
  save(O/'full'/sid/'training-view.json',output)
  allm.append({'sample_id':sid,'outer_fold':fold,'source_group':d['source_group'],'expanded':output['views']['expanded_complete_candidate']['statistics'],'strict':output['views']['strict_source_evidence']['statistics'],'excluded_expanded':excluded,'output_sha256':sha(O/'full'/sid/'training-view.json')})
 assert len(allm)==110 and prior['nodes']==10374 and prior['positive']==10474 and prior['negative']==10843
 assert len([x for x in resolved if x['original_status'] in ('unassigned','conflicting_observed_membership')])==76
 for k,v in freeze.items():assert sha(ROOT/k)==v
 for fold in range(5):
  f=RUN/f'fold{fold}'/'design_Frequency_20261207.npz';freeze[str(f.relative_to(ROOT))]=sha(f)
 save(O/'source-freeze.json',freeze);save(O/'resolution-log.json',resolved)
 # Flat exclusion TSV includes original name/type/zone/position/actual access impact.
 with (O/'expanded-exclusions.tsv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f,delimiter='\t');w.writerow(['sample_id','space_id','name','source_type','source_zone','suggested_zone','source_scope','source_level','position_px','reviewed_access_neighbors','reason'])
  for s in allm:
   for a in s['excluded_expanded']:w.writerow([s['sample_id'],a['id'],a['original_name'],a['source_type'],a['source_zone'],a['suggested_zone'],a['source_scope'],a['source_level'],a['room_location_px'],a['reviewed_access_neighbors'],a['reason']])
 m={'status':'PASS','samples':110,'prior':dict(prior),'views':{k:dict(v) for k,v in counts.items()},'full_case_manifest':allm,'source_hashes':len(freeze),'resolved_prior_uncertain':sum(x['original_status'] in ('unassigned','conflicting_observed_membership') and not x.get('exclude') for x in resolved),'excluded_prior_uncertain':sum(x.get('exclude',False) for x in resolved),'target_input_policy':'for training history or condition recognition; not target design-before labels','visual_crops_reviewed':76,'original_data_unchanged':True}
 save(O/'manifest.json',m);print(json.dumps({k:v for k,v in m.items() if k!='full_case_manifest'},ensure_ascii=False))
if __name__=='__main__':main()
