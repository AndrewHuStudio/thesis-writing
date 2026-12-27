"""Follow-up stability diagnostic: column-aware lower/upper net area in CP, no target-specific tuning."""
from pathlib import Path
import sys,json,math
P=Path(__file__).resolve().parent;sys.path.insert(0,str(P))
import pressure as Q
import cell_partition as C
from cell_partition import *
# Pressure protocol is immutable; separate follow-up result names and same 30+2 budget.
P5=Path(__file__).resolve().parent;OUT=P5/'pressure'
def col_safe_build(p,o,control,ref,trial,style,locked=None):
 m,R,origin,G=C.add_complex(p,o,control,ref,trial,style,locked)
 meta=m._cell_meta;ax=meta['original_axis'];I=meta['index_vars'];pitch=round(control['pitch']*10);radius=trial['intent']['cell_complex'].get('line_radius_dm',25)
 npost=0
 for k,r in p['rooms'].items():
  b=R[k];idx=I[k];mins=[];maxs=[]
  for j in range(2):
   lo=idx[j].proto.domain[0];hi=list(idx[j+2].proto.domain)[-1]
   mins.append(max(0,ax[j][lo]-radius));maxs.append(min(ax[j][-1],ax[j][hi]+radius))
  possible=[[i*pitch for i in range(math.floor(ax[j][-1]/pitch)+1) if mins[j]-2<=i*pitch<=maxs[j]+2] for j in range(2)]
  # Exact cm² intersection with all potentially intersecting fixed grid column posts.
  # Conservative for absent exterior columns: we assume a post exists even if its center is outside the final occupied mask.
  loss=[]
  for x,y in itertools.product(*possible):
   widths=[]
   for j,c in enumerate([x,y]):
    a=m.new_int_var(-100000,100000,'post_intersection_lo');z=m.new_int_var(-100000,100000,'post_intersection_hi')
    m.add_max_equality(a,[10*b[j]+10,10*c-18]);m.add_min_equality(z,[10*b[j+2]-10,10*c+18])
    delta=m.new_int_var(-100000,100000,'post_intersection_delta');m.add(delta==z-a);w=m.new_int_var(0,36,'post_intersection_width');m.add_max_equality(w,[delta,0]);widths.append(w)
   a=m.new_int_var(0,1296,'post_cm2');m.add_multiplication_equality(a,widths);loss.append(a);npost+=1
  raw=m.new_int_var(0,ax[0][-1]*ax[1][-1],'axis_net_dm2')
  ds=[m.new_int_var(1,ax[j][-1],'room_net_dimension_dm') for j in range(2)]
  for j in range(2):m.add(ds[j]==b[j+2]-b[j]-2)
  m.add_multiplication_equality(raw,ds)
  minimum=math.ceil(max(r['area'],r.get('minimum',0))*10000-1e-6)
  cap=math.floor(r['cap']*10000+1e-6)
  # Full raw net cap is conservative; actual clear cannot exceed it.
  m.add(100*raw-sum(loss)>=minimum);m.add(100*raw<=cap)
 m._cell_meta['column_safe_possible_posts']=npost
 print('COLUMN SAFE',npost,'candidate room-post intersections',flush=True)
 return m,R,origin,G
env=dict(C.ENV);env['build']=col_safe_build
exec(compile(C.S,'<cell-complex-column-safe>','exec'),env)
cold_env=dict(env); cold_src=C.S.replace('hs=hint.solve(m);full=hs in (cp.OPTIMAL,cp.FEASIBLE)','m.clear_hints();hs=cp.UNKNOWN;full=False');exec(compile(cold_src,'<cell-column-safe-cold>','exec'),cold_env)
Q.adapter=lambda cold:cold_env['solver_adapter'] if cold else env['solver_adapter']
if __name__=='__main__':
 for uid in ['chain_seed43','ring_cold44','new24_ring']:
  r=dict(next(x for x in Q.plan if x['id']==uid));r['id']='column_safe_'+uid
  print('START',r,flush=True);Q.run(r)





