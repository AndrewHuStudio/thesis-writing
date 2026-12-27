"""Compare actual verified graph paths using opening-center lines, not simulated pedestrian dynamics."""
from pathlib import Path
import json,math,statistics
P=Path(__file__).resolve().parent
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
out={}
for a in ('baseline','GCN'):
 r=read(P/f'final_{a}.json');pl=r['plan'];doors={frozenset((d['a'],d['b'])):d['point'] for d in pl['doors']};vals={}
 def room_center(k):
  b=pl['boxes'][k];return [(b[0]+b[2])/2,(b[1]+b[3])/2]
 for trip,legs in r['measurement']['legs'].items():
  n=0.
  for path in legs:
   pts=[]
   if path[0][0] not in '$@':pts.append(room_center(path[0]))
   for u,v in zip(path,path[1:]):
    pts.append(doors[frozenset((u.lstrip('$'),v.lstrip('$')))])
   if path[-1][0] not in '$@':pts.append(room_center(path[-1]))
   n+=sum(math.dist(x,y) for x,y in zip(pts,pts[1:]))
  vals[trip]=round(n,2)
 out[a]=dict(trips=vals,patient_mean=round(statistics.mean(vals[f'T{k:02d}'] for k in range(1,8)),2),staff_mean=round(statistics.mean(vals[f'T{k:02d}'] for k in [8,9]),2),logistics=vals['T10'],waste=vals['T11'],scope='Actual original accepted room path, centre-to-opening and opening-to-opening Euclidean within each rectangular room; no column/furniture detour, no crowd/turning simulation. Relative diagnostic only.')
(P/'actual_path_comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print(out)
