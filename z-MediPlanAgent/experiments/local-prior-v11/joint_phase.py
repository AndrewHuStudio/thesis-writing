"""Stage 2: adaptive shared cells with real active structural supports, fixed predeclared phase."""
from pathlib import Path
import sys,inspect,json,math,itertools,copy,time
from shapely import box,Point,union_all
from unittest.mock import patch
from collections import deque,defaultdict
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'local-prior-v10'))
import unified as U
from layout_engine import post_grid as PG,floor_check as FC
from layout_engine.concept_grid import review_with_grid
from layout_engine.packing import Conflict
from ortools.sat.python import cp_model as cp
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def run(phase,seed):
 rr=read(P/f'phase{phase}_seed{seed}'/'result.json');d=rr['protocol']['compiled'];G=d['graph'];C=d['concept'];SIZES=d['sizes'];OLD=U.OLD;EFFECTIVE=d['effective'];INTENT=dict(version=G['version'],graph=G,sizes=SIZES,concept=C,internal=d['internal'],area_policy=d['area_policy'])
 # Use actual generated phase-aware row; both group and room coordinates remain variables.
 REF=rr['assessment']['plan'];e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))
 ROW=dict(gaps=e['voids'],enclosure=e)
 GRID=rr['protocol']['grid'];pts=[p for p in itertools.product(*rr['protocol']['grid_dm'])]
 # Dynamic phase support activation per reference crossing; inactive grid positions have no physical column.
 # For phase0 original reference coordinates ending .05 are normalized to the existing model's 0.1m grid.
 # To avoid claiming original exact structural grid, actual readback references the normalized phase actually solved.
 cfg=dict(id=f'joint_phase{phase}_{seed}',seed=seed,radius_dm=36,index_radius=2,seconds=100)
 U.REF=REF;U.ROW=ROW;U.G=G;U.C=C;U.SIZES=SIZES;U.INTENT=INTENT;U.EFFECTIVE=EFFECTIVE
 # Compile existing adaptive model without importing its side-effectful script.
 a=(P.parent/'local-prior-v10'/'adaptive.py').read_text(encoding='utf-8-sig')
 begin=a.index("block='''")+len("block='''");end=a.index("'''",begin)
 block=a[begin:end].replace('shell-2434*10000',f'shell-{round(e["shell_m2"])*10000}')
 src=inspect.getsource(U.build)
 x=src.index(' # Exactly one occupied room');y=src.index(' # Door contact is solved')
 src=src[:x]+block+src[y:];src=src.replace('return m,R,I,L,cats,doors,shell,per,active,ax','return m,R,I,L,inside,doors,shell,per,active,ax')
 # Centre depth/area is a flexible same-concept architectural target, not v10 123m2 fixed preference.
 src=src.replace('m.add(area>=10500);m.add(area<=15000);target=123','m.add(area>=8000);m.add(area<=18000);target=110')
 # all rooms in adjacent gap domain or public become adjustable, and wall-support neighborhood expands the active domains.
 src=src.replace("active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))","active.update(raw)")
 env=dict(U.__dict__);exec(compile(src,'<phase-adaptive-build>','exec'),env);base_build=env['build']
 def OR(m,expr,label,enable=None):
  opts=[]
  for e in expr:
   q=m.new_bool_var(label);m.add(e).only_enforce_if(q);opts.append(q)
  if enable is not None:opts.append(enable.Not())
  m.add_bool_or(opts)
 def AND(m,opts,label):
  q=m.new_bool_var(label);m.add_bool_and(opts).only_enforce_if(q);m.add_bool_or([x.Not() for x in opts]).only_enforce_if(q.Not());return q
 def reify(m,yes,no,label):
  q=m.new_bool_var(label);m.add(yes).only_enforce_if(q);m.add(no).only_enforce_if(q.Not());return q
 def square(m,a,b,limit,label,enable=None,minimum=False):
  sq=[]
  for x,y in zip(a,b):
   z=m.new_int_var(-1300,1300,label);m.add(z==x-y);u=m.new_int_var(0,1690000,label);m.add_multiplication_equality(u,[z,z]);sq.append(u)
  q=m.add(sum(sq)>=limit*limit if minimum else sum(sq)<=limit*limit)
  if enable is not None:q.only_enforce_if(enable)
 def runbuild(cfg):
  m,R,I,L,cats,doors,shell,per,active,ax=base_build(cfg)
  rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}
  supports={};near={};on={};zones={}
  for x,y in pts:
   candidates=[k for k,g in rg.items() if g[0][0]<=x<=g[2][1] and g[1][0]<=y<=g[3][1]]
   if not candidates:continue
   hit=[]
   for k in candidates:
    b=R[k];flags=[]
    for j,v in enumerate((x,y)):
     flags.append(reify(m,b[j]<=v,b[j]>v,'ref_lower'))
     flags.append(reify(m,b[j+2]>=v,b[j+2]<v,'ref_upper'))
    hit.append(AND(m,flags,'ref_inside_room'))
   q=m.new_bool_var('active_reference');m.add_bool_or(hit).only_enforce_if(q);m.add_bool_and([z.Not() for z in hit]).only_enforce_if(q.Not());on[x,y]=q
   sx=m.new_int_var(x-39,x+39,'support_x');sy=m.new_int_var(y-39,y+39,'support_y');xy=[sx,sy];supports[x,y]=xy
   square(m,xy,[x,y],39,'shift');m.add(sx==x).only_enforce_if(q.Not());m.add(sy==y).only_enforce_if(q.Not())
   possible=[k for k,g in rg.items() if g[0][0]-39<=x<=g[2][1]+39 and g[1][0]-39<=y<=g[3][1]+39];near[x,y]=possible
   walls=[]
   for k in possible:
    b=R[k]
    for i in range(4):
     j=i%2;t=1-j;f=m.new_bool_var('active_wall_support');m.add(xy[j]==b[i]).only_enforce_if(f);m.add(xy[t]>=b[t]).only_enforce_if(f);m.add(xy[t]<=b[t+2]).only_enforce_if(f);walls.append(f)
   m.add(sum(walls)==q)
  # Existing grid reference intervals, not a fabricated regular neighbor list.
  axd=rr['protocol']['grid_dm']
  for (x,y),a in supports.items():
   i=axd[0].index(x);j=axd[1].index(y)
   for dim,p in [(0,(axd[0][i+1],y))] if i+1<len(axd[0]) else []:
    if p in supports:
     b=supports[p];q=AND(m,[on[x,y],on[p]],'active_bay');m.add(b[dim]-a[dim]>=42).only_enforce_if(q);square(m,a,b,84,'bay',q)
   for dim,p in [(1,(x,axd[1][j+1]))] if j+1<len(axd[1]) else []:
    if p in supports:
     b=supports[p];q=AND(m,[on[x,y],on[p]],'active_bay');m.add(b[dim]-a[dim]>=42).only_enforce_if(q);square(m,a,b,84,'bay',q)
  for (p,a),(q,b) in itertools.combinations(supports.items(),2):
   if math.dist(p,q)<=83:square(m,a,b,4,'column_overlap',AND(m,[on[p],on[q]],'both_columns'),True)
  core={}
  for k,b in R.items():
   pot=[p for p,v in near.items() if k in v];loss=[]
   for p in pot:
    xy=supports[p];dims=[]
    for j,z in enumerate(xy):
     lo=m.new_int_var(-20000,20000,'post_lo');hi=m.new_int_var(-20000,20000,'post_hi');m.add_max_equality(lo,[10*b[j]+10,10*z-18]);m.add_min_equality(hi,[10*b[j+2]-10,10*z+18]);delta=m.new_int_var(-20000,20000,'intersection');m.add(delta==hi-lo);w=m.new_int_var(0,36,'loss_width');m.add_max_equality(w,[delta,0]);dims.append(w)
    a=m.new_int_var(0,1296,'loss_cm2');m.add_multiplication_equality(a,dims);q=m.new_int_var(0,1296,'active_loss');m.add(q==a).only_enforce_if(on[p]);m.add(q==0).only_enforce_if(on[p].Not());loss.append(q)
   raw=m.new_int_var(0,1000000,'raw_net_dm2');m.add_multiplication_equality(raw,[b[2]-b[0]-2,b[3]-b[1]-2]);_,lo,hi,_=U.spec(k);m.add(100*raw-sum(loss)>=math.ceil(lo*10000-1e-8));m.add(100*raw-sum(loss)<=math.floor(hi*10000+1e-8))
   n=U.need(k)
   if n:
    width,seat=n;old=REF['boxes'][k];long=0 if old[2]-old[0]>=old[3]-old[1] else 1;t=1-long
    q=m.new_int_var(0,13000,'core_position');m.add(q>=10*b[t]+round(100*(.1+seat)));m.add(q+round(100*width)<=10*b[t+2]-round(100*(.1+seat)));core[k]=(q,long,width)
    for p in pot:
     xy=supports[p];OR(m,[10*xy[long]+18<=10*b[long]+10,10*xy[long]-18>=10*b[long+2]-10,10*xy[t]+18<=q,10*xy[t]-18>=q+round(100*width)],'clear_core',on[p])
  for e,xy,dirs,w in doors.values():
   a=e['a'];d=math.ceil(10*(w/2+.26)-1e-8);pot=[p for p,ks in near.items() if a in ks or e['b'] in ks]
   for i,q in dirs:
    j=i%2;t=1-j
    for p in pot:
     z=supports[p];OR(m,[xy[j]<=z[j]-7,xy[j]>=z[j]+7,xy[t]<=z[t]-d,xy[t]>=z[t]+d],'post_door',AND(m,[q,on[p]],'active_door_post'))
  m._supports=supports;m._on=on;m._core=core
  print('JOINT PHASE',phase,seed,'potential refs',len(supports),'variables',len(m.proto.variables),'constraints',len(m.proto.constraints),flush=True)
  return m,R,I,L,cats,doors,shell,per,active,ax
 out=dict(protocol=cfg,reference_source=rr['protocol']['source'],structure_phase=GRID,reference_grid_dm=rr['protocol']['grid_dm'],scope='variable support coverage, all rooms/lines adjustable, exact shared cells and exterior reachability, support-on-wall, actual adjacent span, real column net area and door clearance, 3m/2.4m protected continuous strips, 0.6m seat reserve each side, same 46 room+14 spaces',events=[])
 fp=P/(cfg['id']+'.json');write(fp,out)
 try:
  m,R,I,L,cats,doors,shell,per,active,ax=runbuild(cfg)
  class Pool(cp.CpSolverSolutionCallback):
   def __init__(self):super().__init__();self.rows=[]
   def on_solution_callback(self):
    geom={k:[self.value(v)/10 for v in b] for k,b in R.items()};dd=[]
    for e,xy,dirs,w in doors.values():
     face=next(i for i,q in dirs if self.value(q));z=dict(a=e['a'],b=e['b'],id=e['id'],kind=e['type'],width=w,roles=e['roles'],axis=face%2,point=[self.value(v)/10 for v in xy],face=face)
     if e['type']=='interface':z['anchor']=e['b'][1:]
     dd.append(z)
    self.rows.append(dict(boxes=geom,doors=dd,actual_columns={f'{p[0]},{p[1]}':[self.value(v)/10 for v in b] for p,b in m._supports.items() if self.value(m._on[p])},cores={k:dict(start=self.value(q)/100,long=j,width=w) for k,(q,j,w) in m._core.items()},shell=self.value(shell)/10000,perimeter=sum(self.value(q) for q in per)/10,lines=[[self.value(v) for v in b] for b in L],categories=[[i,j,'inside' if self.value(z) else 'outside'] for (i,j),z in cats.items()],objective=self.objective_value))
  solver=cp.CpSolver();solver.parameters.max_time_in_seconds=cfg['seconds'];solver.parameters.num_search_workers=4;solver.parameters.random_seed=seed;pool=Pool()
  status=solver.solve(m,pool);out.update(status=solver.status_name(status),wall_seconds=solver.wall_time,solutions=len(pool.rows),candidates=pool.rows);write(fp,out);print('RESULT JOINT',phase,seed,out['status'],out['solutions'],flush=True)
 except Exception as exc:out['error']=str(exc);write(fp,out);raise
if __name__=='__main__':run(int(sys.argv[1]),int(sys.argv[2]))
