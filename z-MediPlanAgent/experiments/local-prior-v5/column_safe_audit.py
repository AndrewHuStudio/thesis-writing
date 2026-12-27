from pathlib import Path
import json,math
from shapely import box
P=Path(__file__).resolve().parent/'pressure'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
out={}
for path in P.glob('column_safe_*.json'):
 if path.name=='column_safe_audit.json':continue
 r=read(path)
 if 'readback' not in r:out[path.stem]=dict(errors=r.get('errors'));continue
 proof=r['readback']['cell_complex'];old=r['reference_plan']['boxes'];pl=r['study']['trials'][0]['plan'];task=r['task'];origin=proof['origin'];ax=proof['original_axis'];rad=proof['index_radius'];sr=r['contract']['intent']['cell_complex'].get('line_radius_dm',25);pitch=75
 candidate_count=actual_intersections=0;minmargin=float('inf');maxover=0
 for k,room in task['rooms'].items():
  bb=old[k];idx=[ax[i%2].index(round(bb[i]*10)-origin[i%2]) for i in range(4)]
  lo=[max(0,idx[i]-rad) for i in range(4)];hi=[min(len(ax[i%2])-1,idx[i]+rad) for i in range(4)]
  lower=[max(0,ax[j][lo[j]]-sr) for j in range(2)]
  upper=[min(ax[j][-1],ax[j][hi[j+2]]+sr) for j in range(2)]
  poss=[[i*pitch for i in range(math.floor(ax[j][-1]/pitch)+1) if lower[j]-2<=i*pitch<=upper[j]+2] for j in range(2)]
  cand={(x,y) for x in poss[0] for y in poss[1]};candidate_count+=len(cand)
  net=box(*pl['boxes'][k]).buffer(-.1,join_style='mitre')
  for x,y in pl['columns']:
   if net.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8:
    actual_intersections+=1;point=(round(x*10)-origin[0],round(y*10)-origin[1]);assert point in cand,(k,point,cand)
  actual=r['readback']['check']['clear'][k];minmargin=min(minmargin,actual-room['area']);maxover=max(maxover,actual-room['cap'])
 assert candidate_count==proof['column_safe_possible_posts'];assert minmargin>=-.001 and maxover<=.001
 out[path.stem]=dict(candidate_room_post_pairs=candidate_count,actual_intersecting_pairs=actual_intersections,all_actual_post_intersections_covered=True,min_clear_area_margin_m2=minmargin,maximum_cap_excess_m2=maxover)
(P/'column_safe_audit.json').write_text(json.dumps(out,indent=2),encoding='utf8');print(out)


