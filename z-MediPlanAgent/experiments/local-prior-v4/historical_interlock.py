from pathlib import Path
from itertools import combinations
import json
from shapely.geometry import Polygon
from shapely.ops import unary_union
P=Path(__file__).parent;ROOT=P.parents[1];D=next(ROOT.parent.glob('p-*'))
read=lambda p:json.loads(p.read_text(encoding='utf8'))
out={}
for sid in ['101','58','20','109','93']:
 a=read(D/'geometry-v1-20261225/full'/sid/'geometry.json'); h=read(D/'organization-history-v1-20261225/full'/sid/'organization.json')
 by={s['id']:Polygon(s['polygon_px']).buffer(0) for s in a['spaces']};vals=[]
 for x,y in combinations(h['observed_regions'],2):
  X=set(x['member_space_ids'])&by.keys();Y=set(y['member_space_ids'])&by.keys()
  if not X or not Y or X&Y:continue
  u=unary_union([by[z] for z in X]);v=unary_union([by[z] for z in Y]);over=u.envelope.intersection(v.envelope).area;actual=u.intersection(v).area
  if over<=0 or actual>0.001:continue
  vals.append(dict(a=x['label'],b=y['label'],a_id=x['region_id'],b_id=y['region_id'],overlap_fraction_of_smaller_envelope=over/min(u.envelope.area,v.envelope.area),actual_polygon_overlap_px2=actual))
 out[sid]=sorted(vals,key=lambda z:z['overlap_fraction_of_smaller_envelope'],reverse=True)
 print(sid,out[sid][:4])
(P/'historical_interlock_evidence.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')

