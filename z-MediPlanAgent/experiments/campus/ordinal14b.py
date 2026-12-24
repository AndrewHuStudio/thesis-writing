from .frozen14b import *
from layout_engine.site import anchors,approach_face
from layout_engine.orthogonal import separate
from itertools import combinations
from ortools.sat.python import cp_model as cp
def check(d,kept=None,details=False):
 g,sp,un=compile_mass(d['graph'],d['sizes'],d['concept'])
 c=d['concept'];p=d['effective']
 edges={e['id']:e for e in g['relations']}; active=set(g['nodes']);keys=set(edges)
 before={'order/'+a+'/'+b:(a,b,j)for a,b,j in c['form']['spec']['before']}
 outside={'strip/'+e['node']:e for e in c['exterior_uses']if e['use']!='unprogrammed'}
 keys.update(before);keys.update(outside)
 kept=keys if kept is None else set(kept)
 edges={k:e for k,e in edges.items()if k in kept}
 while True:
  rem=set()
  for k in active:
   if any(k in pair[:2]for key,pair in before.items()if key in kept):continue
   if sum(k in (e['a'],e['b'])for e in edges.values())<2:rem.add(k)
  if not rem:break
  active-=rem
  edges={k:e for k,e in edges.items()if not rem.intersection((e['a'],e['b']))}
 m=cp.CpModel()
 rect={k:[m.new_int_var(0,120,k+str(j))for j in range(4)]for k in sorted(active)}
 for k,r in rect.items():
  for i in range(2):m.add(r[i+2]>r[i])
 for x,y in combinations(rect.values(),2):separate(m,[u[j+2]<=v[j]for j in (0,1)for u,v in ((x,y),(y,x))])
 gates={}
 for name,e in edges.items():
  a,b=e['a'],e['b'];x=rect[a]
  if b.startswith('@'):
   i=approach_face(p,b[1:]);j=1-i%2
   t=gates[b[1:]]=m.new_int_var(0,120,name)
   m.add(t>x[j]);m.add(t<x[j+2])
   for k,y in rect.items():
    if k!=a:separate(m,[(y[i]>=x[i]if i<2 else y[i]<=x[i]),y[j+2]<t,y[j]>t])
   continue
  y=rect[b];flags=[]
  for i in range(4):
   j=1-i%2;f=m.new_bool_var('');flags.append(f)
   for z in (x[i]==y[(i+2)%4],x[j+2]>y[j],y[j+2]>x[j]):m.add(z).only_enforce_if(f)
  m.add_bool_or(flags)
 for a,b in combinations(gates,2):
  i=approach_face(p,a);j=1-i%2
  if i==approach_face(p,b):
   u,v=gates[a],gates[b];m.add(u<v if anchors(p)[a][j]<anchors(p)[b][j] else u>v)
 for key,(a,b,j)in before.items():
  if key in kept:m.add(rect[a][j+2]<=rect[b][j])
 for key,e in outside.items():
  if key not in kept or e['node']not in rect:continue
  a=e['node'];x=rect[a];i=e['side'];j=1-i%2
  for k,y in rect.items():
   if k!=a:separate(m,[(y[i]>=x[i]if i<2 else y[i]<=x[i]),(y[i+2]<x[i]if i<2 else y[i-2]>x[i]),y[j+2]<=x[j],x[j+2]<=y[j]])
 s=cp.CpSolver();s.parameters.num_search_workers=1;s.parameters.linearization_level=0;s.parameters.max_deterministic_time=.45
 status=s.status_name(s.solve(m))
 return status,sorted(set(edges)|(kept&(set(before)|set(outside)))),len(active),({k:[s.value(v)for v in x]for k,x in rect.items()}if details and status=='OPTIMAL'else {})
if __name__=='__main__':
 for j in (1,2):
  d=setup(j)
  stat,keys,n,w=check(d);trace=[]
  print(j,stat,n,keys)
  if stat=='INFEASIBLE':
   for key in keys[:]:
    if key not in keys:continue
    s,kk,nn,_=check(d,set(keys)-{key});trace.append((key,s,nn))
    if s=='INFEASIBLE':keys=kk
   print('core',keys);print('minimal',[(key,check(d,set(keys)-{key})[0])for key in keys])
  else:
   for fam in ['order','strip','gate']:
    print(fam,check(d,[k for k in keys if not k.startswith(fam)])[0])
  save('ordinal'+str(j),dict(status=stat,keys=keys,trace=trace))
