"""Variable shared technical waiting node: two exact connected orthogonal pieces, real diagnostic rooms, not filler."""
from macro import *
from ortools.sat.python import cp_model as cp
def solve(seed,w,h,phase):
 ss=[dict(key='service_hub',kind='traffic',target=18,low=10,high=70,short=3.0),dict(key='service_hub_alt',kind='traffic',target=22,low=10,high=80,short=3.0)]
 for r in case['schedule']:
  if r['key'] in ('s12','s112'):ss.append(dict(key=r['key']+':1',kind=r['kind'],target=r['area'],low=r['min_area'],high=r['max_area'],short=r['mindim']))
 assert len(ss)==4
 m=cp.CpModel();R={};I=[[],[]];areas=[];cost=[];G={}
 for r in ss:
  k=r['key'];b=[m.new_int_var(0,[w,h][j%2],k) for j in range(4)];R[k]=b;dd=[m.new_int_var(1,[w,h][j],k) for j in (0,1)]
  for j in (0,1):m.add(b[j+2]==b[j]+dd[j]);I[j].append(m.new_interval_var(b[j],dd[j],b[j+2],k));m.add(dd[j]>=math.ceil((r['short']+.2)/.3-1e-7))
  a=m.new_int_var(1,100000,'net');m.add_multiplication_equality(a,[3*dd[0]-2,3*dd[1]-2]);m.add(a>=math.ceil(100*(r['low']+.14)));m.add(a<=math.floor(100*r['high']))
  g=m.new_int_var(1,w*h,'area');m.add_multiplication_equality(g,dd);areas.append(g);G[k]=a
  dev=m.new_int_var(0,100000,'dev');m.add_abs_equality(dev,a-round(r['target']*100));cost.append(dev)
  for x,y in itertools.product(range(13 if phase else 26,w,26),range(26,h,26)):
   oo=[]
   for v in (b[0]>=x,b[2]<=x,b[1]>=y,b[3]<=y):
    q=m.new_bool_var('support');m.add(v).only_enforce_if(q);oo.append(q)
   m.add_bool_or(oo)
 m.add_no_overlap_2d(*I);m.add(sum(areas)==w*h);m.add(G['service_hub']+G['service_hub_alt']<=13000)
 # Both public service pieces have a functional destination; path must physically connect via an adequate shared opening.
 con=[]
 for a,b,clear in [('service_hub_alt','service_hub',10),('s12:1','service_hub',6),('s112:1','service_hub_alt',6)]:
  aa,bb=R[a],R[b];opts=[]
  for i in range(4):
   j=i%2;t=1-j;q=m.new_bool_var('contact');m.add(aa[i]==bb[(i+2)%4]).only_enforce_if(q);m.add(aa[t]+clear<=bb[t+2]).only_enforce_if(q);m.add(bb[t]+clear<=aa[t+2]).only_enforce_if(q);opts.append(q)
  m.add_exactly_one(opts);con.append((a,b,opts))
 m.add(R['service_hub'][1]==0);starts=[]
 for x in range(0,w-12,13):
  q=m.new_bool_var('grid_port');m.add(R['service_hub'][0]<=x).only_enforce_if(q);m.add(R['service_hub'][2]>=x+13).only_enforce_if(q);starts.append(q)
 m.add_bool_or(starts);m.minimize(sum(cost));s=cp.CpSolver();s.parameters.num_search_workers=2;s.parameters.max_time_in_seconds=20;s.parameters.random_seed=seed;status=s.solve(m)
 out=dict(kind='TECH',seed=seed,domain=[w*.3,h*.3],status=s.status_name(status),seconds=s.wall_time,hub='service_hub',specs=ss,additional_hubs=['service_hub_alt'])
 if status in (cp.OPTIMAL,cp.FEASIBLE):
  out['boxes']={k:[round(.3*s.value(a),6) for a in b] for k,b in R.items()};out['contacts']=[dict(a=a,b=b,face=next(i for i,q in enumerate(z) if s.value(q))) for a,b,z in con]
 write(P/f'pod_TECH_{seed}_{w}_{h}.json',out);print('TECH TWO',seed,s.status_name(status),flush=True)
if __name__=='__main__':solve(*map(int,sys.argv[1:]))
