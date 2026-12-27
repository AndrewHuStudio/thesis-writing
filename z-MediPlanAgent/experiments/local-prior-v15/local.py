"""Structure-first local department exact partition. No former room coordinates or fixed rows."""
from pathlib import Path
import sys,json,math,itertools,time
from collections import defaultdict
from ortools.sat.python import cp_model as cp
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from experiments.layout12.commissions import questions
from tools.layout14.framework import prepare
from shapely import box,union_all,Point
raw=questions()['Campus'];case=prepare(raw);STEP=.3;W=78;H=65;PITCH=26
# All ten departments share exact same quantity/area contract; solve independently, no target case geometry.
department=next(iter(case['departments']))
schedule=[r for r in case['schedule'] if r['group']==department]
def write(f,x):f.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def items():
 out=[]
 for r in schedule:
  for k in range(r['count']):out.append(dict(key=f"{r['kind']}:{k+1}",kind=r['kind'],target=r['area'],low=r['min_area'],high=r['max_area'],short=r['mindim'],seats=r['minimum_seats']))
 for k in ['p1','p2','staff']:
  out.append(dict(key=k,kind='traffic',target=32 if k!='staff' else 54,low=12,high=180,short=3 if k!='staff' else 2.4,seats=0))
 return out
def solve(seed,seconds=90):
 m=cp.CpModel();R={};dims={};areas={};cost=[];I=[[],[]];spec={r['key']:r for r in items()}
 for k,r in spec.items():
  x=m.new_int_var(0,W,k+'/x');y=m.new_int_var(0,H,k+'/y');u=m.new_int_var(0,W,k+'/u');v=m.new_int_var(0,H,k+'/v');w=m.new_int_var(1,W,k+'/w');h=m.new_int_var(1,H,k+'/h');m.add(w==u-x);m.add(h==v-y)
  pairs=[]
  for a in range(1,W+1):
   for b in range(1,H+1):
    nw=a*STEP-.2;nh=b*STEP-.2;ar=nw*nh
    short=max(r['short'],4.2 if r['kind']=='hall' else 0)
    ratio=9 if r['kind']=='traffic' else 3.4 if r['kind']=='hall' else 2.6
    if min(nw,nh)+1e-8<short or max(nw,nh)>ratio*min(nw,nh)+1e-8 or ar<r['low']+.14 or ar>r['high']+.00001:continue
    pairs.append((a,b,a*b,round(abs(ar-r['target'])*100)))
  assert pairs,k
  aa=m.new_int_var(1,W*H,'area');dev=m.new_int_var(0,50000,'target_deviation');m.add_allowed_assignments([w,h,aa,dev],pairs);areas[k]=aa;cost.append(dev*(1 if r['kind']=='traffic' else 3));R[k]=[x,y,u,v];dims[k]=[w,h]
  I[0].append(m.new_interval_var(x,w,u,k));I[1].append(m.new_interval_var(y,h,v,k))
  # Actual structure: every regular interior reference intersection lies on a room boundary, no free column.
  for a,b in itertools.product(range(PITCH,W,PITCH),range(PITCH,H,PITCH)):
   opts=[]
   for e in (x>=a,u<=a,y>=b,v<=b):
    q=m.new_bool_var('wall_at_post_or_outside');m.add(e).only_enforce_if(q);opts.append(q)
   m.add_bool_or(opts)
 m.add_no_overlap_2d(*I);m.add(sum(areas.values())==W*H)
 # Real access roles: local patient hall at front, back service corridor at opposite side, internal patient branches can turn.
 m.add(R['hall:1'][1]==0);m.add(R['staff'][3]==H)
 # Exact contact with actual shared wall and sufficient opening margin; optional choices only within compatible circulation.
 doors=[]
 def contact(a,b,minimum,enabled=None):
  opts=[]
  for i in range(4):
   j=i%2;t=1-j;d=R[a];e=R[b];q=m.new_bool_var('contact');m.add(d[i]==e[(i+2)%4]).only_enforce_if(q)
   lo=m.new_int_var(0,max(W,H),'crosslo');hi=m.new_int_var(0,max(W,H),'crosshi');m.add_max_equality(lo,[d[t],e[t]]);m.add_min_equality(hi,[d[t+2],e[t+2]]);m.add(hi-lo>=minimum).only_enforce_if(q);opts.append(q)
  flag=m.new_bool_var('access_choice');m.add(sum(opts)==flag);doors.append((a,b,flag,opts,minimum));return flag
 for a,b in [('hall:1','p1'),('hall:1','p2')]:
  m.add(contact(a,b,10)==1)
 candidates={'patient':[],'service':[]}
 for k,r in spec.items():
  if r['kind']=='traffic' or k=='hall:1':continue
  if r['kind'] in ('consultation','treatment','examination','triage','toilet'):
   m.add_exactly_one([contact(k,z,6) for z in ('hall:1','p1','p2')]);candidates['patient'].append(k)
  else:m.add(contact(k,'staff',6)==1);candidates['service'].append(k)
 # Two actual distinct local patient branches and direct clinical back access to treatment/examination.
 for k in ['treatment:1','examination:1']:m.add(contact(k,'staff',6)==1)
 # Avoid duplicate equivalent consult permutations (not position template).
 for i in range(1,8):
  a,b=R[f'consultation:{i}'],R[f'consultation:{i+1}'];m.add(a[0]*(H+1)+a[1]<=b[0]*(H+1)+b[1])
 m.minimize(sum(cost));solver=cp.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=6;solver.parameters.random_seed=seed
 out=dict(seed=seed,seconds_limit=seconds,domain=[W*STEP,H*STEP],source='actual preliminary programme; exact area partition + 7.8m support + role contact')
 st=solver.solve(m);out.update(status=solver.status_name(st),seconds=solver.wall_time,model_variables=len(m.proto.variables),model_constraints=len(m.proto.constraints))
 if st in (cp.OPTIMAL,cp.FEASIBLE):
  out['boxes']={k:[round(solver.value(x)*STEP,4) for x in r] for k,r in R.items()};out['contacts']=[dict(a=a,b=b,face=next(i for i,q in enumerate(opts) if solver.value(q)),min_shared=mi*STEP) for a,b,z,opts,mi in doors if solver.value(z)]
  out['objective']=solver.objective_value
 write(P/f'local_seed{seed}.json',out);print('LOCAL',seed,out['status'],out['seconds'],len(out.get('boxes',{})),flush=True)
if __name__=='__main__':solve(int(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)>2 else 90)
