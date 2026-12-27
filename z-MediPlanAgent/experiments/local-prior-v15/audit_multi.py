"""Independent actual room-level large geometry, supports, gates, role transit and visual readback."""
from macro import *
import macro as M
from PIL import Image,ImageDraw,ImageFont
from collections import Counter
def actual(row,data):
 global O;O=tuple(data.get('origin',(5.,5.)));M.O=O;public={tuple(z) for z in data['public_cells']};tags={tuple(z[:2]):z[2] for z in data['tags']};court={tuple(z) for z in data['court_cells']};service={tuple(z) for z in row.get('service_cells') or []}
 chosen=row['choices'];rooms={};program={};roles={};contacts=[];units={};specmap={};errors=[]
 sched={(r['group'],r['kind']):r for r in case['schedule'] if r['group'] in DEPS};all_expected={f"{r['key']}:{i:02}" for r in case['schedule'] for i in range(1,r['count']+1)}
 def add(k,b,group,kind,role,spec=None):
  assert k not in rooms;rooms[k]=[round(z,6) for z in b];roles[k]=dict(group=group,kind=kind,role=role)
  if spec:program[k]=spec
 def name(u,k,v):
  if '/' in u:
   g,kind=u.split('/');a,b=k.split(':') if ':' in k else (k,'1')
   if a in ('p1','staff','p2'):return u+'/'+a,None
   r=sched[g,a];return f"{r['key']}:{int(b):02}",r
  if k in ('service_hub','service_hub_alt'):return u+'/'+k,None
  a,b=k.split(':');r=next(z for z in case['schedule'] if z['key']==a);return f'{a}:{int(b):02}',r
 for z in sorted(public):add(f'pub:{z[0]}:{z[1]}',geomcell(z),'public',tags[z],'public')
 for z in sorted(service):add(f'back:{z[0]}:{z[1]}',geomcell(z),'back','corridor','back')
 for u,z in chosen.items():
  v=z['variant'];rs=room_rect(v,z['x'],z['y']);mapping={}
  for k,b in rs.items():
   id,r=name(u,k,v);mapping[k]=id;kind=r['kind'] if r else 'corridor';group=r['group'] if r else u.split('/')[0];role='back' if u.endswith('/S') and k==v['hub'] else 'public' if k==v['hub'] or k=='service_hub_alt' else 'room'
   add(id,b,group,kind,role,r)
  hub=mapping[v['hub']];units[u]=dict(hub=hub,room_ids=list(mapping.values()),macro_cells=z['occ'],variant=v['id'])
  for r in v['contacts']:
   a=mapping[r['a']]; b=mapping[r['b']];typ=roles[a]['kind'];role='staff/logistics/waste' if u.endswith('/S') else 'staff' if typ in ('pharmacy','pharmacy_counter','registration') else 'patient/staff';contacts.append(dict(a=a,b=b,kind='open' if r['a']=='service_hub_alt' else 'door',width=2.4 if r['a']=='service_hub_alt' else 1.1,role=role))
  port=tuple(z['port']);target=f'back:{port[0]}:{port[1]}' if u.endswith('/S') else f'pub:{port[0]}:{port[1]}'
  if target not in rooms:errors.append('missing actual service port '+u)
  else:contacts.append(dict(a=hub,b=target,kind='open',width=2.4,role='staff/logistics/waste' if u.endswith('/S') else 'patient/staff'))
 # Actual public/backs adjoining cells are explicit real open interfaces, not room-level guessed links.
 for prefix,ss,role in [('pub',public,'patient/staff'),('back',service,'staff/logistics/waste')]:
  for a in sorted(ss):
   for b in neighbors(a):
    if b in ss and a<b:contacts.append(dict(a=f'{prefix}:{a[0]}:{a[1]}',b=f'{prefix}:{b[0]}:{b[1]}',kind='open',width=2.4,role=role))
 # Controlled shared access for staff to patient clinical system; one distinct staff transition, not claimed separated clinical routes.
 cross=[(a,b) for a in service for b in neighbors(a) if b in public]
 if cross:
  a,b=min(cross);contacts.append(dict(a=f'back:{a[0]}:{a[1]}',b=f'pub:{b[0]}:{b[1]}',kind='door',width=1.1,role='staff'))
 elif service:errors.append('no controlled staff-to-clinical link')
 if set(program)!=all_expected:errors.append('task inventory mismatch')
 # Actual structural grid on fixed 7.8 lattice. Columns at occupied reference intersections, no moved positions.
 occupied=union_all([box(*b) for b in rooms.values()]);cols=[]
 for x,y in itertools.product(range(0,NX+1,2),range(0,NY+1,2)):
  a,b=round(O[0]+Q*x,6),round(O[1]+Q*y,6)
  if occupied.covers(Point(a,b)):cols.append([a,b])
 postpoly=union_all([box(x-.18,y-.18,x+.18,y+.18) for x,y in cols]);colhits=[]
 for k,b in rooms.items():
  if roles[k]['role'] in ('public','back') and (k.startswith(('pub:','back:'))):continue
  if any(box(*b).contains(Point(*p)) for p in cols):colhits.append(k)
 if colhits:errors.append('free private column '+str(colhits))
 # Actual opening centre is on shared wall and separated from every column; no arbitrary line between rooms.
 doors=[]
 for i,r in enumerate(contacts):
  a,b=r['a'],r['b'];wall=common(rooms[a],rooms[b]);width=r['width']
  if not wall:errors.append('missing shared wall '+a+' '+b);continue
  j,c,lo,hi=wall;space=(width/2+.24);cand=[lo+space+(hi-lo-2*space)*q/20 for q in range(21)] if hi-lo>=2*space-1e-7 else []
  good=[t for t in cand if all(abs(p[j]-c)>=.65-1e-7 or abs(p[1-j]-t)>=width/2+.26-1e-7 for p in cols)]
  if not good:errors.append('door/column or shared frontage '+a+' '+b);continue
  t=min(good,key=lambda q:abs(q-(lo+hi)/2));pt=[c,t] if j==0 else [t,c];doors.append(r|dict(id=f'd{i:04}',axis=j,point=pt))
 # Explicit pharmacy-counter task relationship is actual shared wall; no assumption this is human passage.
 pharm=next(k for k,r in program.items() if r['kind']=='pharmacy');counter=[k for k,r in program.items() if r['kind']=='pharmacy_counter' and r['group']=='综合服务'][0]
 hard=common(rooms[pharm],rooms[counter])
 if not hard:errors.append('explicit pharmacy-counter adjacency absent')
 # Actual exposed cell access and independent approach geometry. Path over exterior cells only.
 cellss={tuple(x) for z in chosen.values() for x in z['occ']}|public|service;free=GRID-cellss-court
 exterior=free-bfs_exterior(cellss,court)
 gate_map={};used_gate=set()
 for anchor in raw['project']['layout_site']['entrance_anchors']:
  role=anchor['role'];source=public if role=='patient' else service;prefix='pub' if role=='patient' else 'back';ap=anchor['point'];opts=[]
  for c in source:
   for q in neighbors(c):
    if q in cellss or q in court:continue
    if q in GRID and q not in exterior:continue
    b=geomcell(c);a=geomcell(q);wall=common(b,a)
    if not wall:continue
    j,v,lo,hi=wall;width=2.4;space=width/2+.24
    if hi-lo<2*space-1e-7:continue
    t=(lo+hi)/2;pt=[v,t] if j==0 else [t,v]
    if any(abs(z[j]-v)<.65 and abs(z[1-j]-t)<width/2+.26 for z in cols):continue
    if (c,q) in used_gate:continue
    opts.append((math.dist(pt,ap),c,q,pt,j))
  if not opts:errors.append('no gate '+anchor['id']);continue
  ok=None
  for _,c,q,pt,j in sorted(opts):
   if q not in GRID: # direct outer approach with bounding line if unobstructed
    path=[ap,pt]
    if LineString(path).relate_pattern(occupied,'T********'):continue
   else:
    # Exterior graph only; nearest boundary sample visible from exact road anchor.
    bounds=[z for z in exterior if (z[0] in (0,NX-1) or z[1] in (0,NY-1))]
    starts=[]
    for z in bounds:
     bb=geomcell(z);mid=((bb[0]+bb[2])/2,(bb[1]+bb[3])/2)
     if not LineString([ap,mid]).relate_pattern(occupied,'T********'):starts.append(z)
    todo=deque(sorted(starts,key=lambda z:math.dist(ap,[(geomcell(z)[0]+geomcell(z)[2])/2,(geomcell(z)[1]+geomcell(z)[3])/2])));prev={z:None for z in todo}
    while todo and q not in prev:
     z=todo.popleft()
     for n in neighbors(z):
      if n in exterior and n not in prev:prev[n]=z;todo.append(n)
    if q not in prev:continue
    seq=[];n=q
    while n is not None:seq.append(n);n=prev[n]
    path=[ap]+[[(geomcell(z)[0]+geomcell(z)[2])/2,(geomcell(z)[1]+geomcell(z)[3])/2] for z in seq[::-1]]+[pt]
    if LineString(path).relate_pattern(occupied,'T********'):continue
   ok=(c,q,pt,j,path);break
  if ok is None:errors.append('unverified external approach '+anchor['id']);continue
  c,q,pt,j,path=ok;used_gate.add((c,q));a=f'{prefix}:{c[0]}:{c[1]}';gate_map[anchor['id']]=a;doors.append(dict(a=a,b='@'+anchor['id'],kind='interface',axis=j,point=pt,width=2.4,role=role,path=path,id='gate/'+anchor['id']))
 # Patient & staff/service graph reachability uses only actual door edges and no exterior/court traversal.
 nets={role:nx.Graph() for role in ('patient','staff','logistics','waste')}
 for r in doors:
  for role,net in nets.items():
   if role in r['role'].split('/'):net.add_edge(r['a'],r['b'])
 access={}
 for role,anchor in [('patient','main'),('staff','staff'),('logistics','in'),('waste','out')]:
  net=nets[role];gate='@'+anchor;reachable=nx.node_connected_component(net,gate) if gate in net else set()
  expected={k for k,r in program.items() if (role=='patient' and r['kind'] in ('consultation','hall','triage','treatment','examination','toilet','vertical_core','imaging','laboratory')) or (role=='staff') or (role=='logistics' and r['kind'] in ('sterile_supply','storage')) or (role=='waste' and r['kind']=='waste_handling')}
  if role=='patient':expected.update(u['hub'] for k,u in units.items() if k in ('MAIN','H1','H2'))
  access[role]=dict(expected=len(expected),reached=len(expected&reachable),missing=sorted(expected-reachable))
  if expected-reachable:errors.append('role reachability '+role)
 # Dedicated ENT entry must reach actual department through patient graph.
 side=nets['patient'];ent={k for k,r in program.items() if '耳鼻喉' in r['group'] and r['kind']=='consultation'}
 if '@side' not in side or not ent<=nx.node_connected_component(side,'@side'):errors.append('dedicated side reachability')
 # Physical court and actual two distinct indoor alternatives over public cell portals.
 courtgeom=union_all([box(*geomcell(c)) for c in court]);ring=None
 if court:
  ringcells={z for z in public if any(q in court for q in neighbors(z))}
  # include actual ring corner cells, select opposing sides of protected court.
  bounds=rectcells(court);cx,cy,ux,uy=bounds;ringcells=public&cells(cx-1,cy-1,ux-cx+2,uy-cy+2)
  a=(cx-1,(cy+uy-1)//2);b=(ux,(cy+uy-1)//2);g=nx.Graph()
  for r in doors:
   if r['kind']!='open' or not(r['a'].startswith('pub:') and r['b'].startswith('pub:')):continue
   z=tuple(map(int,r['a'].split(':')[1:]));q=tuple(map(int,r['b'].split(':')[1:]))
   if z in ringcells and q in ringcells:g.add_edge(z,q)
  paths=list(nx.edge_disjoint_paths(g,a,b)) if a in g and b in g and nx.has_path(g,a,b) else []
  def center(c):b=geomcell(c);return ((b[0]+b[2])/2,(b[1]+b[3])/2)
  indoor=union_all([box(*geomcell(c)) for c in ringcells]);curves=[LineString([center(k) for k in p]) for p in paths]
  valid=len(paths)>=2 and all(indoor.covers(z) and not z.intersects(courtgeom) for z in curves) and curves[0].intersection(curves[1]).length<1e-7
  ring=dict(valid=valid,paths=paths,protected_bounds=list(courtgeom.bounds),actual_court_area=courtgeom.area)
  if not valid:errors.append('no two actual courtyard bypass paths')
 # Exact clear room areas and support-aware continuous straight strips, including double-side seat band.
 width={};areas={};badarea=[]
 for k,b in rooms.items():
  z=box(*b).buffer(-.1,join_style='mitre');net=z.difference(postpoly).area;areas[k]=net
  if k in program:
   r=program[k]
   if net<r['min_area']-.001 or net>r['max_area']+.001 or min(b[2]-b[0],b[3]-b[1])-.2<r['mindim']-.001:badarea.append(k)
  role=roles[k]['role'];kind=roles[k]['kind']
  if role not in ('public','back') and kind!='hall':continue
  req=2.4 if role=='back' else 3.;seat=.6 if kind=='hall' else 0
  j=0 if b[2]-b[0]>=b[3]-b[1] else 1;t=1-j;lo=b[t]+.1+seat;hi=b[t+2]-.1-seat;blocks=[]
  for p in cols:
   if p[j]+.18>b[j]+.1 and p[j]-.18<b[j+2]-.1:
    a=max(lo,p[t]-.18);v=min(hi,p[t]+.18)
    if v>a:blocks.append((a,v))
  q=lo;best=0
  for a,v in sorted(blocks):best=max(best,a-q);q=max(q,v)
  best=max(best,hi-q);width[k]=dict(required=req,clear=round(best,4),pass_=best>=req-1e-7)
 if badarea:errors.append('area/mindim '+str(badarea))
 badwidth=[k for k,z in width.items() if not z['pass_']]
 if badwidth:errors.append('net strip '+str(badwidth))
 actual_court=[dict(outline=[list(z) for z in courtgeom.exterior.coords])] if court and courtgeom.geom_type=='Polygon' else []
 plan=dict(boxes=rooms,doors=doors,columns=cols,roles=roles,units=units,courts=actual_court,pitch=7.8)
 env=enclosure(plan|dict(doors=[r|dict(kind='entry') for r in doors if r['kind']=='interface']))
 gross=env['shell_m2'];overlap=sum(box(*b).area for b in rooms.values())-occupied.area
 if overlap>.001:errors.append('overlap')
 if not SITE.covers(occupied.buffer(.16,join_style='mitre')):errors.append('setback')
 if env['axis_holes'] or env['unassigned_m2'] or env['wall_cavities_m2']:errors.append('unplanned exterior recess/cavity')
 if gross>7208.17:errors.append('actual shell cap')
 return dict(plan=plan,strict=not errors,errors=errors,program_count=len(program),expected_count=len(all_expected),total_spaces=len(rooms),gross=gross,axis_area=occupied.area,overlap=overlap,doors=len(doors),columns=len(cols),actual_support='fixed regular 7.8m grid, all private room points on real wall; open public junction columns explicitly allowed, not structural engineering certification',area_failed=badarea,width_failed=badwidth,widths=width,access=access,entry_count=len(gate_map),hard_pharmacy_adjacency=bool(hard),ring=ring,enclosure={k:env[k] for k in ['unassigned_m2','axis_holes','wall_cavities_m2','voids']},protected_exterior=actual_court)
def draw(r,name):
 pl=r['plan'];im=Image.new('RGB',(1950,1900),'white');d=ImageDraw.Draw(im);f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
 d.text((40,20),name+'｜实际193任务空间整层结构先验',font=f(38),fill='#292929');d.text((40,78),f"{r['program_count']}/193任务房｜{r['total_spaces']}含公共/后勤实际空间｜实际壳{r['gross']:.1f}㎡｜{r['columns']}柱",font=f(25),fill='#555')
 d.text((40,120),'独立研究级全部通过' if r['strict'] else f"未完整通过｜{len(r['errors'])}类失败｜非设计凹隙{r['enclosure']['unassigned_m2']:.1f}㎡",font=f(26),fill='#285a43' if r['strict'] else '#a13030')
 s=11.5;tx=lambda x,y:(70+x*s,1810-y*s);site=[(5,5),(150,5),(150,141),(5,141),(5,5)];d.line([tx(*z) for z in site],fill='#777',width=2)
 colors=['#d9e1e2','#e5dfd6','#e1e3da','#e2dce5','#ddd7cc','#d7e3df','#dbe1ea','#e8dadd','#e3e1d4','#dce0e1'];pal={g:colors[i%len(colors)] for i,g in enumerate(sorted({v['group'] for v in pl['roles'].values()}))}
 for k,b in pl['boxes'].items():
  a,v=tx(b[0],b[3]);u,w=tx(b[2],b[1]);r0=pl['roles'][k];color='#d4e2e5' if k.startswith('pub:') else '#e5e5e5' if k.startswith('back:') else pal[r0['group']]
  d.rectangle((a,v,u,w),fill=color,outline='#666',width=1)
  if not k.startswith(('pub:','back:')) and u-a>30 and w-v>15:d.text(((a+u)/2,(v+w)/2),k.split('/')[-1],font=f(12),fill='#222',anchor='mm')
 for c in pl['courts']:
  pts=[tx(*x) for x in c['outline']];d.polygon(pts,fill='#f9f9f4',outline='#5d8c70',width=3)
  p=Polygon(c['outline']).centroid;d.text(tx(p.x,p.y),'保护庭院',font=f(25),fill='#5d8c70',anchor='mm')
 for r0 in r['enclosure']['voids']:
  pts=[tx(*x) for x in r0['outline']];d.line(pts+[pts[0]],fill='#b52b2b',width=3)
 for z in pl['doors']:
  x,y=z['point'];w=z['width']/2;pts=[tx(x,y-w),tx(x,y+w)] if z['axis']==0 else [tx(x-w,y),tx(x+w,y)];d.line(pts,fill='#fff',width=4);d.line(pts,fill='#557d87' if z['kind']=='open' else '#ad6354',width=2)
 for x,y in pl['columns']:
  a,b=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,b,u,v),fill='#333')
 d.text((60,1840),'灰淡色为实际空间；蓝灰公共通行；黑实际柱；红实测凹隙；不是施工图。',font=f(24),fill='#555');im.save(P/(name+'.png'))
def main():
 records={}
 for p in sorted(P.glob('macro_*.json'))+sorted(P.glob('decompose_*.json'))+sorted(P.glob('reserved_*.json'))+sorted(P.glob('jointpath_*.json'))+sorted(P.glob('connected_*.json'))+sorted(P.glob('compactpath_*.json')):
  x=read(p)
  for i,row in enumerate(x.get('attempts',[])+x.get('geometry_candidates',[])):
   if not row.get('choices'):continue
   name=p.stem+f'_attempt{i}'
   try:r=actual(row,x);records[name]=r;draw(r,name);print('AUDIT',name,r['program_count'],r['gross'],r['strict'],r['errors'],flush=True)
   except Exception as exc:records[name]=dict(exception=str(exc));print('AUDIT ERROR',name,str(exc),flush=True)
 write(P/'actual_audit.json',records)
if __name__=='__main__':main()



