"""Independent concept fidelity, real geometry and phone-readable comparisons."""
from pathlib import Path
import sys,json,math,itertools
from collections import Counter
from PIL import Image,ImageDraw,ImageFont
from shapely import box,Polygon,union_all
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
import concepts as C
from layout_engine.boundaries import enclosure
from layout_engine.validation import measure
from layout_engine.floor_concept import failures
from layout_engine.openings import common
from layout_engine.traffic import OPENINGS
import networkx as nx
read=C.read
public=C.PUBLIC
def metrics(pl,d,err,stage,n):
 b=pl['boxes'];occ=union_all([box(*z) for z in b.values()]);g=d['graph'];e=enclosure(pl|dict(doors=[],pitch=pl.get('reference_pitch',7.8))) if 'columns' not in pl else enclosure(pl)
 # Assessment uses original actual envelope with interface doors converted to entries; preserve independently below.
 expected={(x['id'],frozenset((x['a'],x['b'])),x['type']) for x in g['relations'] if x['type'] in OPENINGS and x['level']=='must'}
 actual={(x['id'],frozenset((x['a'],x['b'])),x['kind']) for x in pl.get('doors',[])}
 desired=C.actual_concept(n,d,pl) if pl.get('doors') else {}
 widths=[dict(k=k,wall_clear_short=round(min(z[2]-z[0],z[3]-z[1])-.2,3)) for k,z in b.items() if k in public]
 court_declared=bool(d['concept'].get('court'))
 return dict(stage=stage,name=n,valid=False,room_count=len(set(C.P0['rooms'])&set(b)),space_count=len(b),occupied_m2=round(occ.area,3),shell_m2=round(occ.buffer(.16,join_style='mitre').area,3),bbox_occupancy=round(occ.area/occ.envelope.area,4),true_overlap=round(sum(box(*z).area for z in b.values())-occ.area,6),graph_pairs_expected=len(expected),actual_door_pairs=len(actual),missing_door_relations=len(expected-actual),extra_door_relations=len(actual-expected),public_width_nominal=widths,actual_concept=desired,declared_court=court_declared,actual_court_count=len(pl.get('courts',[])),real_court_m2=[q['area'] for q in pl.get('courts',[])],errors=err,structure_generated='columns' in pl)
# Stage2 or revised center Stage3, choose largest fidelity evidence and lower actual residual among room-level candidates, not performance cherry-pick.
picked={}
for name in ('module','street','central','court'):
 candidates=[]
 f=P/'assembly'/name/'result.json';r=read(f);d=read(P/'assembly'/name/'contract.json')['compiled']
 for ev in r['events']:
  if 'position' not in ev or not ev['position'].get('boxes'):continue
  a=ev.get('assessment',{});pl=a.get('plan')
  if not pl:continue
  met=metrics(pl,d,a.get('errors',[]),'shared local assembly',name);met['assessment_unassigned_m2']=a.get('enclosure',{}).get('unassigned_m2');met['turn']=ev.get('turn');met['coordinate_status']=ev['position']['status'];met['source']=str(f.relative_to(P));candidates.append((pl,d,met))
 f=P/'objective_corrected'/name/'result.json'
 if f.exists():
  r=read(f);a=r.get('assessment',{});pl=a.get('plan');d=read(f.parent/'contract.json')['compiled']
  if pl:
   met=metrics(pl,d,a.get('errors',[]),'whole-floor objective / central revised' if name=='central' else 'whole-floor objective',name);met['assessment_unassigned_m2']=a.get('enclosure',{}).get('unassigned_m2');met['source']=str(f.relative_to(P));met['coordinate_status']=r['position']['status'];candidates.append((pl,d,met))
 if candidates:
  # Favor actual concept fidelity (public graph, no unexpected court) then minimal true residual; retain every alternative metrics.
  rank=lambda v:(len(v[2]['actual_concept'].get('form_errors',[])),v[2]['assessment_unassigned_m2'] if v[2]['assessment_unassigned_m2'] is not None else 1e9,len(v[2]['errors']))
  pl,d,m=min(candidates,key=rank);picked[name]=(pl,d,m);C.write(P/f'{name}_all_candidates_readback.json',[x[2] for x in candidates])
base=C.BASE['plan'];d=dict(graph=C.O['graph'],concept=C.O['concept']);meta=metrics(base,d,[],'archived legitimate generated module baseline','baseline');q=measure(C.P0,C.O,base);assert not q['errors'];meta['valid']=True;meta['assessment_unassigned_m2']=q['enclosure']['unassigned_m2']
entries=[('旧模块已验收基准',base,d,meta)]
for k,l in [('street','A 医疗街连续公共骨架'),('central','B 中心厅三向分流'),('court','C 明确预留庭院 / 公共环廊'),('module','纯模块同预算重新求解')]:
 if k in picked:pl,z,m=picked[k];entries.append((l,pl,z,m))
