"""Identify exactly why v6 valid warm geometry is rejected by model hints."""
from pathlib import Path
import copy,json
from unittest.mock import patch
import budget as B
from budget import *
P=Path(__file__).resolve().parent
ref=read(P.parent/'local-prior-v6/compact/ring_three_face_43.json');warm=ref['study']['trials'][0]['plan'];control=ref['study']['trials'][0]['control'];p=TASK;trial=V.contract('ring');trial.update(B.spec[0]);trial['intent']['cell_complex']=dict(line_index_radius=1,line_radius_dm=30);o=ref['topology']['intent']
result=[]
for tag,remove in [('all_no_hints',None),('no_opening_extra','opening_constraints'),('no_width_extra','widths')]:
 if remove=='opening_constraints':ctx=patch.object(B,'opening_constraints',lambda *args:None)
 elif remove=='widths':ctx=patch.dict(B.J.v6,{'widths':lambda *args:None})
 else:ctx=patch.object(B,'orig',B.orig)
 with ctx:m,R,org,G=B.build(p,o,control,warm,trial,tag)
 m.clear_hints()
 for k,b in R.items():
  a=warm['boxes']['$hall' if k=='FOY' else k]
  for j,v in enumerate(b):m.add(v==round(a[j]*10)-org[j%2])
 s=cp.CpSolver();s.parameters.max_time_in_seconds=8;s.parameters.num_search_workers=6;status=s.solve(m)
 result.append(dict(tag=tag,status=s.status_name(status),elapsed=s.wall_time));print('HINT',tag,s.status_name(status),flush=True)
 if status in (cp.OPTIMAL,cp.FEASIBLE):break
(P/'warm_diagnostic.json').write_text(json.dumps(result,indent=2),encoding='utf8')
