"""Integrated observation and provisional annotation layers. No source changes; no training."""
import argparse,collections,csv,hashlib,json,math,pathlib,sys,xml.etree.ElementTree as E
from shapely.geometry import Polygon
from shapely.ops import unary_union
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
MACROS={'B01':'普通门诊核心功能','B02':'独立医疗业务功能','B03':'建筑共享与运行保障功能'}
def board(z):
 if z=='not_applicable':return None
 k=int(z[1:]);return 'B01' if k<=5 else 'B02' if k<=10 else 'B03'
COLORS=['#efd9d5','#e8c8c4','#f3e3df','#dcb5ac','#efcebb','#ccdce3','#c0cddf','#dce9eb','#cbd6e8','#acbfce','#dfe4db','#cfd9cc','#e6e6e4','#c6cfc5']
def color(z):return '#f3f3f3' if z=='not_applicable' else COLORS[int(z[1:])-1]
def pair(a,b):return tuple(sorted((a,b)))
def groups(sid,rooms,obs,qa):
 by={r['space_id']:r for r in rooms};pg={k:Polygon(r['geometry']['polygon_px']) for k,r in by.items()};adj={k:set() for k in by};evidence=collections.defaultdict(set)
 def add(a,b,why):
  if a==b or a not in by or b not in by:return
  z=by[a]['suggested']['zone']
  if z=='not_applicable' or z!=by[b]['suggested']['zone']:return
  adj[a].add(b);adj[b].add(a);evidence[pair(a,b)].add(why)
 for a,b in qa['relations']['frozen_reviewed_direct_access']['access']:add(a,b,'reviewed_direct_access_same_zone')
 for q in qa['relations']['raw_typed']:
  if q['type']=='shared_wall':add(q['source'],q['target'],'observed_shared_wall_same_zone')
 for r in obs['regions']:
  # Only a candidate relation from explicit original membership; same taxonomy zone separately.
  grouped=collections.defaultdict(list)
  for k in r['member_space_ids']:grouped[by[k]['suggested']['zone']].append(k)
  for z,ids in grouped.items():
   if z=='not_applicable' or len(ids)<2:continue
   for k in ids[1:]:add(ids[0],k,'same_explicit_observed_region:'+r['region_id'])
 for q in qa['relations']['geometry_near_unlabelled']:
  a,b=q['space_pair'];a1,b1,A1,B1=pg[a].bounds;a2,b2,A2,B2=pg[b].bounds
  ox=max(0,min(A1,A2)-max(a1,a2));oy=max(0,min(B1,B2)-max(b1,b2))
  side_overlap=ox>=.25*min(A1-a1,A2-a2) or oy>=.25*min(B1-b1,B2-b2)
  if side_overlap:add(a,b,'geometry_neighbour_same_zone_not_access')
 seen=set();cs=[]
 for k in sorted(by):
  if by[k]['suggested']['zone']=='not_applicable' or k in seen:continue
  todo=[k];seen.add(k);mem=[]
  while todo:
   v=todo.pop();mem.append(v)
   for j in adj[v]-seen:seen.add(j);todo.append(j)
  mem=sorted(mem);z=by[k]['suggested']['zone'];rs=sorted({rid for j in mem for rid in by[j]['observed_region_ids']})
  kinds=sorted({v for p,w in evidence.items() if p[0] in mem and p[1] in mem for v in w})
  inferred=sum(by[j]['suggested']['zone_status'].startswith('provisional') for j in mem)
  conf='low_provisional' if inferred or not kinds or all(w.startswith('geometry_neighbour') for w in kinds) else 'medium_provisional'
  u=unary_union([pg[j] for j in mem]);outline=[]
  for poly in ([u] if u.geom_type=='Polygon' else list(u.geoms)):
   if poly.geom_type=='Polygon':outline.append(dict(exterior=list(map(list,poly.exterior.coords)),interiors=[list(map(list,r.coords)) for r in poly.interiors]))
  cs.append(dict(zone=z,board=board(z),member_space_ids=mem,observed_region_ids=rs,evidence_types=kinds,confidence=conf,suggested_zone_member_count=inferred,group_kind='candidate_spatial_component_not_verified_department',annotated_union_outline_px=outline,union_not_true_group_boundary=True))
 counters=collections.Counter()
 for c in sorted(cs,key=lambda v:(v['zone'],v['member_space_ids'][0])):
  z=c['zone'];counters[z]+=1;c['group_id']=f'cand:{sid}:{z}:G{counters[z]:03d}'
 return cs
