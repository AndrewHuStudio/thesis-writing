"""Topology-preserving simultaneous shared-line partition, after unrestricted and local probes."""
import partition as part
from partition import *
import inspect as inspect_module
from layout_engine.openings import common
BASE_BUILD=part.build
def line_build(p,o,control,ref,trial,style,locked=None):
 m,R,origin,groups=BASE_BUILD(p,o,control,ref,trial,'generic',None)
 old={('FOY' if k=='$hall' else k):v for k,v in ref['boxes'].items()}
 # Actual shared wall lines become common global variables. No room fixed to coordinates.
 # Preserve partial order of the original legal division, permit zero-width residual line collapse.
 for j in [0,1]:
  by=defaultdict(list)
  for k,b in R.items():
   for i in [j,j+2]:by[round(old[k][i]*10)].append(b[i])
  keys=sorted(by);last=None
  for x in keys:
   z=by[x][0]
   for q in by[x][1:]:m.add(q==z)
   if last is not None:m.add(z>=last)
   last=z
 # Existing non-door incidence is preserved by shared line ordering rather than creating access edges.
 # Case-informed public interface frontage reward, based on long route/loop continuity observations.
 if style=='line_case_guided':
  bonus=[]
  for a,b in o['links']:
   w=common(old[a],old[b]);assert w
   axis=w[0];i=1-axis;A,B=R[a],R[b]
   left=m.new_int_var(0,800,'interface_lo');right=m.new_int_var(0,800,'interface_hi')
   m.add_max_equality(left,[A[i],B[i]]);m.add_min_equality(right,[A[i+2],B[i+2]])
   length=m.new_int_var(29,800,'interface_length');m.add(length==right-left)
   cap=m.new_int_var(0,60,'front_reward');m.add_min_equality(cap,[length,60]);bonus.append(cap)
  obj=m.proto.objective
  cost=sum(int(c)*m.get_int_var_from_proto_index(v) for v,c in zip(obj.vars,obj.coeffs))
  m.minimize(cost-4*sum(bonus))
 print('LINE',style,'global x/y shared coordinates',flush=True)
 return m,R,origin,groups
src=inspect_module.getsource(part.solver_adapter)
src=src.replace('pool.samples[::-1][:24]','pool.samples[::-1][:48] + pool.samples[:4]').replace("style!='generic'","style not in ('generic','line_generic','line_case_guided')")
env=dict(part.solver_adapter.__globals__);env['build']=line_build;exec(compile(src,'<global-shared-line-partition>','exec'),env)
part.solver_adapter=env['solver_adapter']
if __name__=='__main__':
 for name in ['chain','ring']:
  for style in ['line_generic','line_case_guided']:
   print('START',name,style,flush=True);part.run(name,style,seconds=18)

