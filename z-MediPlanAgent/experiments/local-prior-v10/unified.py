"""Medium unified shared-cell solver, with domain-local face choices and whole-floor actual dimensions."""
from pathlib import Path
import sys,json,math,copy,itertools,time
from collections import defaultdict,deque,Counter
from unittest.mock import patch
from shapely.geometry import box,Polygon,Point
from shapely import union_all
from ortools.sat.python import cp_model as cp
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure,fingerprint
from layout_engine.site import domain
from layout_engine.parcel import Parcel
from layout_engine.traffic import OPENINGS
from layout_engine.openings import common
from layout_engine.boundaries import enclosure
from layout_engine.floor_concept import failures,structural_limits
from layout_engine.form_intent import public_network
from layout_engine.concept_grid import review_with_grid
from layout_engine.programme_area import effective
from layout_engine.layer_patch import schedule
import layout_engine.floor_check as FC
import layout_engine.post_grid as PG
from layout_engine.packing import Conflict
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
P9=P.parent/'local-prior-v9';SRC=P9/'objective_corrected/central'
contract=read(SRC/'contract.json');D=contract['compiled'];old=read(SRC/'result.json');ROW=old['assessment'];REF=ROW['plan'];OLD=read(ROOT/'workspace/acceptance/06-1223/medium/input.json')['project'];G=D['graph'];C=D['concept'];SIZES=D['sizes'];EFFECTIVE=effective(OLD,D['area_policy']);INTENT=dict(version=G['version'],graph=G,sizes=SIZES,concept=C,internal=D['internal'],area_policy=D['area_policy'])
assert len(OLD['rooms'])==46 and len(REF['boxes'])==60;assert not REF.get('courts');assert len(list(public_network(G).neighbors('arrive')))==3
SPEC=[dict(id='center_seed42',seed=42,radius_dm=28,index_radius=1,seconds=85),dict(id='center_seed43',seed=43,radius_dm=35,index_radius=2,seconds=85)]
def need(k):
 n=G['nodes'][k]
 if n.get('kind')=='waiting':return 3.,.6
 if n.get('transit'):return (2.4,0) if n['group']=='back' or k.startswith('_staff') else (3.,0)
 return None
def spec(k):
 s=SIZES[k];w=need(k)
 # Conservative total nominal clear dimensions: 0.1m walls each side plus optional seat bands. Actual posts and exact clear areas separately solved.
 return max(s['short'],w[0]+2*w[1] if w else 0),s['area'],s['cap'],s.get('aspect',2.35)
def make_mask(ref):
 raw={k:[round(v*10) for v in b] for k,b in ref['boxes'].items()};axes=[sorted({v for b in raw.values() for v in b[j::2]}) for j in (0,1)]
 pockets=[Polygon(z['outline'],z['holes']) for z in ROW['gaps']]
 # reference wall cavity is not a pre-existing designed court; it lies in the measured pocket set or is checked after solve.
 occ=union_all([box(*z) for z in ref['boxes'].values()]);goal=occ.union(union_all(pockets));assert goal.geom_type=='Polygon'
 for j in (0,1):
  axes[j]=sorted({*axes[j],*[round(v[j]*10) for p in pockets for v in p.exterior.coords]})
 cells={};owners={}
 for i,j in itertools.product(range(len(axes[0])-1),range(len(axes[1])-1)):
  a,b=axes[0][i:i+2];x,y=axes[1][j:j+2];pt=Point((a+b)/20,(x+y)/20);hits=[k for k,r in raw.items() if r[0]*.1<pt.x<r[2]*.1 and r[1]*.1<pt.y<r[3]*.1];assert len(hits)<=1
  cells[i,j]='inside' if goal.covers(pt) else 'outside'
  if hits:owners[i,j]=hits[0]
 # Exterior connectivity includes a surrounding one-cell exterior frame via any perimeter outside tile.
 outside={z for z,k in cells.items() if k=='outside'};nx,ny=len(axes[0])-1,len(axes[1])-1;seen={z for z in outside if z[0] in (0,nx-1) or z[1] in (0,ny-1)};queue=deque(seen)
 while queue:
  i,j=queue.popleft()
  for v in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
   if v in outside and v not in seen:seen.add(v);queue.append(v)
 assert seen==outside,'reference mask contains unplanned holes'
 return raw,axes,cells,owners,pockets