def tag(parent,n,attrs,text=None):
 a=E.SubElement(parent,n,{k:str(v) for k,v in attrs.items()})
 if text is not None:a.text=text
 return a
def poly_points(q):return ' '.join(f'{x},{y}' for x,y in q)
def svg(out,d,kind):
 x,y,X,Y=d['floor']['annotation_bounds_px'];w,h=X-x,Y-y;span=max(w,h);m=span*.035;sw=span/1600
 r=E.Element('svg',{'xmlns':'http://www.w3.org/2000/svg','viewBox':f'{x-m} {y-m} {w+2*m} {h+2*m}'})
 tag(r,'title',{},f'{d["sample_id"]} {kind} 源观测／暂定候选')
 tag(r,'rect',dict(x=x-m,y=y-m,width=w+2*m,height=h+2*m,fill='white'))
 layer=tag(r,'g',{'id':'rooms'});points={}
 for n in d['rooms']:
  s=n['suggested'];g=n['geometry'];sid=n['space_id'];a,b=g['interior_point_px'];points[sid]=(a,b)
  v=tag(layer,'polygon',{'id':'room-'+sid,'points':poly_points(g['polygon_px']),'fill':color(s['zone']) if kind=='zones' else '#efefed','stroke':'#62686b','stroke-width':sw,'data-zone':s['zone'],'data-board':s['board'] or 'background','data-status':s['zone_status'],'stroke-dasharray':f'{sw*3} {sw*2}' if kind=='zones' and s['zone_status'].startswith('provisional') else 'none'})
  tag(v,'title',{},f'{sid} {s["name"]} | {s["zone"]} | {s["zone_status"]}')
 if kind=='regions':
  g=tag(r,'g',{'id':'observed-regions'})
  for reg in d['observed_regions']:
   for i,q in enumerate(reg.get('outline_px') or []):
    z=tag(g,'polygon',{'id':reg['region_id'].replace(':','-')+'-'+str(i),'points':poly_points(q),'fill':'none','stroke':'#9b5757','stroke-width':sw*2});tag(z,'title',{},reg['label']+' 原SVG观察区域')
  c=tag(r,'g',{'id':'candidate-components'})
  for q in d['candidate_groups']:
   for i,p in enumerate(q['annotated_union_outline_px']):
    z=tag(c,'polygon',{'id':q['group_id'].replace(':','-')+'-'+str(i),'points':poly_points(p['exterior']),'fill':'none','stroke':'#596d7c','stroke-dasharray':f'{sw*5} {sw*3}','stroke-width':sw*1.3});tag(z,'title',{},q['group_id']+' 候选组件非真实科室边界')
 if kind=='access':
  g=tag(r,'g',{'id':'reviewed-direct-access'})
  for i,(a,b) in enumerate(d['relations']['reviewed_direct_access']['access']):
   x1,y1=points[a];x2,y2=points[b];tag(g,'line',{'id':f'edge-{a}-{b}','x1':x1,'y1':y1,'x2':x2,'y2':y2,'stroke':'#a35959','stroke-width':sw*1.2,'data-source':a,'data-target':b})
  opens=tag(r,'g',{'id':'source-located-openings'})
  for q in d['relations']['raw_typed']:
   for o in q.get('openings',[]):
    a,b=o['position_px'];tag(opens,'circle',{'id':'opening-'+o['id'],'cx':a,'cy':b,'r':sw*2.2,'fill':'#a35959' if o['kind']=='door' else 'white','stroke':'#a35959','stroke-width':sw,'data-relation':q['id']})
   if q['type']=='entrance':
    a,b=q['position_px'];v=sw*4;tag(opens,'polygon',{'id':'entrance-'+q['id'],'points':f'{a},{b-v} {a-v},{b+v} {a+v},{b+v}','fill':'#41464a'})
 if kind in ('zones','names'):
  g=tag(r,'g',{'id':'labels','font-family':'Microsoft YaHei,Arial,sans-serif','fill':'#26363d','text-anchor':'middle','dominant-baseline':'middle'})
  for n in d['rooms']:
   s=n['suggested'];sid=n['space_id'];a,b=points[sid];g0=n['geometry'];ww=g0['bbox_width_px'];hh=g0['bbox_height_px']
   label=sid+' '+s['name'] if kind=='names' else s['zone']
   # Fit label to local bbox; editable vector remains zoomable; title contains full text.
   fontsize=max(.1,min(span/170,hh*.30,ww/(max(len(label),2)*.78)))
   tag(g,'text',{'id':'label-'+sid,'x':a,'y':b,'font-size':fontsize},label)
 E.ElementTree(r).write(out,encoding='utf-8',xml_declaration=True)
 # Exact geometry, taxonomy mapping and reviewed edge endpoints assertions.
 p=E.parse(out).getroot();allids={v.get('id'):v for v in p.iter() if v.get('id')}
 assert {k[5:] for k in allids if k.startswith('room-')}==set(points)
 for n in d['rooms']:assert [[float(v) for v in tok.split(',')] for tok in allids['room-'+n['space_id']].get('points').split()]==n['geometry']['polygon_px']
 if kind=='access':assert {(v.get('data-source'),v.get('data-target')) for k,v in allids.items() if k.startswith('edge-')}=={tuple(a) for a in d['relations']['reviewed_direct_access']['access']}
