"""Second-stage cell partition LNS. Preserve real wall continuity, not fixed room positions."""
import partition as part
from partition import *
from layout_engine.openings import common
from itertools import combinations
import inspect as inspect_module
original_build=part.build
def local_build(p,o,control,ref,trial,style,locked=None):
 style0={'local_generic':'generic','local_case_guided':'case_guided','local_interlock':'interlock_diagnostic'}[style]
 m,R,origin,groups=original_build(p,o,control,ref,trial,style0,None)
 # Every real cell still variable; limited movement is search neighbourhood, not preset arrangement.
 old={('FOY' if k=='$hall' else k):v for k,v in ref['boxes'].items()}
 preserved=0
 for k,b in R.items():
  for i,r in enumerate(b):
   x=round(old[k][i]*10)-origin[i%2]
   m.add(r>=x-25);m.add(r<=x+25)
 # Keep incident literal shared wall orientations only inside a functional group.
 # Geometry adjacency is not authority for a physical opening.
 for a,b in combinations(groups,2):
  if groups[a]!=groups[b]:continue
  w=common(old[a],old[b])
  if not w or w[3]-w[2]<.6:continue
  j=w[0];k=1-j
  if abs(old[a][j+2]-old[b][j])<.001:l,h=a,b
  elif abs(old[b][j+2]-old[a][j])<.001:l,h=b,a
  else:continue
  m.add(R[l][j+2]==R[h][j]);over=max(4,min(10,round((w[3]-w[2])*5)))
  m.add(R[l][k]+over<=R[h][k+2]);m.add(R[h][k]+over<=R[l][k+2]);preserved+=1
 # Existing boundaries can move; exact wall face contacts avoid independent-cell slits.
 print('LNS',style,'wall_relations',preserved,'room_boundary_radius_dm',25,flush=True)
 return m,R,origin,groups
# Preserve first feasible full-hint solution in the actual callback sample, no hand injection of geometry.
src=inspect_module.getsource(part.solver_adapter)
src=src.replace("pool.samples[::-1][:24]","pool.samples[::-1][:48] + pool.samples[:4]")
src=src.replace("style!='generic'","style not in ('generic','local_generic')")
env=dict(part.solver_adapter.__globals__);env['build']=local_build;exec(compile(src,'<joint-partition-local-neighbourhood>','exec'),env)
part.solver_adapter=env['solver_adapter']
for name in ['chain','ring']:
 for style in ['local_generic','local_case_guided','local_interlock']:
  print('START',name,style,flush=True);part.run(name,style,seconds=18)