def AND(m,flags,label):
 q=m.new_bool_var(label);m.add_bool_and(flags).only_enforce_if(q);m.add_bool_or([z.Not() for z in flags]).only_enforce_if(q.Not());return q
def build(run):
 raw,ax,cats,owners,pockets=make_mask(REF);m=cp.CpModel();radius=run['radius_dm'];ir=run['index_radius'];active=set()
 # Domain decomposition around actual source gap interfaces: all rooms remain dimension/position variables;
 # only rooms adjacent to a measured undesigned gap or its one-hop functional/physical neighbor may change line-index combination.
 gap_keys={k for z in ROW['gaps'] for k in z['spaces']}
 active.update(gap_keys)
 for e in G['relations']:
  if e['type'] in OPENINGS and {e['a'],e['b']}&gap_keys:active.update(k for k in (e['a'],e['b']) if k in raw)
 # Include public receiving geometry and important support cluster boundaries for real whole-floor coordination.
 active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))
 L=[];wide=[];cost=[]
 for j,axis in enumerate(ax):
  rows=[];w=[]
  for i,a in enumerate(axis):
   z=m.new_int_var(a-radius,a+radius,'axis');m.add_hint(z,a);rows.append(z)
   delta=m.new_int_var(0,radius,'line_delta');m.add_abs_equality(delta,z-a);cost.append(delta)
   if i:
    # strictly positive common intervals: mask's independently proved exterior connectivity is preserved by the order.
    m.add(z>=rows[i-1]+1)
    h=m.new_int_var(1,axis[-1]-axis[0]+2*radius,'axis_span');m.add(h==z-rows[i-1]);w.append(h)
  L.append(rows);wide.append(w)
 R={};I={};RG={};spanmember={};gross=[];areas={};parcel=Parcel(domain(OLD),.18)
 for k,r in raw.items():
  idx=[ax[i%2].index(r[i]) for i in range(4)];b=[];ivs=[];ranges=[];rr=ir if k in active else 0
  for i,z in enumerate(r):
   j=i%2;lo=max(0,idx[i]-rr);hi=min(len(ax[j])-1,idx[i]+rr);v=m.new_int_var(lo,hi,k+'/face_idx');t=m.new_int_var(ax[j][lo]-radius,ax[j][hi]+radius,k+'/face');m.add_element(v,L[j],t);m.add_hint(v,idx[i]);m.add_hint(t,z);ivs.append(v);b.append(t);ranges.append((lo,hi))
  m.add(ivs[0]<ivs[2]);m.add(ivs[1]<ivs[3]);I[k]=ivs;R[k]=b;RG[k]=ranges;parcel.contain(m,b)
  short,low,cap,ratio=spec(k);dim=[m.new_int_var(1,1200,k+'/netdim') for _ in range(2)]
  for j in range(2):m.add(dim[j]==b[j+2]-b[j]-2);m.add(dim[j]>=math.ceil(10*short-1e-8))
  m.add(100*dim[0]<=round(ratio*100)*dim[1]);m.add(100*dim[1]<=round(ratio*100)*dim[0])
  area=m.new_int_var(0,1000000,k+'/netarea');m.add_multiplication_equality(area,dim);m.add(area>=math.ceil(low*100-1e-8));m.add(area<=math.floor(cap*100+1e-8));areas[k]=area
  q=m.new_int_var(0,1000000,k+'/gross');m.add_multiplication_equality(q,[dim[0]+2,dim[1]+2]);gross.append(q)
  target=SIZES[k].get('programme_target',low)
  if k=='arrive':
   # Preserve the actual central hall concept, not just a minimum: roughly current 123m2, compact and multi-directional.
   m.add(area>=10500);m.add(area<=15000);target=123
  elif need(k):target=max(target,low)
  dev=m.new_int_var(0,1000000,'area_target_deviation');m.add_abs_equality(dev,area-round(target*100));devm=m.new_int_var(0,10000,'area_dev_m2');m.add(100*devm>=dev);cost.append((7 if G['nodes'][k]['group'] in ('public','back') else 2)*devm)
  for j in range(2):
   for i in range(ranges[j][0],ranges[j+2][1]):
    if rr==0:spanmember[k,j,i]=m.new_constant(1);continue
    left=m.new_bool_var('in_lower');right=m.new_bool_var('in_upper');m.add(ivs[j]<=i).only_enforce_if(left);m.add(ivs[j]>i).only_enforce_if(left.Not());m.add(ivs[j+2]>i).only_enforce_if(right);m.add(ivs[j+2]<=i).only_enforce_if(right.Not());spanmember[k,j,i]=AND(m,[left,right],'in_span')
 # Exactly one occupied room for every positive declared inside cell. No postsolve filling.
 counts=0
 for (i,j),kind in cats.items():
  candidates=[]
  for k in R:
   a=spanmember.get((k,0,i));b=spanmember.get((k,1,j))
   if a is None or b is None:continue
   candidates.append(AND(m,[a,b],'cell_owner'));counts+=1
  m.add(sum(candidates)==int(kind=='inside'))
 # Exact orthogonal external perimeter known from immutable mask topology, axis lengths are variables.
 per=[]
 for (i,j),kind in cats.items():
  if kind!='inside':continue
  for dim,d in itertools.product((0,1),(-1,1)):
   q=(i+d,j) if dim==0 else (i,j+d)
   if cats.get(q,'outside')=='outside':per.append(wide[1-dim][(i,j)[1-dim]])
 shell=m.new_int_var(0,100000000,'shell_cm2');m.add(shell==100*sum(gross)+160*sum(per)+1024);m.add(shell<=2550*10000);m.add(shell>=1450*10000);dev=m.new_int_var(0,100000000,'shell_target');m.add_abs_equality(dev,shell-2434*10000);dm=m.new_int_var(0,10000,'shell_deviation_m2');m.add(10000*dm>=dev);cost.append(16*dm)
 # Keep actual center hall directional form; use all original public constraints, mapping unit ids to whole actual room boxes.
 from layout_engine.form_intent import constrain as form_constrain
 form_constrain(m,R,C)
 # Door contact is solved together with geometry. Fixed original actual face except neighborhood, plus public directions.
 doors={};old_doors={x['id']:x for x in REF['doors']}
 for e in G['relations']:
  if e['type'] not in OPENINGS or e['level']!='must':continue
  a,b=e['a'],e['b'];door=old_doors[e['id']];w=e.get('width',1.8 if e['type']=='open' else 1.1);margin=math.ceil(10*(w/2+.24)-1e-8);xy=[m.new_int_var(0,1300,e['id']+'/x'),m.new_int_var(0,1300,e['id']+'/y')];dirs=[]
  actual_axis=door['axis'];old_side=actual_axis if abs(door['point'][actual_axis]-REF['boxes'][a][actual_axis])<1e-5 else actual_axis+2
  allowed=[old_side] if (a not in active and b not in active) or (a=='arrive' and b in C['hierarchy']) or (a in C['hierarchy'] and b=='arrive') else range(4)
  if e['type']=='interface':allowed=['WSEN'.index(e['face'])]
  for i in allowed:
   q=m.new_bool_var('door_face');dirs.append((i,q));j=i%2;k=1-j;m.add(xy[j]==R[a][i]).only_enforce_if(q)
   m.add(xy[k]>=R[a][k]+margin).only_enforce_if(q);m.add(xy[k]<=R[a][k+2]-margin).only_enforce_if(q)
   if e['type']=='interface':
    for z,rect in R.items():
     if z==a:continue
     choices=[]
     for ex in (rect[i]>=R[a][i] if i<2 else rect[i]<=R[a][i],rect[k+2]<=xy[k]-margin,rect[k]>=xy[k]+margin):
      fl=m.new_bool_var('gate_clear');m.add(ex).only_enforce_if(fl);choices.append(fl)
     m.add_bool_or([q.Not(),*choices])
   else:
    m.add(R[a][i]==R[b][(i+2)%4]).only_enforce_if(q);m.add(xy[k]>=R[b][k]+margin).only_enforce_if(q);m.add(xy[k]<=R[b][k+2]-margin).only_enforce_if(q)
  m.add_exactly_one([q for _,q in dirs]);doors[e['id']]=(e,xy,dirs,w)
 # Exact Euclidean spacing at every potentially close opening pair, not stricter Chebyshev. 
 # For distant initial openings movement faces may change; independent actual cuts and audit check all pairs.
 doorlist=list(doors.values())
 for (a,xy,_,w),(b,uv,_,v) in itertools.combinations(doorlist,2):
  if not ({a['a'],a['b']}&{b['a'],b['b']}) and math.dist(old_doors[a['id']]['point'],old_doors[b['id']]['point'])>8:continue
  ds=[]
  for j in range(2):
   q=m.new_int_var(-1300,1300,'door_delta');m.add(q==xy[j]-uv[j]);z=m.new_int_var(0,1690000,'door_dist2');m.add_multiplication_equality(z,[q,q]);ds.append(z)
  m.add(sum(ds)>=math.ceil((10*((w+v)/2+.1))**2-1e-8))
 m.minimize(sum(cost));print('BUILD',run['id'],'axes',list(map(len,L)),'cells',len(cats),'active',len(active),'owners',counts,'vars',len(m.proto.variables),'constraints',len(m.proto.constraints),flush=True)
 return m,R,I,L,cats,doors,shell,per,active,ax
