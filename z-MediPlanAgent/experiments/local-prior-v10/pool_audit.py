"""Audit the entire stored CP pool by actual geometry enclosure, not only latest solution callbacks."""
from pathlib import Path
import json,sys,math
import unified as U
P=Path(__file__).resolve().parent
def run(seed):
 path=P/f'dynamic_seed{seed}.json'
 if not path.exists():return
 r=U.read(path);seen=set();rows=[]
 for i,v in enumerate(r.get('solutions_geometry',[])):
  key=U.fingerprint(v['boxes'])
  if key in seen:continue
  seen.add(key);pl=dict(boxes=v['boxes'],doors=[x|dict(kind='entry') for x in v['doors'] if x['kind']=='interface'],pitch=U.C['pitch'],courts=[])
  try:
   e=U.enclosure(pl);g=e['unassigned_m2']+sum(e['wall_cavities_m2']);rows.append(dict(index=i,objective=v['objective'],residual=e['unassigned_m2'],wall_cavities=e['wall_cavities_m2'],axis_holes=e['axis_holes'],shell=e['shell_m2'],score=g,geometry_id=key))
  except Exception as exc:rows.append(dict(index=i,error=str(exc),score=1e9))
 rows.sort(key=lambda x:(x['score'],x.get('objective',1e20)));print('FULL POOL',seed,len(rows),'min',rows[:5],flush=True)
 out=dict(seed=seed,count=len(rows),all=rows,actual_zero=[x for x in rows if x['score']<=.001 and x.get('axis_holes')==0],reviews=[])
 # If any exact no-residual candidates exist, use actual original structural solver and strict review;
 # otherwise preserve the best actual geometry and report the remaining residual (do not claim pass).
 for x in out['actual_zero'][:8]:
  v=r['solutions_geometry'][x['index']]
  try:row=U.actual_review(v['boxes'],v['doors'],seed);out['reviews'].append(dict(index=x['index'],candidate=v,review=row));print('FULL STRICT',seed,x['index'],row['errors'],row.get('complete_errors'),flush=True)
  except Exception as exc:out['reviews'].append(dict(index=x['index'],error=str(exc)))
  if out['reviews'][-1].get('review',{}).get('complete_errors')==[]:out['accepted']=x['index'];break
 U.write(f'pool_audit{seed}.json',out)
if __name__=='__main__':
 for s in (42,43):run(s)
