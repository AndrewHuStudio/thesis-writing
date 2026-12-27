"""Actual service room partition, including explicit pharmacy-counter relation."""
from pathlib import Path
import sys,inspect
import pods as Q
from local import case
def specs(kind):
 key={'MAIN':'综合服务','TECH':'共享医技','H1':'区域1','H2':'区域2'}[kind]
 rows=[dict(key=r['kind']+':'+str(i+1),kind=r['kind'],target=r['area'],low=r['min_area'],high=r['max_area'],short=r['mindim'],seats=r['minimum_seats'],task_key=r['key']) for r in case['schedule'] if r['group']==key for i in range(r['count'])]
 # vertical core/registration schedule duplicate kind, keep distinct exact task keys.
 for r in rows:r['key']=r['task_key']+':'+r['key'].split(':')[-1]
 return [dict(key='service_hub',kind='traffic',target=22,low=10,high=130,short=3,seats=0),*rows]
src=inspect.getsource(Q.solve);src=src.replace("occ=[]","""if kind=='MAIN':
  a=R[next(r['key'] for r in ss if r['kind']=='pharmacy')];b=R[next(r['key'] for r in ss if r['kind']=='pharmacy_counter')];opts=[]
  for i in range(4):
   j=i%2;t=1-j;q=m.new_bool_var('explicit_pharmacy_counter_contact');m.add(a[i]==b[(i+2)%4]).only_enforce_if(q);m.add(a[t]+6<=b[t+2]).only_enforce_if(q);m.add(b[t]+6<=a[t+2]).only_enforce_if(q);opts.append(q)
  m.add_exactly_one(opts)
 occ=[]""")
env=dict(Q.__dict__);env['specs']=specs;exec(compile(src,'<service-pod>','exec'),env)
if __name__=='__main__':env['solve'](sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]),30)