def render_png(path,d,zone_labels):
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 from matplotlib.patches import Polygon as Patch
 plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei','DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
 fig,axes=plt.subplots(2,2,figsize=(14,14),facecolor='white');axes=axes.ravel();x,y,X,Y=d['floor']['annotation_bounds_px'];span=max(X-x,Y-y);m=span*.03
 fig.suptitle(f'{d["sample_id"]}  {d["project"]}｜房间、分区、组团及真实连通',fontsize=18,x=.04,y=.988,ha='left')
 for ax,title in zip(axes,['01  房间功能分区（14类）','02  房间名称/编号（候选带*）','03  原观察区域 / 候选组团','04  审定直接通行（红线）']):
  ax.set_title(title,loc='left',fontsize=13,weight='bold',color='#25343a');ax.set_xlim(x-m,X+m);ax.set_ylim(Y+m,y-m);ax.set_aspect('equal');ax.axis('off')
 pts={}
 for n in d['rooms']:
  z=n['suggested']['zone'];g=n['geometry'];sid=n['space_id'];a,b=g['interior_point_px'];pts[sid]=(a,b);pro=n['suggested']['zone_status'].startswith('provisional')
  for j,ax in enumerate(axes):
   ax.add_patch(Patch(g['polygon_px'],facecolor=color(z) if j==0 else '#efefed',edgecolor='#777',lw=.35,linestyle='--' if j==0 and pro else '-'))
  fs=4 if len(d['rooms'])>150 else 6
  axes[0].text(a,b,z.replace('not_applicable','—'),ha='center',va='center',fontsize=fs,color='#29343a',clip_on=True)
  name=sid+' '+n['suggested']['name'] if len(d['rooms'])<=90 else sid
  if n['suggested']['type_status'].startswith('low_provisional'):name+='*'
  axes[1].text(a,b,name,ha='center',va='center',fontsize=fs,color='#29343a',clip_on=True)
 for q in d['observed_regions']:
  for p in q.get('outline_px') or []:axes[2].add_patch(Patch(p,fill=False,edgecolor='#a35959',lw=1.1))
 for q in d['candidate_groups']:
  for p in q['annotated_union_outline_px']:axes[2].add_patch(Patch(p['exterior'],fill=False,edgecolor='#526c80',lw=.55,linestyle='--'))
 for a,b in d['relations']['reviewed_direct_access']['access']:
  x1,y1=pts[a];x2,y2=pts[b];axes[3].plot([x1,x2],[y1,y2],color='#a35959',lw=.58)
 for a,b in pts.values():axes[3].plot(a,b,'.',color='#41464a',ms=1.8)
 fig.text(.04,.085,'三大板块：'+ '  /  '.join(b['label']+' '+str(len(b['member_space_ids']))+'间' for b in d['boards'].values()),fontsize=10,color='#25343a',weight='bold')
 fig.text(.04,.065,'分区：实线为原标签，虚线为暂定。观察区红实线，推断组团蓝灰虚线；均非真实外轮廓。连接线仅审定直接通行关系，不是路径。',fontsize=10,color='#535b5f')
 # Compact three macro category legend.
 for i,z in enumerate(sorted(zone_labels)):
  if z=='not_applicable':continue
  c=i%5;r=i//5;xx=.04+c*.19;yy=.048-r*.014
  fig.text(xx,yy,z+' '+zone_labels[z],fontsize=8.2,color='#26363d',bbox=dict(facecolor=color(z),edgecolor='none',pad=1.7))
 fig.text(.04,.002,'源图像素与相对尺度；没有可靠米制比例。密集图完整房名见names.svg和rooms.tsv。',fontsize=9,color='#666')
 fig.subplots_adjust(left=.035,right=.97,top=.915,bottom=.12,hspace=.15,wspace=.08);fig.savefig(path,dpi=115);plt.close(fig)
