"""Reduced but exact pod sizes, jointly constrained cell exterior connectivity, structural phase and real paths."""
from pathlib import Path
import inspect,sys
import macro as M
import jointpath as J
from macro import *
# Earlier phase touched setback after shell; inset structural origin by 0.3m before any revised candidate construction.
M.O=(5.3,5.3)
def good_local(v,a,b):
 g=M.room_rect(v,a,b);cols=[]
 for i,j in itertools.product(range(0,M.NX+1,2),range(0,M.NY+1,2)):
  x,y=M.O[0]+i*M.Q,M.O[1]+j*M.Q;cols.append((x,y))
 if not M.support_ok(g):return False
 for e in v['contacts']:
  w=common(g[e['a']],g[e['b']])
  if not w:return False
  j,c,lo,hi=w;space=.55+.24
  if hi-lo<2*space-1e-7:return False
  opts=[lo+space+(hi-lo-2*space)*i/20 for i in range(21)]
  if not any(all(abs(p[j]-c)>=.65-1e-7 or abs(p[1-j]-t)>=.81-1e-7 for p in cols) for t in opts):return False
 return True
oldvariants=M.variants
def variants(k):
 rows=oldvariants(k)
 if k in ('S','B'):
  small=min(r['domain'][0]*r['domain'][1] for r in rows);rows=[r for r in rows if abs(r['domain'][0]*r['domain'][1]-small)<.001]
 return rows
M.variants=variants
# Recompile original same candidate builder, upgrading only structural feasibility screen.
src=inspect.getsource(M.candidates).replace('support_ok(room_rect(v,a,b))','good_local(v,a,b)')
env=dict(M.__dict__);env['good_local']=good_local;exec(compile(src,'<physical-candidate-screen>','exec'),env)
def add_connected(m,known,court,occup,route=None):
 # All positive-area unassigned cells must be connected to real exterior via strictly descending ranks.
 # This is a joint solver constraint, not a repair/filled drawing; known court is independently protected.
 active=GRID-known-court;out={};rank={}
 for c in active:
  q=m.new_bool_var('outside');expr=sum(occup.get(c,[]))+(route.get(c,0) if route else 0);m.add(expr+q==1);out[c]=q;rank[c]=m.new_int_var(0,len(active),'exterior_rank')
 for c,q in out.items():
  if c[0] in (0,NX-1) or c[1] in (0,NY-1):m.add(rank[c]==0).only_enforce_if(q);continue
  flags=[]
  for n in neighbors(c):
   if n not in out:continue
   z=m.new_bool_var('outside_parent');m.add_implication(z,q);m.add_implication(z,out[n]);m.add(rank[n]<rank[c]).only_enforce_if(z);flags.append(z)
  m.add_bool_or([q.Not(),*flags])
def newskel(kind):
 if kind!='dual':return J.newskel(kind)
 p=set();tags={};court=set()
 def add(ss,tag='street'):
  p.update(ss)
  for x in ss:tags[x]=tag
 add(cells(16,3,4,5),'lobby');add(cells(17,8,1,4))
 add(cells(5,11,27,1));add(cells(17,12,1,10));add(cells(5,22,27,1))
 add(cells(5,10,3,2),'hub1');add(cells(29,21,3,2),'hub2')
 return p,tags,court
src2=inspect.getsource(J.run)
src2=src2.replace("public,tags,court=newskel(kind);cand={k:candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')}","public,tags,court=newskel(kind);cand={k:screened_candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')}")
src2=src2.replace("out=dict(kind=kind,seed=seed,scope=","out=dict(kind=kind,seed=seed,origin=M.O,scope=")
src2=src2.replace("m.minimize(sum(cost))","add_connected(m,public,court,occ);m.minimize(sum(cost))")
src2=src2.replace("sm.add(sum(rv.values())<=limit);sm.minimize","sm.add(sum(rv.values())<=limit);add_connected(sm,used,court,soc,rv);sm.minimize")
src2=src2.replace("f'jointpath_{kind}_{seed}.json'","f'connected_{kind}_{seed}.json'")
src2=src2.replace("max_time_in_seconds=25","max_time_in_seconds=45").replace("max_time_in_seconds=20","max_time_in_seconds=35")
src2=src2.replace("for attempt in range(2):","for attempt in range(2):")
ns=dict(J.__dict__);ns.update(newskel=newskel,screened_candidates=env['candidates'],M=M,add_connected=add_connected);exec(compile(src2,'<connected-structure>','exec'),ns)
if __name__=='__main__':ns['run'](sys.argv[1],int(sys.argv[2]))