def core_boxes(pl):
 cores={}
 for k,b in pl['boxes'].items():
  n=need(k)
  if not n:continue
  width,seat=n;ds=[b[j+2]-b[j] for j in range(2)];long=0 if ds[0]>=ds[1] else 1;short=1-long
  lo=b[short]+.1+seat;hi=b[short+2]-.1-seat;assert hi-lo>=width-1e-6,(k,lo,hi,width)
  c=(lo+hi)/2;z=[b[0]+.1,b[1]+.1,b[2]-.1,b[3]-.1];z[short]=c-width/2;z[short+2]=c+width/2;cores[k]=box(*z)
 return cores
def actual_review(geom,doors,seed):
 from layout_engine.layer_patch import schedule
 from layout_engine.fit_detail import cuts as original_cuts
 points={x['id']:x for x in doors};pose=dict(boxes=geom,gates={x['id']:[x['point'][1-x['axis']],x['face']] for x in doors if x['kind']=='interface'})
 def cuts(g,r):
  # Door centres are actual solved variables. Validate the original physical margin, face and distance; no arbitrary after-the-fact width.
  result=[]
  for e in g['relations']:
   if e['type'] not in OPENINGS or e['level']!='must':continue
   d=copy.deepcopy(points[e['id']]);d.pop('face',None)
   if d['kind']!='interface':
    wall=common(geom[d['a']],geom[d['b']]);assert wall and wall[0]==d['axis'] and abs(wall[1]-d['point'][d['axis']])<1e-6
    u=d['point'][1-d['axis']];assert wall[2]+d['width']/2+.24<=u+1e-6 and u<=wall[3]-d['width']/2-.24+1e-6
   result.append(d)
  for a,b in itertools.combinations(result,2):assert math.dist(a['point'],b['point'])>=(a['width']+b['width'])/2+.1-1e-6
  return result
 protected=core_boxes(dict(boxes=geom));orig=PG.support_options
 def support(origin,walls,doors,shift):
  pts=orig(origin,walls,doors,shift)
  return [q for q in pts if not any(z.intersection(box(q[0]-.18,q[1]-.18,q[0]+.18,q[1]+.18)).area>1e-8 for z in protected.values())]
 # Structural reference-grid and shift/bay constraints remain original; only screen physically obstructing supports.
 with patch.object(FC,'cuts',cuts),patch.object(PG,'support_options',support):
  row=review_with_grid(EFFECTIVE,G,SIZES,pose,C['pitch'],seed)
 if row.get('plan') and 'columns' in row['plan']:
  pl=row['plan'];q=measure(OLD,INTENT,pl);row['actual_check']=q;row['form_errors']=list(failures(C,pl,G));row['core_widths']={}
  for k,z in protected.items():
   hits=[v for v in pl['columns'] if z.intersection(box(v[0]-.18,v[1]-.18,v[0]+.18,v[1]+.18)).area>1e-8]
   row['core_widths'][k]=dict(width=need(k)[0],seat_band_each=need(k)[1],intersecting_posts=len(hits),core_bounds=list(z.bounds))
  row['complete_errors']=list(row['errors'])+q['errors']+row['form_errors']+[k+' core post' for k,r in row['core_widths'].items() if r['intersecting_posts']]
 return row
