import pathlib,sys,json,math,statistics,hashlib,itertools,collections
from shapely.geometry import box,Point,Polygon
from shapely import union_all
P=pathlib.Path(__file__).resolve().parent;V11=P.parent/'local-prior-v11';Z=P.parents[1];sys.path[:0]=[str(V11),str(P.parent/'local-prior-v10'),str(P.parent/'local-prior-v9'),str(Z)]
from independent_audit import check
from layout_engine.openings import common
from fit import read,write
H=read(P/'task46_priors.json');FORM=read(P/'historical_priors.json')['source_profiles'];C=read(V11/'phase1_seed43/contract.json');D=C['compiled'];G=D['graph']['nodes'];S=D['sizes']
def med(x):return statistics.median(x) if x else None
def mean(x):return statistics.mean(x) if x else None
def geomkey(b):return hashlib.sha256(json.dumps(sorted(tuple(round(v,3) for v in z) for z in b.values())).encode()).hexdigest()
def metrics(b,cols,pri,anchor,targets):
 post=union_all([box(x-.18,y-.18,x+.18,y+.18) for x,y in cols]) if cols else Polygon()
 geom={k:dict(area=box(*r).buffer(-.1,join_style='mitre').difference(post).area,ratio=max(r[2]-r[0]-.2,r[3]-r[1]-.2)/min(r[2]-r[0]-.2,r[3]-r[1]-.2)) for k,r in b.items()}
 aspects=[];areas=[];pe=[];actualshares=[]
 for k,p in pri.items():
  if k not in geom:continue
  x=geom[k];aspects.append(abs(math.log(x['ratio']/p['aspect'])));areas.append(abs(math.log(x['area']/anchor/p['area_anchor_ratio'])));actualshares.append(x['area'])
 for k,t in targets.items():
  if k in geom and t and t>0:pe.append(abs(geom[k]['area']-t))
 occupied=union_all([box(*r) for r in b.values()])
 return dict(mean_aspect_log_error=mean(aspects),mean_relative_area_log_error=mean(areas),mean_programme_area_error_m2=mean(pe),area_axis=occupied.area,occupied_bbox_ratio=occupied.area/box(*occupied.bounds).area,anchor_programme=anchor,geoms=geom)
def main46():
 allruns={}
 for f in sorted(P.glob('baseline_*.json'))+sorted(P.glob('history_*.json')):
  x=read(f);rows=[];seen=set()
  for i,v in enumerate(x.get('candidates',[])):
   try:r=check(v,C,x['reference_grid_dm']);r['index']=i;r['geometry_key']=geomkey(v['boxes']);r['unique_bare']=r['geometry_key'] not in seen;seen.add(r['geometry_key'])
   except Exception as ex:rows.append(dict(index=i,exception=repr(ex)));continue
   r['metrics']=metrics(v['boxes'],r['plan']['columns'],H['nodes'],H['anchor_programme_target'],{k:t.get('programme_target') for k,t in S.items() if k in H['nodes']})
   rows.append(r)
  strict=[r for r in rows if r.get('strict')];u=[r for r in rows if r.get('unique_bare')];us=[r for r in u if r.get('strict')]
  # Representative only according to task/legal evaluation independent of historical objective.
  best=min(strict or [r for r in rows if 'metrics' in r],key=lambda r:(not r['strict'],len(r['original_errors'])+len(r['errors'])+len(r['form_errors'])+len(r['measurement_errors']),r['enclosure']['unassigned_m2'],r['metrics']['mean_programme_area_error_m2'],r['index'])) if any('metrics' in r for r in rows) else None
  stat=dict(run=f.stem,status=x.get('status'),seconds=x.get('wall_seconds'),raw=len(rows),unique_bare=len(u),strict=len(strict),strict_unique=len(us),strict_rate=len(strict)/len(rows) if rows else None,representative=best['index'] if best else None)
  for k in ('mean_aspect_log_error','mean_relative_area_log_error','mean_programme_area_error_m2','occupied_bbox_ratio'):
   stat[k+'_all']=mean([r['metrics'][k] for r in rows if 'metrics' in r]);stat[k+'_strict']=mean([r['metrics'][k] for r in strict])
  stat.update(mean_gaps=mean([r['enclosure']['unassigned_m2'] for r in rows if 'enclosure' in r]),mean_shell=mean([r['enclosure']['shell_m2'] for r in rows if 'enclosure' in r]),representative_data=best)
  allruns[f.stem]=dict(summary=stat,rows=rows);print('AUDIT46',f.stem,{k:v for k,v in stat.items() if k!='representative_data'},flush=True)
 write(P/'audit46.json',allruns);return allruns
