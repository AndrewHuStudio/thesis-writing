from .frozen14b import *
from layout_engine.site import domain,anchors,approach_face
from layout_engine.orthogonal import separate,contact,dimensions
from layout_engine.parcel import Parcel
from layout_engine.handoff11 import strip
from itertools import combinations
from math import ceil
from ortools.sat.python import cp_model as cp
def check(d,kept=None,budget=.45,details=False,leaves=False):
 g,sp,un=compile_mass(d['graph'],d['sizes'],d['concept'])
 c=d['concept'];p=d['effective'];spec=c['form']['spec']
 edges={e['id']:e for e in g['relations']}; active=set(g['nodes']);keys=set(edges)
 before={'order/'+a+'/'+b:(a,b,j)for a,b,j in spec['before']}
 outside={'strip/'+e['node']:e for e in c['exterior_uses']if e['use']!='unprogrammed'}
 keys.update(before);keys.update(outside)
 keys.update('axis/'+k for k in c['orientation'])
 keys.update('plate/'+k for k,_,_ in spec['plate'])
 keys.update('depth/'+k for k in spec['depth'])
 keys.update(['span','size','aspect','parcel','arrival','front','dirty']);keys.update('cap/'+k for k in un)
 kept=keys if kept is None else set(kept)
 edges={k:e for k,e in edges.items()if k in kept}
 while not leaves:
  rem=set()
  for k in active:
   if any(k in pair[:2]for key,pair in before.items()if key in kept):continue
   if sum(k in (e['a'],e['b'])for e in edges.values())<2:rem.add(k)
  if not rem:break
  active-=rem
  edges={k:e for k,e in edges.items()if not rem.intersection((e['a'],e['b']))}
 m=cp.CpModel()
 shape=domain(p); parcel=Parcel(shape,.24);top=max(round(10*a)for a in shape.bounds)
 def var(name):return m.new_int_var(-2*top,2*top,name)
 rect={k:[var(k+str(j))for j in range(4)]for k in sorted(active)}
 for k,r in rect.items():
  w,h=[r[j+2]-r[j]for j in (0,1)]
  m.add(w>=1);m.add(h>=1)
  if 'size'in kept:
   t=sp[k];mn=ceil(10*t['short']-1e-7)+2
   m.add(w>=mn);m.add(h>=mn)
   if 'aspect'in kept:
    for a,b in [(w,h),(h,w)]:m.add((a-2)*100<=(b-2)*round(100*t['aspect']))
   if 'cap/'+k in kept:
    mx=2+int(100*t['cap']+1e-7)//(mn-2)
    m.add(w<=ceiling);m.add(h<=ceiling)
  if 'parcel'in kept:parcel.contain(m,r)
  if 'span'in kept and k in c['clear_span']:separate(m,[w<=round(c['pitch']*10)+4,h<=round(c['pitch']*10)+4])
  if 'axis/'+k in kept:
   j=c['orientation'][k]
   m.add(r[j+2]-r[j]>=round(10*c['min_length'][k]))
   m.add(r[j+2]-r[j]>=r[3-j]-r[1-j])
 for x,y in combinations(rect.values(),2):separate(m,[u[j+2]<=v[j]for j in (0,1)for u,v in ((x,y),(y,x))])
 gates={}
 for name,e in edges.items():
  a,b=e['a'],e['b'];x=rect[a]
  if b.startswith('@'):
   i=approach_face(p,b[1:]);j=1-i%2
   t=gates[b[1:]]=var(name)
   margin=ceil(e.get('width',1.1)*5)+(11 if b=='@main'else 6)
   m.add(t>=x[j]+margin);m.add(t<=x[j+2]-margin)
   for k,y in rect.items():
    if k!=a:separate(m,[(y[i]>=x[i]if i<2 else y[i]<=x[i]),y[j+2]<=t-margin,y[j]>=t+margin])
   if 'arrival'in kept:
    v=10*anchors(p)[b[1:]][j];m.add(t>=ceil(v-175-1e-7));m.add(t<=int(v+175+1e-7))
   continue
  contact(m,e,rect,{},[top,top],{},[],1)
 for a,b in combinations(gates,2):
  i=approach_face(p,a);j=1-i%2
  if i==approach_face(p,b):
   u,v=gates[a],gates[b];m.add(u+55<=v if anchors(p)[a][j]<anchors(p)[b][j] else u>=v+55)
 for key,(a,b,j)in before.items():
  if key in kept:m.add(rect[a][j+2]<=rect[b][j])
 for key,e in outside.items():
  if key not in kept or e['node']not in rect:continue
  a=e['node'];x=strip(rect[a],e)
  if 'parcel'in kept:Parcel(shape,0).contain(m,x)
  for k,y in rect.items():
   if k!=a:separate(m,[u[j+2]<=v[j]for j in (0,1)for u,v in ((x,y),(y,x))])
 for a,j,n in spec['plate']:
  if 'plate/'+a in kept and a in rect:
   for k,r in rect.items():
    m.add(r[j+2]<=rect[a][j+2]+round(n*c['pitch']*10));m.add(r[j]>=rect[a][j]-round(n*c['pitch']*10))
 for a,(j,n)in spec['depth'].items():
  if 'depth/'+a in kept and a in rect:
   for k in c['form']['fronts'][a]:
    if k in rect:
     r=rect[k];m.add(r[j+2]<=rect[a][j+2]+round(n*c['pitch']*10));m.add(r[j]>=rect[a][j]-round(n*c['pitch']*10))
 if 'front'in kept and 'HALL'in rect:
  from layout_engine.joint_search import entry_limits
  entry_limits(m,rect,c)
 if 'dirty'in kept and 'main'in gates and 'BK_WASTE'in rect:
  r=rect['BK_WASTE'];x=[rect['HALL'][0],gates['main']]
  separate(m,[t for j in (0,1)for t in (x[j]-r[j+2]>=48,r[j]-x[j]>=48)])
 s=cp.CpSolver();s.parameters.num_search_workers=1;s.parameters.linearization_level=0;s.parameters.max_deterministic_time=budget
 status=s.status_name(s.solve(m))
 return status,sorted((kept-set(e['id'] for e in g['relations'])|set(edges)) - {'cap/'+k for k in un if k not in active}),len(active),({k:[s.value(v)for v in x]for k,x in rect.items()}if details and status=='OPTIMAL'else {})



if __name__=='__main__':
 d=setup(2);ks=read(work/'types2.json')
 kk=[k for k in read(work/'metric2.json')['keys'] if not k.startswith(('plate','size'))]+['size','cap/_CARE_CARE05_0','plate/SUH']
 ceiling=83
 cases=[]
 for t in (83,110,150,200,250,300):
  ceiling=t
  s,_,_,w=check(d,kk,.65,True);print('t',t,s)
  cases.append(dict(t=t,status=s,positions=w))
  if s=='OPTIMAL':break
 ceiling=83
 if cases[0]['status']!='INFEASIBLE':
  kk=read(work/'ordinal2.json')['keys']+['arrival','plate/SUH','size','cap/_CARE_CARE05_0']
  print('expanded',check(d,kk,.65)[0])
 keys=kk
 for key in sorted(keys,key=lambda k:(not k.startswith(('plate','strip','order','L11','L80','L12','L4','L81','L58')),k)):
  if key not in keys:continue
  s,rr,n,_=check(d,set(keys)-{key},.31);print('remove',key,s)
  if s=='INFEASIBLE':keys=rr
 print('final',keys,check(d,keys,.8)[0])
 save('narrow',dict(cases=cases,keys=keys))
