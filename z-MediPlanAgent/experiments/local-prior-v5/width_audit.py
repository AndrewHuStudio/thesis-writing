from pathlib import Path
import json,sys,math
from collections import Counter
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.openings import common
base=P/'pressure'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
def width(pl,k):
 b=pl['boxes'][k];dims=[b[2]-b[0],b[3]-b[1]];long=0 if dims[0]>=dims[1] else 1;tr=1-long
 lo=b[tr]+.1;hi=b[tr+2]-.1;a=b[long]+.1;z=b[long+2]-.1
 sample=[a+1e-6,z-1e-6,(a+z)/2]
 posts=[]
 for x,y in pl['columns']:
  p=[x,y]
  if p[long]+.18>a and p[long]-.18<z and p[tr]+.18>lo and p[tr]-.18<hi:
   posts.append(p)
   sample.extend([max(a+1e-6,p[long]-.18+1e-6),min(z-1e-6,p[long]+.18-1e-6),max(a+1e-6,min(z-1e-6,p[long]))])
 minwide=hi-lo
 for q in sample:
  block=sorted([max(lo,p[tr]-.18),min(hi,p[tr]+.18)] for p in posts if abs(p[long]-q)<=.18)
  free=[];start=lo
  for u,v in block:
   if u>start:free.append(u-start)
   start=max(start,v)
  free.append(max(0,hi-start));minwide=min(minwide,max(free))
 return dict(rect_dimensions_m=[round(x,3) for x in dims],axis='x' if long==0 else 'y',nominal_short_m=round(min(dims),3),wall_clear_short_m=round(hi-lo,3),minimum_largest_free_transverse_segment_m=round(minwide,3),intersecting_column_posts=len(posts),caution='not continuous route clearance or waiting seat net clearance')
def sides(pl):
 result={}
 for k,h in pl['access'].items():
  a,b=pl['boxes'][k],pl['boxes'][h]
  if abs(a[2]-b[0])<.001:side='W'
  elif abs(a[0]-b[2])<.001:side='E'
  elif abs(a[3]-b[1])<.001:side='S'
  elif abs(a[1]-b[3])<.001:side='N'
  else:side='unknown'
  result[k]=(h,side)
 return result
out={}
files=list(P.glob('*complex*.json'))+list(base.glob('*.json'))
for path in files:
 r=read(path)
 if 'readback' not in r or 'study' not in r:continue
 if path.name.startswith('column_probe_incomplete'):continue
 pl=r['study']['trials'][0]['plan'];o=r['topology']['intent'];centers={c['id']:width(pl,'$hall' if c['id']=='FOY' else c['id']) for c in o['centres']}
 ss=sides(pl);hub={h:dict(Counter(s for _,(q,s) in ss.items() if q==h)) for h in sorted({q for q,s in ss.values()})}
 ref=r.get('reference_plan')
 if not ref:
  name=path.name.split('_')[0];rpath=P.parent/'local-prior-v4'/('chain_local_interlock.json' if name=='chain' else 'ring_line_generic.json')
  ref=read(rpath)['study']['trials'][0]['plan']
 prev=sides(ref);diff=[k for k in ss if ss[k]!=prev.get(k)]
 out[path.stem]=dict(centers=centers,waiting_or_service_hubs={h:width(pl,h) for h in hub},actual_room_interface_side_counts=hub,side_changed_rooms=diff)
(base/'width_and_row_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
for k,r in out.items():print(k,[(h,v['nominal_short_m'],v['wall_clear_short_m'],v['minimum_largest_free_transverse_segment_m']) for h,v in r['centers'].items()],r['actual_room_interface_side_counts'],len(r['side_changed_rooms']))

