import budget as B
from budget import *
import inspect as pyinspect
from unittest.mock import patch
P=Path(__file__).resolve().parent;ref=read(P.parent/'local-prior-v6/compact/ring_three_face_43.json');warm=ref['study']['trials'][0]['plan'];control=ref['study']['trials'][0]['control'];p=TASK;trial=V.contract('ring');trial.update(B.spec[0]);trial['intent']['cell_complex']=dict(line_index_radius=1,line_radius_dm=30);o=ref['topology']['intent']
src=pyinspect.getsource(B.opening_constraints);cut=src[:src.index(' for (a,b,w,x,y),(c,d,v,u,z)')]
mods=[('no_chebyshev',cut),('no_chebyshev_no_extra_grid',cut.replace('m.add_bool_or([q.Not(),far,side])','pass'))]
rows=[]
for tag,source in mods:
 env=dict(B.__dict__);exec(compile(source,'<warm-opening-diagnostic>','exec'),env)
 with patch.object(B,'opening_constraints',env['opening_constraints']):m,R,org,G=B.build(p,o,control,warm,trial,tag)
 m.clear_hints()
 for k,b in R.items():
  a=warm['boxes']['$hall' if k=='FOY' else k]
  for j,v in enumerate(b):m.add(v==round(a[j]*10)-org[j%2])
 s=cp.CpSolver();s.parameters.max_time_in_seconds=8;s.parameters.num_search_workers=6;status=s.solve(m);rows.append(dict(tag=tag,status=s.status_name(status),elapsed=s.wall_time));print(tag,s.status_name(status),flush=True)
 if status in (cp.OPTIMAL,cp.FEASIBLE):break
(P/'opening_warm_diagnostic.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
