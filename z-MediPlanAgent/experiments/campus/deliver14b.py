from .formal14b import *
from layout_engine.reservation_proof import InterfaceProof
if __name__=='__main__':
 for j in (1,2):
  out=execute(j,'formal'+str(j))
  f=out['response'][0]['feedback']['structure']
  print(f.get('envelope_status'),f['status'],[(x.get('model'),x.get('guide_limits'))for x in f['conflicts']])
  assert f['conflicts'] and f['binding']==frozen(j)['binding']
  assert f['conflicts'][-1]['graph']==frozen(j)['graph']
  assert f['organization_revision']==j and f['status']==read(work/('budget'+str(j)+'.json'))['status']
  assert out['trials'][0]['errors'] and 'plan'not in out['trials'][0]
 for j in (1,2):
  test=InterfaceProof(setup(j));a=read(work/('fixed'+str(j)+'.json'))
  keys=a['core']
  verify=test.check(keys,j==2,1.1)
  assert verify[0]=='INFEASIBLE'
  for k,(s,t)in a['leave_one_out'].items():
   if s=='UNKNOWN':
    a['leave_one_out'][k]=test.check([z for z in keys if z!=k],j==2,1.8)
  print(j,verify,[k for k,(s,t)in a['leave_one_out'].items()if s!='OPTIMAL'])
  save('certificate'+str(j),dict(included=verify,**a))
 assert sealed()
