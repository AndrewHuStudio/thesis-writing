"""Follow-up: factor free-face local partition into compact tiling then joint placement."""
import v6 as A
from v6 import *
import inspect as pyinspect
P=Path(__file__).resolve().parent;OUT=P/'compact';OUT.mkdir(exist_ok=True)
def local_options(p,h,direct,depth,form,seed):
 keys=[h['name'],*h['rooms']];hub=keys[0];m=cp.CpModel();R={};ar=[];ints=[[],[]];size=220
 iv=lambda a,b,n='':m.new_int_var(a,b,n)
 for k in keys:
  r=p['rooms'].get(k,dict(area=9.6,cap=90,short=3));lo=44 if k==hub and k in p['rooms'] else max(32,math.ceil(r['short']*10)+2) if k==hub else math.ceil(r['short']*10)+2
  b=[iv(0,size,k) for _ in range(4)];R[k]=b;ds=[iv(lo,size,k) for _ in range(2)]
  for j in range(2):
   m.add(b[j+2]==b[j]+ds[j]);ints[j].append(m.new_interval_var(b[j],ds[j],b[j+2],k))
   m.add(100*(ds[j]-2)<=round((4.5 if k==hub else 2.35)*100)*(ds[1-j]-2))
  raw=iv(0,size*size);m.add_multiplication_equality(raw,[z-2 for z in ds]);m.add(raw>=math.ceil((r['area']+(0 if k==hub else .25))*100));m.add(raw<=math.floor(r['cap']*100))
  gross=iv(0,size*size);m.add_multiplication_equality(gross,ds);ar.append(gross)
 fs=[[] for _ in range(4)]
 def touch(a,b,wide,slots=None):
  a,b=R[a],R[b];fl=[]
  for i in range(4):
   j=1-i%2;q=m.new_bool_var('side');fl.append(q);m.add(a[i]==b[(i+2)%4]).only_enforce_if(q);m.add(a[j]+wide<=b[j+2]).only_enforce_if(q);m.add(b[j]+wide<=a[j+2]).only_enforce_if(q)
   if slots is not None:slots[i].append(q)
  m.add_exactly_one(fl)
 for k in keys[1:]:touch(k,hub,36 if p['rooms'][k]['kind'] in ('registration','pharmacy_counter') else 19,fs)
 for a,b in direct:
  if a in R and b in R:touch(a,b,18)
 # Hub gets at least one open frontage on module envelope; module can rotate, no fixed side by task.
 occ=[]
 for row in fs:
  q=m.new_bool_var('occupied');m.add(sum(row)>=1).only_enforce_if(q);m.add(sum(row)==0).only_enforce_if(q.Not());occ.append(q)
  if form=='adjacent_face':m.add(sum(row)>=2).only_enforce_if(q)
 if form=='three_face':m.add(sum(occ)==3)
 elif form=='adjacent_face':m.add(sum(occ)==2);m.add(occ[0]+occ[2]<=1);m.add(occ[1]+occ[3]<=1)
 else:m.add(sum(occ)>=1);m.add(sum(occ)<=3)
 m.add_no_overlap_2d(*ints)
 w,h=iv(1,size),iv(1,size)
 for j,end in enumerate((w,h)):
  m.add_min_equality(0,[b[j] for b in R.values()]);m.add_max_equality(end,[b[j+2] for b in R.values()])
 env=iv(0,size*size);m.add_multiplication_equality(env,[w,h]);m.add(env==sum(ar))
 openfaces=[]
 for i in range(4):
  q=m.new_bool_var('external_hub');m.add(R[hub][i]==(0 if i<2 else [w,h][i%2])).only_enforce_if(q);openfaces.append(q)
 m.add_bool_or(openfaces)
 m.minimize(env+10*(w+h))
 class Pool(cp.CpSolverSolutionCallback):
  def __init__(self):super().__init__();self.rows=[]
  def on_solution_callback(self):self.rows.append((self.value(w),self.value(h),{k:[self.value(x) for x in b] for k,b in R.items()}))
 s=cp.CpSolver();s.parameters.max_time_in_seconds=12;s.parameters.num_search_workers=6;s.parameters.random_seed=seed;pool=Pool();st=s.solve(m,pool)
 print('LOCAL',hub,form,s.status_name(st),len(pool.rows),flush=True)
 from layout_engine.assembly import turn,move
 result=[]
 for w,h,boxes in pool.rows[::-1][:12]:
  for i in range(4):
   a,b,c,d=turn((0,0,w,h),i);rot={k:move(turn(r,i),-a,-b) for k,r in boxes.items()};result.append((c-a,d-b,rot))
 if not result:raise Conflict('local compact free-face search',hub,s.status_name(st))
 return result
def solve_init(p,o,control,trace,alternatives=None):
 hubs,commons=sk.check_program(p,o);opts={k:local_options(p,h,o['direct'],control['depth'],FORM if k in ('A0','B0') else 'free',control['seed']) for k,h in hubs.items()}
 m,origin,R,choices=sk.model(p,o,control,opts,bundled=False)
 # Recover world-space hub rectangle CP expressions via allowed indexed local offsets.
 RR={k:v for k,v in R.items() if k in commons}
 for k,b in opts.items():
  off=[m.new_int_var(0,220,'hub_offset') for _ in range(4)];m.add_allowed_assignments([choices[k],*off],[(i,*v[2][k]) for i,v in enumerate(b)]);RR[k]=[]
  for i,z in enumerate(off):
   q=m.new_int_var(0,1000,'world_hub');m.add(q==R[k][i%2]+z);RR[k].append(q)
 A.widths(m,RR,p,o,control)
 class Pool(cp.CpSolverSolutionCallback):
  def __init__(self):super().__init__();self.rows=[]
  def on_solution_callback(self):self.rows.append(({k:[self.value(x) for x in r] for k,r in R.items()},{k:self.value(x) for k,x in choices.items()}))
 s=cp.CpSolver();s.parameters.max_time_in_seconds=30;s.parameters.num_search_workers=6;s.parameters.random_seed=control['seed'];pool=Pool();st=s.solve(m,pool);row=dict(engine='compact_local_free_face',status=s.status_name(st),samples=len(pool.rows));trace.append(row)
 print('ASSEMBLY',FORM,row,flush=True)
 ok=[]
 for vals,ids in pool.rows[::-1][:50]+pool.rows[:5]:
  pl=sk.construct(p,o,opts,origin,vals,ids)
  try:
   detail(p,o,pl,control['pitch'],V.fixed_grid(p,pl,control['pitch']));resolve_exterior(p,pl);q=measure(p,o,pl);u,paths=V.inspect(p,o,pl);rel=link_report(o,pl);a=A.audit(p,o,pl);e=enclosure(pl)
   if q['errors'] or u['errors'] or any(rel[k] for k in ['missing','additional','forbidden','unapproved']):raise ValueError(str(q['errors']+u['errors']))
   ok.append((e['unassigned_m2']+sum(e['wall_cavities_m2']),pl))
  except Exception as exc:row.setdefault('rejected',[]).append(str(exc))
 if not ok:raise Conflict('no verified compact free-face assembly')
 return min(ok,key=lambda z:z[0])[1]
def run(shape,form,seed):
 global FORM;FORM=form
 old=A.P;A.P=OUT
 with patch.object(A,'initial_adapter',lambda ref,trial:solve_init):
  A.execute(shape,form,seed)
 A.P=old
if __name__=='__main__':
 for r in [('chain','three_face',42),('chain','adjacent_face',42),('ring','three_face',43)]:
  print('COMPACT START',r,flush=True);run(*r)
