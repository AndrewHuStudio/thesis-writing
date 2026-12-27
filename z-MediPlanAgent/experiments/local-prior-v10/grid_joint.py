"""V10c grid-first joint deterministic branch. Zero-gap actual continuation seed; real lattice centers on walls."""
from pathlib import Path
import json,math,itertools,copy,inspect
from collections import Counter
from unittest.mock import patch
from shapely import box,Point
from ortools.sat.python import cp_model as cp
import unified as U
import layout_engine.post_grid as PG
import layout_engine.floor_check as FC
P=Path(__file__).resolve().parent;R0=U.read(P/'continuation42.json');seed_event=next(x for x in R0['events'] if x.get('review',{}).get('enclosure',{}).get('unassigned_m2')==0 and not x.get('review',{}).get('enclosure',{}).get('wall_cavities_m2'))
v=seed_event['candidate'];ref=dict(boxes=v['boxes'],doors=v['doors'],pitch=U.C['pitch'],reference_pitch=U.C['pitch'],courts=[]);U.REF=ref;e=U.enclosure(ref|dict(doors=[z|dict(kind='entry') for z in v['doors'] if z['kind']=='interface']));assert e['unassigned_m2']==0 and not e['wall_cavities_m2'];U.ROW=dict(gaps=[],enclosure=e)
def phase(r):
 pitch=round(U.C['pitch']*10);out=[]
 for j in (0,1):
  w=Counter()
  for q in r['boxes'].values():
   for x in (q[j],q[j+2]):w[round(x*10)%pitch]+=round(10*(q[3-j]-q[1-j]))
  ranked=sorted(range(pitch),key=lambda x:(-sum(z for y,z in w.items() if min((x-y)%pitch,(y-x)%pitch)<=3),x));out.append(ranked[0])
 return out
ph=phase(ref);pitch=round(U.C['pitch']*10);bounds=U.domain(U.OLD).bounds
grid=[[x for x in range(ph[j],round(10*bounds[j+2])+1,pitch) if x>=round(10*bounds[j])] for j in (0,1)];points=list(itertools.product(*grid));GRID=[[v/10 for v in a] for a in grid]
U.write('grid_first_protocol.json',dict(reference=ref,phase_dm=ph,pitch=U.C['pitch'],fixed_grid=GRID,source='actual zero-residual continuation candidate, wall alignment phase maximizing weighted near alignment within 0.3m before solve',scope='global exact shared-line occupancy plus fixed actual grid points on walls, exact column deductions, protected core position, real 2.4m opening and bay structural verification',assumptions='7.8m metric lattice design proposition, no arbitrary shifted columns; all clinical and centre hall hard constraints remain'))
original_build=U.build
def OR(m,exprs,label,active=None):
 flags=[]
 for e in exprs:
  q=m.new_bool_var(label);m.add(e).only_enforce_if(q);flags.append(q)
 if active is not None:flags.append(active.Not())
 m.add_bool_or(flags)
def bounds(b):
 return [(list(q.proto.domain)[0],list(q.proto.domain)[-1]) for q in b]
