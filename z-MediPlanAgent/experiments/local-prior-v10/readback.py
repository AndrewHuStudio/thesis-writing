"""Independent exact cell/actual graph and physical geometry readback, phone graphics."""
from pathlib import Path
import json,sys,itertools,math
from collections import deque,Counter
from shapely import box,Polygon,Point,union_all
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
import unified as U
from layout_engine.openings import common
from layout_engine.boundaries import enclosure
from layout_engine.traffic import OPENINGS
from layout_engine.form_intent import public_network
import networkx as nx
base=U.read(U.SRC/'result.json')['assessment']['plan'];g=U.G;c=U.C;public=set(c['hierarchy'])
def geometry(pl):
 b=pl['boxes'];occ=union_all([box(*q) for q in b.values()]);physical=enclosure(pl|dict(doors=[z|dict(kind='entry') for z in pl['doors'] if z['kind']=='interface'],pitch=7.8,courts=[]))
 expected={(e['id'],frozenset((e['a'],e['b'])),e['type']) for e in g['relations'] if e['type'] in OPENINGS and e['level']=='must'}
 actual={(e['id'],frozenset((e['a'],e['b'])),e['kind']) for e in pl['doors']};assert expected==actual;assert set(b)==set(base['boxes'])
 doors=pl['doors'];bad=[]
 for d in doors:
  if d['kind']=='interface':continue
  w=common(b[d['a']],b[d['b']])
  if not w or w[0]!=d['axis'] or abs(d['point'][w[0]]-w[1])>1e-7:bad.append(d['id'])
 assert not bad
 pnet=nx.Graph();pnet.add_nodes_from(public)
 for d in doors:
  if d['a'] in public and d['b'] in public and d['kind']=='open':pnet.add_edge(d['a'],d['b'])
 assert set(map(frozenset,pnet.edges))==set(map(frozenset,public_network(g).edges))
 z=b['arrive'];area=(z[2]-z[0])*(z[3]-z[1]);r=max(z[2]-z[0],z[3]-z[1])/min(z[2]-z[0],z[3]-z[1]);sides={}
 for k in pnet['arrive']:
  a=b[k];sides[k]=next(i for i in range(4) if abs(z[i]-a[(i+2)%4])<1e-5 and min(z[3-i%2],a[3-i%2])-max(z[1-i%2],a[1-i%2])>0)
 widths={k:round(min(v[2]-v[0],v[3]-v[1])-.2-2*U.need(k)[1],3) for k,v in b.items() if U.need(k)}
 return dict(room_count=len(U.OLD['rooms']),space_count=len(b),door_relations=len(actual),all_required_doors_real_geometry=True,public_edges=sorted(sorted(e) for e in pnet.edges),arrival_sides=sides,arrival_area=round(area,3),arrival_aspect=round(r,3),unassigned=physical['unassigned_m2'],wall_cavities=physical['wall_cavities_m2'],axis_holes=physical['axis_holes'],gross_shell=round(occ.buffer(.16,join_style='mitre').area,3),bbox_occupancy=round(occ.area/occ.envelope.area,5),occupied=round(occ.area,3),perimeter=round(occ.length,3),overlap=round(sum(box(*q).area for q in b.values())-occ.area,6),public_open_widths=[x['width'] for x in doors if x['kind']=='open'],nominal_protected_core=widths,back_areas={k:round(box(*b[k]).area,3) for k in ['staffN','wasteS','logS']},gaps=physical['voids'])
def certificate(v,categories):
 L=v['lines'];I=v['indices'];b=v['boxes'];boxes={k:box(*q) for k,q in b.items()};owners={};outside=set();area=Counter()
 for k,inds in I.items():assert all(abs(L[j%2][i]/10-b[k][j])<1e-6 for j,i in enumerate(inds))
 for i,j,k in categories:
  x,u=L[0][i:i+2];y,w=L[1][j:j+2];assert u>x and w>y;z=box(x/10,y/10,u/10,w/10);hits=[a for a,q in boxes.items() if q.covers(z.representative_point())]
  assert all(q.intersection(z).area<1e-7 or abs(q.intersection(z).area-z.area)<1e-5 for q in boxes.values())
  if k=='inside':assert len(hits)==1;owners[i,j]=hits[0];area[hits[0]]+=z.area
  else:assert not hits;outside.add((i,j))
 assert set(area)==set(boxes)
 for k,z in boxes.items():assert abs(area[k]-z.area)<1e-5
 nx,ny=len(L[0])-1,len(L[1])-1;seen={x for x in outside if x[0] in (0,nx-1) or x[1] in (0,ny-1)};todo=deque(seen)
 while todo:
  i,j=todo.popleft()
  for z in [(i-1,j),(i+1,j),(i,j-1),(i,j+1)]:
   if z in outside and z not in seen:seen.add(z);todo.append(z)
 assert seen==outside;occ=union_all(list(boxes.values()));assert occ.buffer(.16,join_style='mitre').area<=v['shell_upper']+1e-6
 return dict(indoor_positive=len(owners),outdoor_positive=len(outside),outdoor_reachable=len(seen),unowned_inside=0,overlap_cells=0,exact_shell_upper=v['shell_upper'],actual_shell=round(occ.buffer(.16,join_style='mitre').area,4),distinct_actual_rooms=len(area))
