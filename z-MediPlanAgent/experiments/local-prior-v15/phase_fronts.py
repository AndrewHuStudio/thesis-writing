import sys,inspect
import pods as Q
from local import case
kind,seed,w,h,phase=sys.argv[1:];w,h,phase=int(w),int(h),int(phase)
def specs(k):
 if k!='TECH':return Q.specs(k)
 rows=[dict(key=r['key']+':'+str(i+1),kind=r['kind'],target=r['area'],low=r['min_area'],high=r['max_area'],short=r['mindim'],seats=r['minimum_seats']) for r in case['schedule'] if r['kind'] in ('imaging','laboratory') and r['key'] in ('s12','s112') for i in range(r['count'])]
 assert len(rows)==2
 return [dict(key='service_hub',kind='traffic',target=22,low=10,high=130,short=3,seats=0),*rows]
src=inspect.getsource(Q.solve).replace('range(26,w,26)',f'range({13 if phase else 26},w,26)')
src=src.replace("m.add_bool_or(ext)","""m.add_bool_or(ext)
 m.add(R[hub][1]==0)
 starts=[]
 for x in range(0,w-12,13):
  q=m.new_bool_var('public_port_grid')
  m.add(R[hub][0]<=x).only_enforce_if(q);m.add(R[hub][2]>=x+13).only_enforce_if(q)
  starts.append(q)
 m.add_bool_or(starts)""")
env=dict(Q.__dict__);env['specs']=specs;exec(compile(src,'<phase-aware-public-frontage>','exec'),env)
env['solve'](kind,int(seed),w,h,25)