def run(r):
 start=time.monotonic();out=dict(scenario=r,source='v9 central room-level real candidate, fixed centre hall three-direction graph',events=[]);fname=r['id']+'.json'
 try:
  m,R,I,L,cats,door_vars,shell,per,active,ax=build(r)
  class Pool(cp.CpSolverSolutionCallback):
   def __init__(self):super().__init__();self.rows=[]
   def on_solution_callback(self):
    geom={k:[self.value(v)/10 for v in b] for k,b in R.items()};doors=[]
    for e,xy,dirs,w in door_vars.values():
     face=next(i for i,q in dirs if self.value(q));z=dict(a=e['a'],b=e['b'],id=e['id'],kind=e['type'],width=w,roles=e['roles'],axis=face%2,point=[self.value(v)/10 for v in xy],face=face)
     if e['type']=='interface':z['anchor']=e['b'][1:]
     doors.append(z)
    self.rows.append(dict(objective=self.objective_value,boxes=geom,doors=doors,shell_upper=self.value(shell)/10000,perimeter=sum(self.value(q) for q in per)/10,lines=[[self.value(x) for x in a] for a in L],indices={k:[self.value(x) for x in a] for k,a in I.items()}))
  solver=cp.CpSolver();solver.parameters.max_time_in_seconds=r['seconds'];solver.parameters.num_search_workers=6;solver.parameters.random_seed=r['seed'];pool=Pool();status=solver.solve(m,pool)
  out.update(solver_status=solver.status_name(status),solutions=len(pool.rows),active_rooms=sorted(active),original_axes=ax,categories=[[i,j,k] for (i,j),k in cats.items()],seconds_solve=solver.wall_time)
  print('CP',r['id'],out['solver_status'],len(pool.rows),flush=True)
  # Store complete actual candidate pool before any structural review; avoid losing it if detail fails.
  out['solutions_geometry']=pool.rows;write(fname,out)
  if status in (cp.FEASIBLE,cp.OPTIMAL):
   unique=set()
   for v in pool.rows[::-1][:12]+pool.rows[:3]:
    key=fingerprint(v['boxes'])
    if key in unique:continue
    unique.add(key);event=dict(candidate=v);out['events'].append(event)
    try:
     row=actual_review(v['boxes'],v['doors'],r['seed']);event['review']=row;print('REVIEW',r['id'],row.get('errors'),row.get('complete_errors'),flush=True)
     if not row['errors'] and row.get('complete_errors')==[]:
      pl=row['plan'];assert set(pl['boxes'])==set(REF['boxes']);assert row['actual_check']['footprint']<=2550+.001;out['accepted']=len(out['events'])-1;break
    except Exception as exc:event['error']=type(exc).__name__+': '+str(exc);print('REVIEW ERROR',r['id'],event['error'],flush=True)
    write(fname,out)
 except Exception as exc:out['error']=type(exc).__name__+': '+str(exc);print('ERROR',r['id'],out['error'],flush=True)
 out['elapsed_seconds']=round(time.monotonic()-start,3);write(fname,out);print('RESULT',r['id'],out.get('accepted'),flush=True)
if __name__=='__main__':
 write('protocol.json',dict(input_sha=fingerprint(OLD),source='v9 B centre actual 46 rooms, 60 spaces, original 1450–2550 gross and four gates',scenarios=SPEC,structure='original actual support shift and bay solver; reject candidates intersecting exact protected clear core; no freely assigned fake columns',cell='whole-floor shared line, all coordinates variable, active face choice near actual gap/one-hop and all public/back rooms; fixed exterior mask with strict line intervals and proof of exterior connectivity; no invented yard; actual exact shell cap in CP',control='same clinical sizes and programme policy, centre area 105–150m2 design hypothesis, aspect original 1.85, 3 directions and known graph; public opens 2.4m fixed',review='original actual measure and traffic review; same graph/room set. Candidate pool preserved prior to structure validation; no completion claim if failed.'))
 for r in SPEC:run(r)