def validate_generated_rooms(records,tax):
 # Future design contract (not deployed): all generated rooms use agreed taxonomy.
 valid_zones={k for k in tax['functional_zones'] if k.startswith('Z')}
 valid_types=set(tax['space_types'])-{'unknown','courtyard','landscape'}
 errors=[]
 for n in records:
  sid=n.get('space_id')
  if not str(n.get('name','')).strip() or '未识别' in str(n.get('name','')) or str(n.get('name','')).startswith('疑似'):errors.append((sid,'missing_or_provisional_name'))
  if n.get('type') not in valid_types:errors.append((sid,'invalid_room_type'))
  if n.get('functional_zone') not in valid_zones:errors.append((sid,'missing_14_zone'))
  if n.get('level') not in tax['levels']:errors.append((sid,'invalid_level'))
 return errors
def main():
 a=argparse.ArgumentParser();a.add_argument('--root',required=True,type=pathlib.Path);a.add_argument('--output',required=True,type=pathlib.Path);a.add_argument('--ids',nargs='*');a.add_argument('--png',action='store_true');args=a.parse_args();root=args.root.resolve();out=args.output.resolve();out.mkdir(exist_ok=False,parents=True)
 qa=out.parent/'full';sg=out.parent/'suggestions';hier=root/'p-平面标注与数据处理/hierarchy-v1-20261225/full';ds=root/'m-MediGraph/datasets';m=read(qa/'manifest.json');sm=read(sg/'manifest.json');tax=read(ds/'taxonomy.json');Z={k:v['label'] for k,v in tax['functional_zones'].items() if k.startswith('Z')}
 ix={q['sample_id']:q for q in sm['samples']};freeze={};stats=[]
 assert validate_generated_rooms([dict(space_id='r',name='诊室',type='consultation',functional_zone='Z02',level='room')],tax)==[]
 assert len(validate_generated_rooms([dict(space_id='r',name='疑似房间',type='unknown',functional_zone='unknown',level='unknown')],tax))==4
 for s in m['samples']:
  sid=s['sample_id']
  if args.ids and sid not in args.ids:continue
  qf=qa/'samples'/f'{sid}.json';sf=sg/f'{sid}.json';of=hier/'observed'/f'{sid}.json';assert sha(qf)==s['sha256'] and sha(sf)==ix[sid]['hash']
  for f in [qf,sf,of]:freeze[str(f.relative_to(root))]=sha(f)
  q=read(qf);o=read(of);sugg=read(sf);sr={x['space_id']:x for x in sugg['rooms']};rooms=[]
  for n in o['nodes']:
   k=n['space_id'];v=sr[k];z=v['suggested_zone']
   rooms.append(dict(space_id=k,baseline_semantics=n['semantics'],geometry=n['geometry'],observed_region_ids=n['observed_region_ids'],suggested=dict(name=v['suggested_name'],type=v['suggested_type'],zone=z,zone_label=Z.get(z,'不适用背景'),board=board(z),board_label=MACROS.get(board(z)),zone_status=v['zone_suggestion_status'],type_status=v['type_suggestion_status'],confidence=v['zone_confidence'],zone_alternatives=v['zone_alternatives'],type_alternatives=v['type_alternatives']),candidate_group_id=None))
  cand=groups(sid,rooms,o,q);mem={k:r['group_id'] for r in cand for k in r['member_space_ids']};assert sum(len(r['member_space_ids']) for r in cand)==len(mem)
  for n in rooms:n['candidate_group_id']=mem.get(n['space_id']);assert (n['suggested']['zone']=='not_applicable')==(n['candidate_group_id'] is None)
  zstats={z:dict(zone=z,label=l,board=board(z),member_space_ids=[n['space_id'] for n in rooms if n['suggested']['zone']==z],candidate_group_ids=[g['group_id'] for g in cand if g['zone']==z]) for z,l in Z.items()}
  boards={b:dict(board=b,label=l,zones=[z for z in Z if board(z)==b],member_space_ids=[n['space_id'] for n in rooms if n['suggested']['board']==b]) for b,l in MACROS.items()}
  regions=[]
  for r in o['regions']:
   zc=collections.Counter(sr[k]['suggested_zone'] for k in r['member_space_ids']);regions.append(dict(r,member_zone_distribution=dict(zc),mixed_functional_zones=len(zc)>1,region_grouping_unchanged=True))
  f=read(root/o['source']['geometry']);floor=dict(o['floor'],annotation_bounds_px=f['annotation_bounds_px'],image=f['image'],coordinate_system=dict(origin='original raster upper-left (0,0)',x_axis='right',y_axis='down',units='px',relative_image='divide x by width, y by height',relative_annotation_bounds='subtract xmin/ymin and divide by annotated bounds width/height',metric_dimensions=None,scale_status='unverified'),original_polygon_coverage_not_building_envelope=True)
  d=dict(schema='mediplan.integrated_annotations.v1',sample_id=sid,project=q['project'],partition=q['partition'],taxonomy_version=tax['version'],floor=floor,boards=boards,functional_zones=zstats,observed_regions=regions,candidate_groups=cand,rooms=rooms,relations=dict(raw_typed=q['relations']['raw_typed'],reviewed_direct_access=q['relations']['frozen_reviewed_direct_access'],supervision_scope=q['relations']['frozen_supervision_scope'],new_verified_relations=[],qa_flags=dict(opening_geometry=q['relations']['opening_geometry_flags'],entrance_geometry=q['relations']['entrance_geometry_flags'],isolated=q['relations']['non_background_isolated_nodes'])),warning='Retrospective candidate labels and groups are not verified truth and not design-stage inputs')
  t=out/sid;t.mkdir();write(t/'integrated.json',d)
  with (t/'rooms.tsv').open('w',encoding='utf-8-sig',newline='') as ff:
   ww=csv.writer(ff,delimiter='\t');ww.writerow(['space_id','原图名称','建议名称','原用途','建议用途','原分区','建议分区','板块','候选组团','置信','重心X_px','重心Y_px','长_px','宽_px','面积_px2','面积份额','米制标定'])
   for n in rooms:
    b=n['baseline_semantics'];g=n['geometry'];v=n['suggested'];ww.writerow([n['space_id'],b['raw']['name'],v['name'],b['type'],v['type'],b['functional_zone'],v['zone'],v['board_label'],n['candidate_group_id'],v['confidence'],*g['centroid_px'],g['oriented_long_px'],g['oriented_short_px'],g['polygon_area_px2'],g['polygon_area_share_of_sum'],'未知'])
  for mode in ['zones','names','regions','access']:svg(t/(mode+'.svg'),d,mode)
  if args.png:render_png(t/'overview.png',d,Z)
  assert len(rooms)==s['nodes'] and len({n['space_id'] for n in rooms})==len(rooms) and all(n['suggested']['name'] and n['suggested']['zone'] in {*Z,'not_applicable'} for n in rooms)
  assert sum(len(x['member_space_ids']) for x in boards.values())==len(mem)
  assert sum(len(x['member_space_ids']) for x in zstats.values())==len(mem)
  stats.append(dict(sample_id=sid,rooms=len(rooms),non_background=len(mem),observed_regions=len(regions),candidate_groups=len(cand),mixed_observed_regions=sum(r['mixed_functional_zones'] for r in regions),reviewed_access=len(d['relations']['reviewed_direct_access']['access']),raw_relations=len(d['relations']['raw_typed']),files={x.name:sha(x) for x in t.iterdir()}))
  print('ok',sid,len(rooms),len(cand),flush=True)
 total=collections.Counter()
 for v in stats:
  for k,z in v.items():
   if isinstance(z,int):total[k]+=z
 write(out/'manifest.json',dict(schema='mediplan.integrated_annotations.v1',samples=stats,totals=dict(total),source_unchanged=all(sha(root/f)==v for f,v in freeze.items()),classification_gate_tests='PASS',metric_scale_valid=0,real_envelope_valid=0,new_verified_truth=0))
 write(out/'source-freeze.json',freeze);print('TOTAL',dict(total),flush=True)
if __name__=='__main__':main()

