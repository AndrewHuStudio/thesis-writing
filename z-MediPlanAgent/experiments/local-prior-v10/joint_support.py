"""Actual structural support positions integrated with shared-cell partition; original shift/bay constraints."""
from pathlib import Path
import math,itertools,copy,json,inspect
from shapely import box,Point,union_all
from unittest.mock import patch
import unified as U
import grid_joint as Q
import layout_engine.post_grid as PG
import layout_engine.floor_check as FC
P=Path(__file__).resolve().parent
REF=Q.ref;grid=Q.grid;GRID=Q.GRID;allpoints=list(itertools.product(*grid));occ=union_all([box(*r) for r in REF['boxes'].values()]);selected=[p for p in allpoints if occ.covers(Point(p[0]/10,p[1]/10))]
U.REF=REF;U.ROW=dict(gaps=[],enclosure=U.enclosure(REF|dict(doors=[x|dict(kind='entry') for x in REF['doors'] if x['kind']=='interface'])))
assert not U.ROW['enclosure']['unassigned_m2']
original_build=U.build
def OR(m,expr,label,enable=None):
 opts=[]
 for e in expr:
  a=m.new_bool_var(label);m.add(e).only_enforce_if(a);opts.append(a)
 if enable is not None:opts.append(enable.Not())
 m.add_bool_or(opts)
def AND(m,opts,label):
 q=m.new_bool_var(label);m.add_bool_and(opts).only_enforce_if(q);m.add_bool_or([x.Not() for x in opts]).only_enforce_if(q.Not());return q
