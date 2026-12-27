"""V10b: adaptive whole-floor boundary cells, compressed exact exterior reachability.
All task/room/opening/structural checks remain unchanged; no fixed asserted filling of each gap."""
from pathlib import Path
import sys,inspect,json,itertools,math
from collections import deque,defaultdict
import unified as U
P=Path(__file__).resolve().parent
src=inspect.getsource(U.build)
a=src.index(' # Exactly one occupied room');b=src.index(' # Door contact is solved')
block='''
 # Variable ownership at the external edge and at old residuals. Interior away from the boundary remains occupied;
 # room dimensions everywhere still share globally variable axis coordinates.
 nx,ny=len(ax[0])-1,len(ax[1])-1
 def near(i,j):return [(a,b) for a,b in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)) if (a,b) in cats]
 original_out={z for z,k in cats.items() if k=='outside'}
 boundary={z for z,k in cats.items() if any(cats[q]!=k for q in near(*z))}
 # Two-cell neighborhood with original gap cells explicitly dynamic.
 dyn=set(boundary)
 for z in list(boundary):dyn.update(near(*z))
 dyn.update(z for z,k in cats.items() if k=='inside' and z not in owners)
 # Only candidate owner membership matters, individual rooms stay rectangles with whole-floor shared coordinates.
 inside={};outside={};counts=0
 for (i,j),kind in cats.items():
  candidates=[]
  for k in R:
   a=spanmember.get((k,0,i));b=spanmember.get((k,1,j))
   if a is None or b is None:continue
   candidates.append(AND(m,[a,b],'cell_owner'));counts+=1
  if (i,j) in dyn:
   q=m.new_bool_var('inside_choice');m.add(sum(candidates)==q);m.add_hint(q,(i,j) in owners);inside[i,j]=q;outside[i,j]=q.Not()
  else:
   q=m.new_constant(int(kind=='inside'));m.add(sum(candidates)==q);inside[i,j]=q
 # Compress fixed outside into connected components; connectivity of the potential exterior exact on positive shared cells.
 static=original_out-dyn;comp={};components=[]
 while static:
  root=static.pop();seen={root};todo=deque([root]);ident=len(components)
  while todo:
   x=todo.popleft();comp[x]=ident
   for z in near(*x):
    if z in static:static.remove(z);seen.add(z);todo.append(z)
  components.append(seen)
 rank={z:m.new_int_var(0,len(dyn)+len(components),'exterior_rank') for z in dyn}
 cr=[m.new_int_var(0,len(dyn)+len(components),'component_rank') for s in components]
 for i,zs in enumerate(components):
  if any(a in (0,nx-1) or b in (0,ny-1) for a,b in zs):m.add(cr[i]==0);continue
  m.add(cr[i]>=1);opts=[]
  for q in sorted({v for z in zs for v in near(*z) if v in dyn}):
   f=m.new_bool_var('component_parent');m.add_implication(f,outside[q]);m.add(rank[q]<cr[i]).only_enforce_if(f);opts.append(f)
  m.add_bool_or(opts)
 for z in dyn:
  i,j=z;q=outside[z]
  if i in (0,nx-1) or j in (0,ny-1):m.add(rank[z]==0).only_enforce_if(q);continue
  m.add(rank[z]>=1).only_enforce_if(q);opts=[]
  for v in near(*z):
   if v in dyn:
    f=m.new_bool_var('outside_parent');m.add_implication(f,q);m.add_implication(f,outside[v]);m.add(rank[v]<rank[z]).only_enforce_if(f);opts.append(f)
   elif v in comp:
    f=m.new_bool_var('component_parent');m.add_implication(f,q);m.add(cr[comp[v]]<rank[z]).only_enforce_if(f);opts.append(f)
  m.add_bool_or([q.Not(),*opts])
 # Exact exposed perimeter: all axes strictly positive, each boundary length occurs on one owned cell face.
 per=[]
 for (i,j),z in inside.items():
  for dim,sign in itertools.product((0,1),(-1,1)):
   q=(i+sign,j) if dim==0 else (i,j+sign);peer=inside.get(q,m.new_constant(0));f=AND(m,[z,peer.Not()],'exposed')
   vv=m.new_int_var(0,1300,'boundary_dm');m.add(vv==wide[1-dim][(i,j)[1-dim]]).only_enforce_if(f);m.add(vv==0).only_enforce_if(f.Not());per.append(vv)
 shell=m.new_int_var(0,100000000,'shell_cm2');m.add(shell==100*sum(gross)+160*sum(per)+1024);m.add(shell<=2550*10000);m.add(shell>=1450*10000);dev=m.new_int_var(0,100000000,'shell_target');m.add_abs_equality(dev,shell-2434*10000);dm=m.new_int_var(0,10000,'shell_deviation_m2');m.add(10000*dm>=dev);cost.append(16*dm)
 from layout_engine.form_intent import constrain as form_constrain
 form_constrain(m,R,C)
 print('DYNAMIC DOMAIN',len(dyn),'static exterior components',len(components),flush=True)
'''
src=src[:a]+block+src[b:]
src=src.replace('return m,R,I,L,cats,doors,shell,per,active,ax','return m,R,I,L,inside,doors,shell,per,active,ax')
env=dict(U.__dict__);exec(compile(src,'<dynamic-domain-medium>','exec'),env)
src2=inspect.getsource(U.run).replace("out.update(solver_status=solver.status_name(status),solutions=len(pool.rows),active_rooms=sorted(active),original_axes=ax,categories=[[i,j,k] for (i,j),k in cats.items()],seconds_solve=solver.wall_time)","out.update(solver_status=solver.status_name(status),solutions=len(pool.rows),active_rooms=sorted(active),original_axes=ax,seconds_solve=solver.wall_time)")
src2=src2.replace("perimeter=sum(self.value(q) for q in per)/10,lines=","perimeter=sum(self.value(q) for q in per)/10,categories=[[i,j,'inside' if self.value(z) else 'outside'] for (i,j),z in cats.items()],lines=")
exec(compile(src2,'<dynamic-domain-runner>','exec'),env)
spec=[dict(id='dynamic_seed42',seed=42,radius_dm=35,index_radius=2,seconds=100),dict(id='dynamic_seed43',seed=43,radius_dm=40,index_radius=3,seconds=100)]
U.write('adaptive_protocol.json',dict(scenarios=spec,change='actual exterior may change near footprint boundary and residual gaps; compressed exact outside reachability across static components and dynamic cells; strict positive shared lines; all original task/function/structure checks unchanged',rationale='first fixed-mask model mathematically infeasible, unconstrained additional pocket filling not architectural requirement'))
if __name__=='__main__':
 for r in spec:env['run'](r)
