"""All zero-residual stored candidates: actual joint structural/core audit, no new room solve."""
from pathlib import Path
import time,json,copy
import unified as U
import core_structure_corrected as K
P=Path(__file__).resolve().parent;full=U.read(P/'continuation_full_pool.json');out=dict(scope='all zero residual unique candidates from two fixed continuation runs; original actual structural solve with movable core domain; no new room optimisation',records=[])
for rec in full:
 r=U.read(P/(rec['name']+'.json'));seed=r['scenario']['seed']
 for z in sorted(rec['zero'],key=lambda q:q['objective']):
  v=r['solutions_geometry'][z['index']];started=time.monotonic();row=dict(run=rec['name'],index=z['index'],geometry_id=z['geometry_id'])
  try:
   q=K.actual_review(v['boxes'],v['doors'],seed);row.update(review=q);print('ALL STRUCTURE',rec['name'],z['index'],q.get('errors'),q.get('complete_errors'),flush=True)
  except Exception as exc:row['error']=type(exc).__name__+': '+str(exc);print('ALL STRUCTURE ERROR',rec['name'],z['index'],row['error'],flush=True)
  row['elapsed']=round(time.monotonic()-started,3);out['records'].append(row);U.write('all_zero_structure_corrected.json',out)
  if row.get('review',{}).get('complete_errors')==[]:
   out['accepted']=dict(run=rec['name'],index=z['index'],actual_candidate=v);U.write('all_zero_structure_corrected.json',out);raise SystemExit(0)

