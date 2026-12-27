from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];D=next(ROOT.parent.glob('p-*'))
read=lambda p:json.loads(p.read_text(encoding='utf8'))
scan={x['sid']:x for x in read(P/'history_scan.json')}
cases={'101':'中心公共节点辐射','58':'长公共通道组织','20':'多公共节点组合','109':'公共通行环路','93':'已标庭院与多组团'}
F='C:/Windows/Fonts/msyh.ttc';f=lambda n:ImageFont.truetype(F,n)
out=[]
for sid,label in cases.items():
 r=scan[sid];a=read(D/'geometry-v1-20261225'/'full'/sid/'geometry.json');h=read(D/'organization-history-v1-20261225'/'full'/sid/'organization.json')
 assert a['sample_id']==h['sample_id']==sid;assert not a['geometry_masks']['metric_scale'] and not a['geometry_masks']['real_building_envelope']
 b=a['annotation_bounds_px'];x0,y0,x1,y1=b if isinstance(b,list) else [b[k] for k in ['min_x','min_y','max_x','max_y']]
 S={s['id']:s for s in a['spaces']};im=Image.new('RGB',(1400,930),'white');d=ImageDraw.Draw(im)
 d.text((30,15),f'历史案例 {sid}｜{label}（观察描述）',font=f(36),fill='#25344b')
 d.text((30,70),f'{r["rooms"]}标注空间 / {r["public_nodes"]}公共节点 / {r["public_edges"]}审定公共边 / {r["cycle_rank"]}图回路 / {len(h["observed_regions"])}原SVG区域',font=f(24),fill='#63748a')
 scale=min(1300/(x1-x0),660/(y1-y0));ox=(1400-scale*(x1-x0))/2;oy=120+(660-scale*(y1-y0))/2
 def xy(q):return (ox+(q[0]-x0)*scale,oy+(q[1]-y0)*scale)
 for s in S.values():
  typ=s['type'];pts=[xy(v) for v in s['polygon_px']]
  color='#d7ebdf' if typ=='courtyard' else '#d8e8e7' if s['id'] in r['public_nodes_info'] else '#e9edf2'
  d.polygon(pts,fill=color,outline='#8796a2')
  if typ=='courtyard':
   # Only explicitly annotated courtyard; no classification of blank image.
   cc=xy(s['interior_point_px']);d.text(cc,'庭院',font=f(18),fill='#396d4f',anchor='mm')
 # Explicit observed SVG region boundary only, not guessed group.
 for z in h['observed_regions']:
  for poly in z.get('outline_px',[]):
   if len(poly)>2:d.line([xy(v) for v in poly]+[xy(poly[0])],fill='#ce9856',width=2)
 for x,y in r['public_edges_list']:
  aa=xy(S[x]['interior_point_px']);bb=xy(S[y]['interior_point_px']);d.line((aa,bb),fill='#426e88',width=2)
 for k in r['public_nodes_info']:
  xx,yy=xy(S[k]['interior_point_px']);d.ellipse((xx-4,yy-4,xx+4,yy+4),fill='#335c76')
 d.text((30,810),'灰=标注非公共空间｜青=公共节点｜绿=原标注庭院｜橙=原SVG区域｜蓝线=复核公共关系',font=f(22),fill='#63748a')
 d.text((30,855),'白色为未标注/间隙，非自动庭院；无完整外轮廓/真实柱网/米制尺度。线为图关系示意，不是实际步行路线。',font=f(20),fill='#63748a')
 im.save(P/f'case_{sid}_evidence.png')
 out.append(dict(id=sid,interpretation=label,project=r['project'],rooms=r['rooms'],public_nodes=r['public_nodes'],public_edges=r['public_edges'],cycle_rank=r['cycle_rank'],max_public_degree=r['max_public_degree'],max_room_degree=r['max_room_degree'],max_corridor_aspect=r['max_corridor_aspect'],courtyard_ids=r['courtyard_ids'],observed_regions=[dict(id=z['region_id'],label=z['label'],members=len(z['member_space_ids'])) for z in h['observed_regions']],derived_organization_count=len(h['organizations']),sources=dict(geometry=f'geometry-v1-20261225/full/{sid}/geometry.json',organization=f'organization-history-v1-20261225/full/{sid}/organization.json'),not_available=['true_envelope','metric_scale','column_grid']))
(P/'reference_cases.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')