fontpath='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(fontpath,27);small=ImageFont.truetype(fontpath,15);normal=ImageFont.truetype(fontpath,20)
site=Polygon(C.P0['layout_site']['buildable_areas'][0]['polygon']['exterior']);bounds=site.bounds;colors=['#e1e9d6','#dae4eb','#f4e3c6','#e6d8ee','#e2d8cf','#d7e4df','#e4dccb','#d9dfed','#eddcd9','#dadfd4','#e7dfce']
def panel(d,titlel,pl,cd,m,x0,y0,w,h):
 d.text((x0+15,y0+6),titlel,fill='#222',font=title)
 suffix='已验收基准' if m['valid'] else '真实房间级候选，未通过完整验收'
 d.text((x0+15,y0+42),f"{suffix}｜{m['room_count']}房/{m['space_count']}空间，建筑壳{m['shell_m2']:.1f}㎡",font=normal,fill='#555' if m['valid'] else '#a33131')
 s=min((w-60)/(bounds[2]-bounds[0]),(h-125)/(bounds[3]-bounds[1]))
 tx=lambda x,y:(x0+30+(x-bounds[0])*s,y0+h-30-(y-bounds[1])*s)
 d.line([tx(*v) for v in site.exterior.coords],fill='#888',width=2)
 gg=cd['graph'];groups=sorted({v['group'] for v in gg['nodes'].values()});palette={g:colors[i%len(colors)] for i,g in enumerate(groups)}
 b=pl['boxes']
 for k,r in b.items():
  a,c=tx(r[0],r[3]);u,v=tx(r[2],r[1]);node=gg['nodes'][k];color='#cce0e7' if k in public else '#ededed' if node.get('transit') else palette[node['group']]
  d.rectangle((a,c,u,v),fill=color,outline='#555',width=2)
  if u-a>20 and v-c>12:d.text(((a+u)/2,(c+v)/2),k,fill='#222',font=small,anchor='mm')
 for c in pl.get('courts',[]):
  pts=[tx(*v) for v in c['outline']];color='#36845e' if m['declared_court'] else '#b73838';d.line(pts,fill=color,width=4)
  z=Polygon(c['outline']).representative_point();d.text(tx(z.x,z.y),'预留庭院' if m['declared_court'] else '非预定空域',fill=color,font=small,anchor='mm')
 for z in pl.get('doors',[]):
  x,y=z['point'];half=z['width']/2;pts=[tx(x,y-half),tx(x,y+half)] if z['axis']==0 else [tx(x-half,y),tx(x+half,y)]
  d.line(pts,fill='#fff',width=4);d.line(pts,fill='#2a6f95' if z['a'] in public and z['b'] in public else '#9c6250',width=2)
 for x,y in pl.get('columns',[]):
  a,c=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,c,u,v),fill='#333')
 if m['actual_concept'].get('actual_public_edges'):
  txt=f"公共边{len(m['actual_concept']['actual_public_edges'])}，环秩{m['actual_concept']['cycles']}，厅长宽比{m['actual_concept']['arrival_aspect']}"
  d.text((x0+15,y0+h-25),txt,fill='#555',font=normal)
for titlel,pl,cd,m in entries:
 im=Image.new('RGB',(1400,1050),'white');dr=ImageDraw.Draw(im);panel(dr,titlel,pl,cd,m,0,0,1400,1050);im.save(P/(m['name']+'_actual.png'))
im=Image.new('RGB',(2200,((len(entries)+1)//2)*900),'white');dr=ImageDraw.Draw(im)
for idx,(titlel,pl,cd,m) in enumerate(entries):panel(dr,titlel,pl,cd,m,(idx%2)*1100,(idx//2)*900,1100,900)
im.save(P/'concept_comparison.png')
C.write(P/'readback.json',dict(baseline=meta,representative={k:v[2] for k,v in picked.items()},limits='candidate geometry and actual door generation; absence of columns or assessment error means not complete accepted. original baseline independently measured valid.'))
for k,(_,_,m) in picked.items():print(k,m['room_count'],m['space_count'],m['shell_m2'],m['assessment_unassigned_m2'],m['actual_concept'].get('arrival_aspect'),m['actual_concept'].get('cycles'),m['actual_concept'].get('arrival_actual_sides'),m['actual_concept'].get('form_errors'),m['errors'],m['real_court_m2'],m['missing_door_relations'])
