"""Decomposed department: two clinical pods and one staff/service pod; exact free-side partitions."""
from pathlib import Path
import sys,math,json,itertools
from ortools.sat.python import cp_model as cp
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from local import items
STEP=.3
S={r['key']:r for r in items()}
def specs(kind):
 if kind=='A':ids=['hall:1','consultation:1','consultation:2','consultation:3','consultation:4','triage:1','examination:1']
 elif kind=='B':ids=['p1','consultation:5','consultation:6','consultation:7','consultation:8','treatment:1','toilet:1']
 else:ids=['staff','waste_handling:1','staff_support:1','sterile_supply:1','office:1','storage:1']
 return [S[k] for k in ids]
def solve(kind,seed,w,h,seconds=25):
 ss=specs(kind);hub=ss[0]['key'];m=cp.CpModel();R={};areas=[];I=[[],[]];cost=[];roles={}
 for r in ss:
  k=r['key'];b=[m.new_int_var(0,[w,h][j%2],k) for j in range(4)];R[k]=b;d=[m.new_int_var(1,[w,h][j],k+'/dim') for j in (0,1)]
  for j in (0,1):
   m.add(b[j+2]==b[j]+d[j]);I[j].append(m.new_interval_var(b[j],d[j],b[j+2],k))
  short=max(r['short'],4.2 if k=='hall:1' else 0)
  # 0.3m lattice, 0.1m nominal walls. Conservative actual support deduction margin.
  lo=math.ceil((short+.2)/STEP-1e-7)
  m.add(d[0]>=lo);m.add(d[1]>=lo)
  ratio=4 if k==hub else 2.6
  m.add(100*(3*d[0]-2)<=round(100*ratio)*(3*d[1]-2));m.add(100*(3*d[1]-2)<=round(100*ratio)*(3*d[0]-2))
  ar=m.new_int_var(0,100000,'net_dm2');m.add_multiplication_equality(ar,[3*d[0]-2,3*d[1]-2])
  m.add(ar>=math.ceil(100*(r['low']+.14)));m.add(ar<=math.floor(100*r['high']))
  gross=m.new_int_var(1,w*h,'area');m.add_multiplication_equality(gross,d);areas.append(gross)
  dev=m.new_int_var(0,100000,'dev');m.add_abs_equality(dev,ar-round(100*r['target']));cost.append(dev)
  # Physical reference column points on a real boundary; installed public columns on open hubs not allowed in local pods.
  for x,y in itertools.product(range(26,w,26),range(26,h,26)):
   opts=[]
   for e in (b[0]>=x,b[2]<=x,b[1]>=y,b[3]<=y):
    q=m.new_bool_var('support_wall');m.add(e).only_enforce_if(q);opts.append(q)
   m.add_bool_or(opts)
 m.add_no_overlap_2d(*I);m.add(sum(areas)==w*h)
 fs=[[] for _ in range(4)]
 for r in ss[1:]:
  k=r['key'];a=R[k];b=R[hub];opts=[]
  for i in range(4):
   j=i%2;t=1-j;q=m.new_bool_var('portal');m.add(a[i]==b[(i+2)%4]).only_enforce_if(q)
   # 1.1m direct door with actual allowance; no arbitrary overlap.
   m.add(a[t]+6<=b[t+2]).only_enforce_if(q);m.add(b[t]+6<=a[t+2]).only_enforce_if(q)
   opts.append(q);fs[(i+2)%4].append(q)
  m.add_exactly_one(opts);roles[k]=opts
 occ=[]
 for i,row in enumerate(fs):
  q=m.new_bool_var('used_hub_face');m.add(sum(row)>=1).only_enforce_if(q);m.add(sum(row)==0).only_enforce_if(q.Not());occ.append(q)
 # Require at least 2 hub faces, up to three. No hard two-side orientation; avoid all rooms in one row.
 m.add(sum(occ)>=2);m.add(sum(occ)<=3)
 ext=[]
 for i in range(4):
  j=i%2;t=1-j;q=m.new_bool_var('external_face');m.add(R[hub][i]==(0 if i<2 else [w,h][j])).only_enforce_if(q);m.add(R[hub][t+2]-R[hub][t]>=10).only_enforce_if(q);ext.append(q)
 m.add_bool_or(ext)
 # Break only equal room permutations, no slot positions.
 for a,b in zip([r['key'] for r in ss if r['kind']=='consultation'],[r['key'] for r in ss if r['kind']=='consultation'][1:]):
  m.add(R[a][0]*(h+1)+R[a][1]<=R[b][0]*(h+1)+R[b][1])
 m.minimize(sum(cost));solver=cp.CpSolver();solver.parameters.max_time_in_seconds=seconds;solver.parameters.num_search_workers=4;solver.parameters.random_seed=seed
 st=solver.solve(m);out=dict(kind=kind,seed=seed,domain=[w*STEP,h*STEP],status=solver.status_name(st),seconds=solver.wall_time,hub=hub,specs=ss)
 if st in (cp.OPTIMAL,cp.FEASIBLE):
  out['boxes']={k:[round(solver.value(x)*STEP,6) for x in r] for k,r in R.items()};out['contacts']=[dict(a=k,b=hub,face=next(i for i,q in enumerate(opts) if solver.value(q))) for k,opts in roles.items()]
  out['hub_faces']=[i for i,q in enumerate(ext) if solver.value(q)];out['objective']=solver.objective_value
 (P/f'pod_{kind}_{seed}_{w}_{h}.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print('POD',kind,seed,w,h,out['status'],out['seconds'],flush=True)
if __name__=='__main__':solve(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5]) if len(sys.argv)>5 else 25)
