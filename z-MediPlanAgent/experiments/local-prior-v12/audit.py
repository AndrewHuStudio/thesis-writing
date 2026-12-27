"""Independent audit on actual v11-generated arms; raw candidate unchanged."""
from pathlib import Path
import sys,json,math,itertools
from collections import Counter
from shapely import box,union_all
P=Path(__file__).resolve().parent;Z=P.parents[1];sys.path[:0]=[str(P.parent/'local-prior-v11'),str(P.parent/'local-prior-v10'),str(P.parent/'local-prior-v9'),str(Z)]
import independent_audit as IA
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.building_review import audit
from layout_engine.validation import measure,fingerprint
from layout_engine.floor_concept import failures
from layout_engine.traffic import OPENINGS
from layout_engine.floor_concept import owner
from layout_engine.form_intent import public_network
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def continuous(pl,g):
 # For each room independently find a continuous straight net strip at least required width;
 # this is not a claim about all real wheelchair turn radii or aligned inter-room strips.
 out={}
 for k,n in g['nodes'].items():
  if n.get('kind')=='waiting':width,seat=3.,.6
  elif n.get('transit'):width,seat=(2.4,0) if n['group']=='back' or k.startswith('_staff') else (3.,0)
  else:continue
  b=pl['boxes'][k];j=0 if b[2]-b[0]>=b[3]-b[1] else 1;t=1-j;lo=b[t]+.1+seat;hi=b[t+2]-.1-seat;blocked=[]
  for xy in pl['columns']:
   if xy[j]+.18>b[j]+.1 and xy[j]-.18<b[j+2]-.1:
    a=max(lo,xy[t]-.18);z=min(hi,xy[t]+.18)
    if z>a:blocked.append((a,z))
  runs=[];q=lo
  for a,z in sorted(blocked):
   if a>q:runs.append((q,a))
   q=max(q,z)
  if q<hi:runs.append((q,hi))
  best=max((b-a for a,b in runs),default=0.);out[k]=dict(required=width,seat=seat,available=round(best,4),pass_=best+1e-7>=width)
 return out
def quality(pl,contract):
 d=contract['compiled'];g=d['graph'];e=enclosure(pl|dict(courts=[],doors=[z|dict(kind='entry') for z in pl['doors'] if z['kind']=='interface']))
 shape=union_all([box(*r) for r in pl['boxes'].values()]);near=[]
 for a,b in d['concept']['near']:
  aa=[k for k in pl['boxes'] if owner(g,k)==a];bb=[k for k in pl['boxes'] if owner(g,k)==b]
  if aa and bb:near.append(dict(a=a,b=b,distance=union_all([box(*pl['boxes'][k]) for k in aa]).centroid.distance(union_all([box(*pl['boxes'][k]) for k in bb]).centroid)))
 center=pl['boxes']['arrive'];expected={(x['id'],frozenset((x['a'],x['b'])),x['type']) for x in g['relations'] if x['type'] in OPENINGS and x['level']=='must'};actual={(x['id'],frozenset((x['a'],x['b'])),x['kind']) for x in pl['doors']}
 return dict(actual_room_count=len(set(IA.U.OLD['rooms'])&set(pl['boxes'])),space_count=len(pl['boxes']),all_required_openings=expected==actual,actual_openings=len(actual),gross=e['shell_m2'],residual=e['unassigned_m2'],axis_holes=e['axis_holes'],wall_cavities=e['wall_cavities_m2'],original_courts=len(pl.get('courts',[])),area_ratio=round(shape.area/shape.envelope.area,4),center_area=box(*center).area,center_aspect=round(max(center[2]-center[0],center[3]-center[1])/min(center[2]-center[0],center[3]-center[1]),3),back_areas={k:round(box(*pl['boxes'][k]).area,2) for k in ['staffN','logS','wasteS']},near=near,mean_near=sum(x['distance'] for x in near)/len(near),public_openings=[x['width'] for x in pl['doors'] if x['kind']=='open' and x['a'] in d['concept']['hierarchy'] and x['b'] in d['concept']['hierarchy']])
def main():
 out={}
 for arm in ['baseline','Frequency','MLP','GCN']:
  f=P/arm/'phase1_seed43';x=read(f/'result.json');contract=read(f/'contract.json')
  r=dict(upstream_status=x['position']['status'],phase_status=x.get('phase_structure'),candidates=[])
  if 'assessment' in x and x['assessment'].get('plan'):
   pl=x.get('phase_plan',x['assessment']['plan']);q=quality(pl,contract);q['plan']=pl
   q['original_errors']=x.get('check',{}).get('errors',x['assessment']['errors'])
   if 'columns' in pl:q['core']=continuous(pl,contract['compiled']['graph']);q['core_failed']=[k for k,z in q['core'].items() if not z['pass_']]
   q['strict']=q['all_required_openings'] and not q['original_errors'] and not q.get('core_failed',[]) and 'core' in q and not q['residual'] and not q['axis_holes'] and not q['wall_cavities'] and not q['original_courts'] and 1450<=q['gross']<=2550
   r['upstream']=q
  for path in [P/arm/'joint_phase1_43.json',P/arm/'continuation.json']:
   if not path.exists():continue
   y=read(path);records=[];seen=set()
   for i,v in enumerate(y.get('candidates',[])):
    h=fingerprint(dict(boxes=v['boxes'],doors=v['doors'],columns=v['actual_columns']))
    if h in seen:continue
    seen.add(h)
    try:
     z=IA.check(v,contract,y['reference_grid_dm']);q=quality(z['plan'],contract);z.update(quality=q,index=i);records.append(z)
    except Exception as ex:records.append(dict(index=i,exception=str(ex)))
   r['candidates'].append(dict(stage=path.stem,status=y.get('status'),raw=len(y.get('candidates',[])),unique=len(seen),rows=records))
  out[arm]=r
  print(arm,r['upstream_status'],r.get('upstream',{}).get('strict'),[(v['stage'],v['status'],v['unique'],sum(z.get('strict',False) for z in v['rows'])) for v in r['candidates']],flush=True)
 write(P/'audit.json',out)
if __name__=='__main__':main()
