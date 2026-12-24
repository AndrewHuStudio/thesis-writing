from .frozen14b import *
from layout_engine.reservation_proof import explain,InterfaceProof
from time import perf_counter
if __name__=='__main__':
 for j in (1,2):
  d=setup(j);t=perf_counter()
  proof=explain(d)
  print(j,round(perf_counter()-t,2),proof)
  save('proof'+str(j),proof)
  prob=InterfaceProof(d)
  core=read(work/'ordinal1.json')['keys'] if j==1 else read(work/'narrow.json')['keys']
  core=[next(x for x in prob.controls(j==2)if x.startswith(k.replace("cap/","envelope/").replace("size","short").replace("plate/","wing/")))for k in core]
  print('core',j,prob.check(core,j==2,1.1))
  tr={}
  for k in core:
   tr[k]=prob.check([x for x in core if x!=k],j==2,.48)
  print('failures',[(k,s)for k,(s,t) in tr.items()if s!='OPTIMAL'])
  save('fixed'+str(j),dict(core=core,leave_one_out=tr))