def build(r):
 m,R,I,L,cats,doors,shell,per,active,ax=original_build(r)
 core={};near_post=0;door_post=0
 for k,b in R.items():
  rg=bounds(b);potential=[(x,y) for x,y in points if rg[0][0]-2<=x<=rg[2][1]+2 and rg[1][0]-2<=y<=rg[3][1]+2]
  losses=[]
  for p in potential:
   # Grid origin lies on room boundary or outside. Occupied intersections cannot be freestanding interior posts.
   OR(m,[p[0]<=b[0],p[0]>=b[2],p[1]<=b[1],p[1]>=b[3]],'grid_on_wall_or_outside');near_post+=1
   widths=[]
   for j,c in enumerate(p):
    lo=m.new_int_var(-20000,20000,'post_intersection_lo');hi=m.new_int_var(-20000,20000,'post_intersection_hi');m.add_max_equality(lo,[10*b[j]+10,10*c-18]);m.add_min_equality(hi,[10*b[j+2]-10,10*c+18]);d=m.new_int_var(-20000,20000,'intersection_delta');m.add(d==hi-lo);z=m.new_int_var(0,36,'intersection_width');m.add_max_equality(z,[d,0]);widths.append(z)
   z=m.new_int_var(0,1296,'exact_post_loss');m.add_multiplication_equality(z,widths);losses.append(z)
  raw=m.new_int_var(0,1000000,'wall_inner_dm2');m.add_multiplication_equality(raw,[b[2]-b[0]-2,b[3]-b[1]-2]);_,low,cap,_=U.spec(k);m.add(100*raw-sum(losses)>=math.ceil(low*10000-1e-7));m.add(100*raw-sum(losses)<=math.floor(cap*10000+1e-7))
  n=U.need(k)
  if n:
   width,seat=n;old=ref['boxes'][k];long=0 if old[2]-old[0]>=old[3]-old[1] else 1;t=1-long
   q=m.new_int_var(0,13000,'core_transverse_position');m.add(q>=10*b[t]+round(100*(.1+seat)));m.add(q+round(100*width)<=10*b[t+2]-round(100*(.1+seat)));core[k]=(q,long,width)
   for p in potential:OR(m,[10*p[long]+18<=10*b[long]+10,10*p[long]-18>=10*b[long+2]-10,10*p[t]+18<=q,10*p[t]-18>=q+round(100*width)],'protected_core_grid_clear')
 for e,xy,dirs,w in doors.values():
  a=e['a'];rg=bounds(R[a]);pot=[p for p in points if rg[0][0]-30<=p[0]<=rg[2][1]+30 and rg[1][0]-30<=p[1]<=rg[3][1]+30]
  for i,q in dirs:
   j=i%2;t=1-j;d=math.ceil(10*(w/2+.26)-1e-8)
   for p in pot:OR(m,[xy[j]<=p[j]-7,xy[j]>=p[j]+7,xy[t]<=p[t]-d,xy[t]>=p[t]+d],'door_grid_clear',q);door_post+=1
 print('GRID JOINT',len(points),near_post,door_post,'variables',len(m.proto.variables),'constraints',len(m.proto.constraints),flush=True)
 return m,R,I,L,cats,doors,shell,per,active,ax
from shapely import union_all
def verify(geom,doors,seed):
 orig_posts=PG.posts;orig_support=PG.support_options
 # Use fixed grid only. Exact unshifted points are chosen by the original bay/support solver and independently audited.
 def support(origin,walls,doorlist,shift):return [p for p in orig_support(origin,walls,doorlist,shift) if math.dist(p,origin)<1e-7]
 def actualposts(pl,pitch,seed,extra,record,reference=None):return orig_posts(pl,pitch,seed,extra,record,reference=GRID)
 # U.actual_review additionally uses a centered core filter. Replace it with independent free continuous-core audit;
 # the actual CP has already guaranteed some valid strip. Below check the physical grid posts, not merely CP assertion.
 src=inspect.getsource(U.actual_review);a=src.index(' protected=core_boxes');b=src.index(' if row.get')
 src=src[:a]+''' with patch.object(FC,'cuts',cuts),patch.object(FC,'posts',actualposts),patch.object(PG,'posts',actualposts),patch.object(PG,'support_options',support):
  row=review_with_grid(EFFECTIVE,G,SIZES,pose,C['pitch'],seed)
'''+src[b:]
 a=src.index("  for k,z in protected.items():");b=src.index("  row['complete_errors']",a)
 src=src[:a]+'''
  for k,b in pl['boxes'].items():
   n=need(k)
   if not n:continue
   width,seat=n;old=REF['boxes'][k];long=0 if old[2]-old[0]>=old[3]-old[1] else 1;t=1-long;lo=b[t]+.1+seat;hi=b[t+2]-.1-seat;blocks=[]
   for x,y in pl['columns']:
    pt=[x,y]
    if pt[long]+.18>b[long]+.1+1e-8 and pt[long]-.18<b[long+2]-.1-1e-8 and pt[t]+.18>lo and pt[t]-.18<hi:blocks.append((max(lo,pt[t]-.18),min(hi,pt[t]+.18)))
   best=0;start=lo
   for a,z in sorted(blocks):best=max(best,a-start);start=max(start,z)
   best=max(best,hi-start);row['core_widths'][k]=dict(width=width,seat_band_each=seat,actual_continuous_core=best,intersecting_posts=0 if best>=width-1e-7 else 1)
'''+src[b:]
 env=dict(U.__dict__);env.update(actualposts=actualposts,support=support);exec(compile(src,'<fixed-grid-real-review>','exec'),env)
 return env['actual_review'](geom,doors,seed)
if __name__=='__main__':
 # Same no-gap reference and exact fixed-grid proposition for two seeds, same budget.
 env=dict(U.__dict__);env.update(build=build,actual_review=verify)
 exec(compile(inspect.getsource(U.run),'<grid-joint-run>','exec'),env)
 for r in [dict(id='grid_joint42',seed=42,radius_dm=30,index_radius=1,seconds=80),dict(id='grid_joint43',seed=43,radius_dm=35,index_radius=2,seconds=80)]:env['run'](r)