full=U.read(P/'continuation_full_pool.json');results=[];items=[('V9 三向中心厅初始',base,geometry(base),None)]
dynamic=U.read(P/'dynamic_seed42.json');a=U.read(P/'pool_audit42.json');v=dynamic['solutions_geometry'][a['all'][0]['index']];pl=dict(boxes=v['boxes'],doors=v['doors'],courts=[],reference_pitch=7.8);m=geometry(pl);m['certificate']=certificate(v,v['categories']);items.append(('V10 动态全层：剩余13.75㎡',pl,m,None))
for r in full:
 src=U.read(P/(r['name']+'.json'));rows=[]
 for q in r['zero']:
  v=src['solutions_geometry'][q['index']];pl=dict(boxes=v['boxes'],doors=v['doors'],courts=[],reference_pitch=7.8);m=geometry(pl);m['certificate']=certificate(v,src['categories']);assert m['unassigned']==0 and not m['wall_cavities'] and not m['axis_holes'];assert m['overlap']==0 and 1450<=m['gross_shell']<=2550;assert all(w>=2.4 for w in m['public_open_widths']);assert all(m['nominal_protected_core'][k]>=U.need(k)[0]-1e-7 for k in m['nominal_protected_core']);m['index']=q['index'];m['objective']=q['objective'];rows.append((m,pl))
 best=min(rows,key=lambda z:z[0]['objective']);results.append(dict(run=r['name'],unique=r['unique'],zero_count=len(rows),all=[q[0] for q in rows],representative=best[0]));items.append((r['name']+' 实际零凹隙，未验收柱',best[1],best[0],None))
# Add any actual full structural acceptance only if verified.
f=P/'all_zero_structure_corrected.json'
if f.exists():
 r=U.read(f)
 if 'accepted' in r:
  z=r['accepted'];q=next(x['review'] for x in r['records'] if x['run']==z['run'] and x['index']==z['index']);pl=q['plan'];m=geometry(pl);m['actual_core_widths']=q['core_widths'];items.append(('真实结构与净宽全部验收',pl,m,q))
U.write('geometry_readback.json',dict(baseline=items[0][2],dynamic=items[1][2],continuations=results,complete_structure=items[-1][3] is not None))
font='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(font,26);sm=ImageFont.truetype(font,15);txt=ImageFont.truetype(font,19);site=Polygon(U.OLD['layout_site']['buildable_areas'][0]['polygon']['exterior']);bounds=site.bounds
colors=['#d9e7eb','#e7e1cc','#dce9d3','#e9ddec','#decfc6','#d3e1dc','#d6ddf0','#e9d6d9','#e3dfd0','#d9e1d3'];groups=sorted({z['group'] for z in g['nodes'].values()});palette={k:colors[i%len(colors)] for i,k in enumerate(groups)}
def draw(d,entry,x0,y0,w,h):
 label,pl,m,q=entry;d.text((x0+18,y0+8),label,font=title,fill='#222');d.text((x0+18,y0+47),f"46房/60空间｜真实壳{m['gross_shell']:.2f}㎡｜残余{m['unassigned']:.2f}㎡｜厅宽深{m['arrival_aspect']:.2f}",font=txt,fill='#555')
 d.text((x0+18,y0+76),'实际结构/净宽完整验收' if q else '真实空间分区与开口；柱网未验收，不是交付图',font=txt,fill='#285a43' if q else '#a13030')
 s=min((w-60)/(bounds[2]-bounds[0]),(h-135)/(bounds[3]-bounds[1]));tx=lambda x,y:(x0+30+(x-bounds[0])*s,y0+h-22-(y-bounds[1])*s)
 d.line([tx(*v) for v in site.exterior.coords],fill='#777',width=2)
 for k,r in pl['boxes'].items():
  a,b=tx(r[0],r[3]);u,v=tx(r[2],r[1]);z=g['nodes'][k];color='#bbd7e2' if k in public else '#e7e7e7' if z.get('transit') else palette[z['group']];d.rectangle((a,b,u,v),fill=color,outline='#555',width=2)
  if u-a>19 and v-b>13:d.text(((a+u)/2,(b+v)/2),k,font=sm,anchor='mm',fill='#222')
 for z in m['gaps']:
  pts=[tx(*x) for x in z['outline']];d.line(pts+[pts[0]],fill='#b62929',width=4)
 for z in pl['doors']:
  x,y=z['point'];ww=z['width']/2;points=[tx(x,y-ww),tx(x,y+ww)] if z['axis']==0 else [tx(x-ww,y),tx(x+ww,y)];d.line(points,fill='#fff',width=5);d.line(points,fill='#286f94' if z['kind']=='open' else '#a45f4b',width=3)
 for x,y in pl.get('columns',[]):
  a,b=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,b,u,v),fill='#333')
for i,z in enumerate(items):
 im=Image.new('RGB',(1350,1100),'white');draw(ImageDraw.Draw(im),z,0,0,1350,1100);im.save(P/f'stage{i}_actual.png')
im=Image.new('RGB',(2400,((len(items)+1)//2)*950),'white');d=ImageDraw.Draw(im)
for i,z in enumerate(items):draw(d,z,i%2*1200,i//2*950,1200,950)
im.save(P/'center_comparison.png')
for label,_,m,q in items:print(label,m['gross_shell'],m['unassigned'],m['arrival_area'],m['arrival_aspect'],m['back_areas'],m['bbox_occupancy'],m.get('certificate'),flush=True)