def local():
 out={}
 for f in sorted(P.glob('local_*.json')):
  d=read(f);b=d.get('boxes');rr=dict(status=d['status'],seconds=d['seconds'],kind=d['kind'],seed=d['seed'])
  if not b:out[f.stem]=rr;continue
  w,h=d['domain'];cols=list(itertools.product([0]+[7.8*i for i in range(1,math.floor(w/7.8)+1)],[0]+[7.8*i for i in range(1,math.floor(h/7.8)+1)]));cols=[z for z in cols if z[0]<=w+1e-7 and z[1]<=h+1e-7]
  ss={r['key']:r for r in d['specs']};pri={}
  for k,r in ss.items():
   t='hall/waiting' if r['kind']=='hall' else r['kind'];s=FORM.get(t,{})
   if t=='traffic' or not all(z in s for z in ('aspect','area_anchor_ratio')):continue
   pri[k]=dict(aspect=s['aspect']['median'],area_anchor_ratio=s['area_anchor_ratio']['median'])
  mt=metrics(b,cols,pri,17.5,{k:r['target'] for k,r in ss.items()});occupied=union_all([box(*z) for z in b.values()])
  errors=[]
  if abs(occupied.area-w*h)>1e-6 or abs(sum(box(*z).area for z in b.values())-occupied.area)>1e-6:errors.append('partition')
  if any(box(*z).contains(Point(*c)) for z in b.values() for c in cols):errors.append('reference column inside')
  for k,r in ss.items():
   a=mt['geoms'][k]['area'];r0=b[k]
   if not r['low']-1e-6<=a<=r['high']+1e-6 or min(r0[2]-r0[0],r0[3]-r0[1])-.2<r['short']-1e-6:errors.append('area/short '+k)
  physical_doors=[]
  for c in d['contacts']:
   AA=b[c['a']];BB=b[c['b']];wall=common(AA,BB)
   if not wall:errors.append('door missed');continue
   j,z,l,u=wall; margin=.79;opts=[l+margin+(u-l-2*margin)*i/30 for i in range(31)] if u-l>=2*margin else []
   good=[t for t in opts if all(abs(x[j]-z)>=.65 or abs(x[1-j]-t)>=.81 for x in cols)]
   if not good:errors.append('door/column clearance '+c['a']);continue
   t=min(good,key=lambda x:abs(x-(l+u)/2));physical_doors.append(dict(a=c['a'],b=c['b'],axis=j,point=[z,t] if j==0 else [t,z],width=1.1))
  hub=d['hub'];r=b[hub];j=0 if r[2]-r[0]>=r[3]-r[1] else 1;t=1-j;seat=.6 if ss[hub]['kind']=='hall' else 0;req=3.0 if d['kind']!='S' else 2.4
  L=r[t]+.1+seat;U=r[t+2]-.1-seat;seg=[]
  for c in cols:
   if c[j]+.18>r[j]+.1 and c[j]-.18<r[j+2]-.1:
    a=max(L,c[t]-.18);z=min(U,c[t]+.18)
    if z>a:seg.append((a,z))
  best=0;q=L
  for a,z in sorted(seg):best=max(best,a-q);q=max(q,z)
  best=max(best,U-q)
  if best<req-1e-6:errors.append('hub clear strip')
  rr.update(bare_geometry=geomkey(b),geometry=b,physical_doors=physical_doors,columns=cols,metrics=mt,errors=errors,strict_local=not errors,net_width=best,required_width=req,hub_faces=sorted(collections.Counter(x['face'] for x in d['contacts']).values()),domain=d['domain'])
  out[f.stem]=rr;print('LOCAL',f.stem,rr['strict_local'],errors,mt['mean_aspect_log_error'],mt['mean_relative_area_log_error'],mt['mean_programme_area_error_m2'],flush=True)
 write(P/'audit_local.json',out)
if __name__=='__main__':main46();local()
