import json,pathlib,collections,hashlib
from PIL import Image,ImageOps,ImageDraw,ImageFont
from shapely.geometry import Polygon,mapping
from shapely.ops import unary_union
import csv,shutil
P=pathlib.Path(r'D:\AA2024胡时利\thesis-writing\p-平面标注与数据处理')
O=P/'organization-history-v1-20261225'
C=P/'geometry-clean-v2-20261225/full-final'
def read(p):return json.loads(p.read_text(encoding='utf8'))
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
m=read(O/'manifest.json'); totals=collections.Counter(); roomroles=collections.Counter(); groupkinds=collections.Counter(); masked=m['within_plan_mask_validation']; review=[]
for s in m['samples']:
 sid=s['sample_id']; p=O/'full'/sid; d=read(p/'organization.json');c=read(C/sid/'display_geometry.json')
 r={a['id']:a for a in c['rooms']};a={x['space_id']:x for x in d['room_assignments']};g={x['id']:x for x in d['organizations']}
 assert set(a)==set(r); assert d['original_reviewed_access_edges']==c['display_reviewed_access_edges']
 assert set(g)=={x['candidate_organization_id'] for x in a.values() if x['candidate_organization_id']}
 seen=collections.Counter(k for x in g.values() for k in x['members'])
 assert all(v==1 for v in seen.values())
 access={tuple(sorted(e)) for e in c['display_reviewed_access_edges']}
 for org in g.values():
  groupkinds[org['kind']]+=1
  mem=set(org['members']); polys=[Polygon(r[k]['polygon_px']).buffer(0) for k in mem]
  org['geometry']['annotated_union_geojson_px']=mapping(unary_union(polys))
  org['internal_reviewed_access_pairs']=[list(e) for e in sorted(access) if set(e)<=mem]
  org['internal_raw_typed_evidence']=[x for x in d['raw_typed_relations'] if x.get('source') in mem and x.get('target') in mem and x['type'] in ('service','shared_wall')]
  org['study_scope']='candidate_historical_functional_unit' if org['kind'] not in ('shared_anchor','single_named_anchor_not_group','observed_region') else org['kind']
 for k,x in a.items():
  gid=x['candidate_organization_id']; org=g.get(gid)
  if x['evidence']=='same_shared_access_anchor_local_adjacent_rooms':x['status']='candidate_low'
  if gid: assert k in org['members']
  x['organization_kind']=org['kind'] if org else None
  x['organization_name']=org['name'] if org else None
  x['role']='group_member' if org and len(org['members'])>1 and org['kind']!='shared_anchor' else ('shared_anchor_or_support' if org and org['kind']=='shared_anchor' else ('single_named_anchor_not_group' if org else 'unassigned_or_conflict'))
  roomroles[x['role']]+=1
  x['geometry']={j:r[k][j] for j in ('polygon_px','centroid_px','bbox_px','polygon_area_px2','bbox_width_px','bbox_height_px','oriented_long_px','oriented_short_px','polygon_area_share_of_sum')};x['geometry']['metric_dimensions']=None
  x['suggested_name']=x['name'] if x['name'] not in ('名称未确认','') else '未确认空间 '+k
  if x['status']=='unassigned':review.append({'sample_id':sid,'space_id':k,'name':x['name'],'zone':x['suggested_zone'],'reason':x['evidence']})
 for e in d['interfaces']:
  assert e['source'] in g and e['target'] in g
  if e['type']=='reviewed_access_interface':
   assert all(tuple(sorted(x)) in access for x in e['evidence_room_pairs'])
  else:assert all(len(x)==3 for x in e['evidence_room_pairs'])
 d['design_time_contract']={'allowed':'only independently supplied task program membership and needed shared services, or history statistics fitted on training sources','forbidden':'retrospective target membership, polygons, actual direct access, inferred labels or region identifiers','status':'no design-time program generated from completed targets'}
 write(p/'organization.json',d)
 with (p/'room-membership.tsv').open('w',encoding='utf-8-sig',newline='') as f:
  wr=csv.writer(f,delimiter='\t');wr.writerow(['space_id','source_name','source_zone','suggested_zone','board','organization_id','organization_name','organization_kind','status','evidence','observed_region_ids','role'])
  for x in a.values():wr.writerow([x['space_id'],x['name'],x['source_zone'],x['suggested_zone'],x['board'],x['candidate_organization_id'],x['organization_name'],x['organization_kind'],x['status'],x['evidence'],';'.join(x['observed_region_ids']),x['role']])
 counts=collections.Counter(x['status'] for x in a.values())
 for k in ('room_count','observed_regions','reviewed_edges','organization_groups','shared_anchors','single_named_not_groups','interfaces'):counts[k]=s['counts'][k]
 s['counts']=dict(counts);totals.update(counts)
 s['files']={x.name:sha(x) for x in p.iterdir() if x.is_file()}
assert totals['room_count']==10374 and totals['reviewed_edges']==10474
freeze=read(O/'source-freeze.json')
for f,h in freeze.items():assert sha(P.parent/f)==h
m['totals']=dict(totals);m['room_roles']=dict(roomroles);m['organization_kinds']=dict(groupkinds);m['unassigned_review']=review;m['verified_no_added_access_edges']=True;m['all_rooms_unique_valid_membership_or_explicit_unknown']=True
m['full_render_counts']={ext:len(list((O/'full').glob('*/organization.'+ext))) for ext in ('json','svg','png')}
write(O/'manifest.json',m)
# Full thumbnail contact sheets, original and result paired. 10 rows per sheet.
S=O/'contact-sheets';S.mkdir(exist_ok=True)
font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',22)
small=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',16)
items=m['samples']
for ix in range(0,len(items),10):
 im=Image.new('RGB',(1650,1920),'white');draw=ImageDraw.Draw(im);draw.text((20,12),f'历史组团复核 / {ix+1:03d}–{min(ix+10,len(items)):03d}  原图 → 推断组织',font=font,fill='#23333b')
 for j,s in enumerate(items[ix:ix+10]):
  x=(j%2)*825; y=52+(j//2)*370; sid=s['sample_id'];counts=s['counts']; draw.text((x+10,y),f'{sid} {s["project"][:32]}  {counts["room_count"]}空间 / {counts["organization_groups"]}组 / 未定{counts.get("unassigned",0)}',font=small,fill='#26343b')
  for n,src in enumerate([C/sid/'original.png', O/'full'/sid/'organization.png']):
   a=Image.open(src).convert('RGB');a.thumbnail((402,335),Image.Resampling.LANCZOS);im.paste(a,(x+8+n*410+(400-a.width)//2,y+30+(335-a.height)//2))
 im.save(S/f'contact-{1+ix//10:02d}.png')
print(json.dumps({'totals':m['totals'],'roles':m['room_roles'],'kinds':m['organization_kinds'],'validation':masked,'sourcefiles':len(freeze),'renders':m['full_render_counts'],'unassigned':review},ensure_ascii=False))
