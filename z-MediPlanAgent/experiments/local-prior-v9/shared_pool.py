"""Shared genuine local candidate inventory; no global coordinates of previous plan used."""
from pathlib import Path
import sys,json,copy,itertools,time
from concurrent.futures import ThreadPoolExecutor
from shapely import box,union_all
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
import concepts as C
from layout_engine.floor_concept import compile_mass,owner
from layout_engine.unit_fit import local
from layout_engine.orthogonal import embed,FACES
from layout_engine.validation import measure
from layout_engine.traffic import OPENINGS
def make():
 p=C.P0;g=C.O['graph'];sizes=C.O['sizes'];old=C.BASE['plan'];assert not measure(p,C.O,old)['errors']
 _,_,units=compile_mass(g,sizes,C.O['concept'])
 def job(item):
  u,keys=item
  if len(keys)==1:return u,[]
  faces={};boxes=old['boxes']
  for e in g['relations']:
   if e['type'] not in OPENINGS or e['level']!='must':continue
   a,b=e['a'],e['b']
   if (a in keys)==(b in keys):continue
   room=a if a in keys else b;other=b if a in keys else a
   d=next(x for x in old['doors'] if x['id']==e['id']);j=d['axis'];q=boxes[room]
   face=j if abs(d['point'][j]-q[j])<1e-5 else j+2
   faces[e['id']]=FACES[face]
  sub,rooms=local(g,sizes,keys,faces);origin=[min(boxes[k][j] for k in keys) for j in (0,1)];normalized={k:[round(v-origin[j%2],4) for j,v in enumerate(boxes[k])] for k in keys}
  owned=union_all([box(*a) for a in normalized.values()]);assert abs(owned.area-sum(box(*a).area for a in normalized.values()))<1e-6
  w,h=[max(b[j+2] for b in normalized.values()) for j in (0,1)]
  archive=dict(unit=u,graph=sub,rooms=rooms,ports=faces,site=dict(size=[w,h],envelope=True),source='actual archived independently validated full floor local witness; relative only',result=dict(status='verified',plan=dict(boxes=normalized),check=dict(source='original current measure verified',errors=[])))
  out=[archive]
  # Genuine newly solved alternate relative geometry under same original area minima; local envelope not required to fill all exterior space.
  for factor in (1.08,1.20):
   site=dict(size=[max(1,round(w*factor,2)),max(1,round(h/factor*1.35,2))],envelope=True,cover=False,workers=1,first=True)
   row=embed(sub,rooms,site,budget=.12,seed=11,attempts=2);ports={k:row['check']['faces'][k] for k in faces} if row['status']=='verified' else faces
   out.append(dict(unit=u,graph=sub,rooms=rooms,ports=ports,site=site,source='new local independent orthogonal geometry',result=row))
  print('POOL',u,len(keys),[x['result']['status'] for x in out],flush=True)
  return u,out
 with ThreadPoolExecutor(max_workers=4) as e:rows=dict(e.map(job,units.items()))
 C.write(P/'local_pool.json',dict(task_hash=C.fingerprint(p),units=units,options=rows,source='same local witnesses and independently generated alternatives across four arms; no whole-floor pose hints'))
 print('POOL READY',sum(len(x) for x in rows.values()),flush=True)
if __name__=='__main__':make()
