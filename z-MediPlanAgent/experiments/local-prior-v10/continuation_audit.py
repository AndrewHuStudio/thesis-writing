from pathlib import Path
import json
import unified as U
P=Path(__file__).resolve().parent
out=[]
for name in ('continuation42','continuation44'):
 r=U.read(P/(name+'.json'));seen=set();rows=[]
 for i,v in enumerate(r.get('solutions_geometry',[])):
  key=U.fingerprint(v['boxes'])
  if key in seen:continue
  seen.add(key);e=U.enclosure(dict(boxes=v['boxes'],doors=[x|dict(kind='entry') for x in v['doors'] if x['kind']=='interface'],pitch=7.8,courts=[]))
  rows.append(dict(index=i,geometry_id=key,objective=v['objective'],residual=e['unassigned_m2'],cavity=e['wall_cavities_m2'],holes=e['axis_holes'],shell=e['shell_m2']))
 zero=[x for x in rows if x['residual']==0 and not x['cavity'] and x['holes']==0];print(name,'unique',len(rows),'zero',len(zero),'zero_shells',[(x['index'],x['shell']) for x in zero],flush=True);out.append(dict(name=name,unique=len(rows),zero=zero,all=rows))
U.write('continuation_full_pool.json',out)