def bound(b):return [(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b]
def square(m,a,b,limit,label,minimum=None):
 ds=[]
 for x,y in zip(a,b):
  d=m.new_int_var(-1300,1300,label);m.add(d==x-y);q=m.new_int_var(0,1690000,label);m.add_multiplication_equality(q,[d,d]);ds.append(q)
 if minimum is None:m.add(sum(ds)<=limit*limit)
 else:m.add(sum(ds)>=minimum*minimum)
def build(r):
 m,R,I,L,cats,doors,shell,per,active,ax=original_build(r);rg={k:bound(b) for k,b in R.items()};supports={};near={}
 # The reference grid coverage is fixed to the zero-residual generated candidate, not to a historical real plan.
 # Actual support locations vary on real wall segments within the old allowed structural shift.
 for x,y in allpoints:
  candidates=[k for k,g in rg.items() if g[0][0]<=x<=g[2][1] and g[1][0]<=y<=g[3][1]]
  hit=[]
  for k in candidates:
   b=R[k];flags=[]
   for j,v in enumerate((x,y)):
    q=m.new_bool_var('grid_in_lower');m.add(b[j]<=v).only_enforce_if(q);m.add(b[j]>v).only_enforce_if(q.Not());flags.append(q)
    q=m.new_bool_var('grid_in_upper');m.add(b[j+2]>=v).only_enforce_if(q);m.add(b[j+2]<v).only_enforce_if(q.Not());flags.append(q)
   hit.append(AND(m,flags,'reference_inside_room'))
  if (x,y) not in selected:
   if hit:m.add(sum(hit)==0)
   continue
  m.add_bool_or(hit);sx=m.new_int_var(x-39,x+39,'support_x');sy=m.new_int_var(y-39,y+39,'support_y');xy=[sx,sy];supports[x,y]=xy;square(m,xy,[x,y],39,'shift')
  possible=[k for k,g in rg.items() if g[0][0]-39<=x<=g[2][1]+39 and g[1][0]-39<=y<=g[3][1]+39];near[x,y]=possible
  wall=[]
  for k in possible:
   b=R[k]
   for i in range(4):
    j=i%2;t=1-j;q=m.new_bool_var('selected_support_wall');m.add(xy[j]==b[i]).only_enforce_if(q);m.add(xy[t]>=b[t]).only_enforce_if(q);m.add(xy[t]<=b[t+2]).only_enforce_if(q);wall.append(q)
  m.add_exactly_one(wall)
 # All actual neighboring spans satisfy old structural exact Euclidean bound and projected clear spacing.
 for (x,y),a in supports.items():
  for j,p in enumerate(((x+78,y),(x,y+78))):
   if p in supports:
    b=supports[p];m.add(b[j]-a[j]>=42);square(m,a,b,84,'bay')
 for (p,a),(q,b) in itertools.combinations(supports.items(),2):
  if math.dist(p,q)<82:square(m,a,b,0,'post_pair',minimum=4)
 # Exact real column intersection and continuous clear strips in same model.
 core={}
 for k,b in R.items():
  pot=[p for p,v in near.items() if k in v];loss=[]
  for p in pot:
   xy=supports[p];dims=[]
   for j,z in enumerate(xy):
    lo=m.new_int_var(-20000,20000,'post_lo');hi=m.new_int_var(-20000,20000,'post_hi');m.add_max_equality(lo,[10*b[j]+10,10*z-18]);m.add_min_equality(hi,[10*b[j+2]-10,10*z+18]);d=m.new_int_var(-20000,20000,'intersection');m.add(d==hi-lo);w=m.new_int_var(0,36,'loss_width');m.add_max_equality(w,[d,0]);dims.append(w)
   q=m.new_int_var(0,1296,'loss_cm2');m.add_multiplication_equality(q,dims);loss.append(q)
  raw=m.new_int_var(0,1000000,'raw_net_dm2');m.add_multiplication_equality(raw,[b[2]-b[0]-2,b[3]-b[1]-2]);_,lo,hi,_=U.spec(k);m.add(100*raw-sum(loss)>=math.ceil(lo*10000-1e-8));m.add(100*raw-sum(loss)<=math.floor(hi*10000+1e-8))
  n=U.need(k)
  if n:
   width,seat=n;old=REF['boxes'][k];long=0 if old[2]-old[0]>=old[3]-old[1] else 1;t=1-long
   q=m.new_int_var(0,13000,'core_position');m.add(q>=10*b[t]+round(100*(.1+seat)));m.add(q+round(100*width)<=10*b[t+2]-round(100*(.1+seat)));core[k]=(q,long,width)
   for p in pot:
    x,y=supports[p];xy=[x,y]
    OR(m,[10*xy[long]+18<=10*b[long]+10,10*xy[long]-18>=10*b[long+2]-10,10*xy[t]+18<=q,10*xy[t]-18>=q+round(100*width)],'physical_core')
 # Actual CP opening centres avoid chosen support points.
 for e,xy,dirs,w in doors.values():
  a=e['a'];d=math.ceil(10*(w/2+.26)-1e-8);pot=[p for p,ks in near.items() if a in ks or (e['b'] in ks)]
  for i,q in dirs:
   j=i%2;t=1-j
   for p in pot:
    x=supports[p];OR(m,[xy[j]<=x[j]-7,xy[j]>=x[j]+7,xy[t]<=x[t]-d,xy[t]>=x[t]+d],'actual_column_door',q)
 m._support_vars=supports;m._core_vars=core
 print('JOINT SUPPORT',len(supports),'actual reference covered','vars',len(m.proto.variables),'constraints',len(m.proto.constraints),flush=True);return m,R,I,L,cats,doors,shell,per,active,ax
def verify_candidate(v,seed):
 # Return actual CP support solution through original assemble/audit; structure isn't fabricated or shifted during drawing.
 geom=v['boxes'];points=v['doors'];cols=v['actual_columns'];cores=v['protected_cores'];ordered=[]
 occupied=union_all([box(*b) for b in geom.values()])
 for x,y in itertools.product(*GRID):
  if occupied.covers(Point(x,y)):
   key=f'{round(x*10)},{round(y*10)}';assert key in cols;ordered.append(cols[key])
 assert len(ordered)==len(cols)
 keys=[(i,j) for i,x in enumerate(GRID[0]) for j,y in enumerate(GRID[1]) if occupied.covers(Point(x,y))];index={z:i for i,z in enumerate(keys)};bays=[]
 for (i,j),q in index.items():
  for k in ((i+1,j),(i,j+1)):
   if k in index:bays.append([q,index[k]])
 def actualposts(plan,pitch,seed,extra,record,reference=None):
  record.update(status='CP_joint_structure',source='same full partition solution')
  return dict(columns=ordered,grid=GRID,bays=bays,reference_pitch=7.8,shift_limit=3.9,protected_cores=cores)
 src=inspect.getsource(U.actual_review);a=src.index(' protected=core_boxes');b=src.index(' if row.get');src=src[:a]+''' with patch.object(FC,'cuts',cuts),patch.object(FC,'posts',actualposts),patch.object(PG,'posts',actualposts):
  row=review_with_grid(EFFECTIVE,G,SIZES,pose,C['pitch'],seed)
'''+src[b:]
 a=src.index("  for k,z in protected.items():");b=src.index("  row['complete_errors']",a)
 src=src[:a]+'''
  for k,c in pl['protected_cores'].items():
   j=c['long'];t=1-j;b=pl['boxes'][k];z=list(b);z[j]+=.1;z[j+2]-=.1;z[t]=c['start'];z[t+2]=c['start']+c['width'];poly=box(*z);hits=sum(poly.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in pl['columns']);row['core_widths'][k]=dict(width=c['width'],seat_band_each=need(k)[1],intersecting_posts=hits,core_bounds=z)
'''+src[b:]
 env=dict(U.__dict__);env.update(actualposts=actualposts);exec(compile(src,'<joint-support-review>','exec'),env);return env['actual_review'](geom,points,seed)
if __name__=='__main__':
 r=dict(id='joint_support42',seed=42,radius_dm=25,index_radius=1,seconds=100);U.write('joint_support_protocol.json',dict(source='same actual zero-residual central plan',scenario=r,reference_grid=GRID,covered_grid_points=selected,scope='actual column support coordinates variable on genuine walls, shift ≤3.9m, neighbor bay ≤8.4m plus projection ≥4.2m, exact column net area, actual protected core domains, fixed reference grid coverage as structural hypothesis'))
 env=dict(U.__dict__);env.update(build=build,verify_candidate=verify_candidate)
 src=inspect.getsource(U.run);src=src.replace("perimeter=sum(self.value(q) for q in per)/10,lines=","perimeter=sum(self.value(q) for q in per)/10,actual_columns={f'{p[0]},{p[1]}':[self.value(v)/10 for v in z] for p,z in m._support_vars.items()},protected_cores={k:dict(start=self.value(q)/100,long=j,width=w) for k,(q,j,w) in m._core_vars.items()},lines=")
 src=src.replace("row=actual_review(v['boxes'],v['doors'],r['seed'])","row=verify_candidate(v,r['seed'])")
 exec(compile(src,'<joint-support-runner>','exec'),env);env['run'](r)
