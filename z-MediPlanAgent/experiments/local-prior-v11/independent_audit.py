"""Independent actual geometry readback; audit all raw candidates without altering them."""
from pathlib import Path
import sys,json,math,itertools,copy
from collections import Counter,deque
from shapely import box,Point,union_all
P=Path(__file__).resolve().parent;sys.path[:0]=[str(P.parents[1]),str(P.parent/'local-prior-v10'),str(P.parent/'local-prior-v9')]
import unified as U
import concepts as C
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.building_review import audit
from layout_engine.validation import measure,fingerprint
from layout_engine.openings import resolve_exterior,common
from layout_engine.floor_concept import failures
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def check(candidate,contract,grid_dm):
 d=contract['compiled'];g=d['graph'];sizes=d['sizes'];p=d['effective'];c=d['concept'];v=candidate;errors=[]
 geom=v['boxes'];occupied=union_all([box(*r) for r in geom.values()]);grid=[[x/10 for x in a] for a in grid_dm];coords=[(i,j,x,y) for i,x in enumerate(grid[0]) for j,y in enumerate(grid[1]) if occupied.covers(Point(x,y))];order=[];got=v['actual_columns']
 assert len(geom)==60 and len(U.OLD['rooms'])==46 and set(g['nodes'])==set(geom)
 for i,j,x,y in coords:
  k=f'{round(x*10)},{round(y*10)}'
  if k not in got:errors.append('missing active '+k)
  else:order.append(got[k])
 if len(order)!=len(got):errors.append('reference coverage mismatch')
 keys={(i,j):idx for idx,(i,j,_,_) in enumerate(coords)};bays=[]
 for (i,j),k in keys.items():
  for t in ((i+1,j),(i,j+1)):
   if t in keys:bays.append([k,keys[t]])
 doors=copy.deepcopy(v['doors'])
 for z in doors:z.pop('face',None)
 plan=dict(version='orthogonal/1',boxes=geom,doors=doors,parts={k:[k] for k in geom},pitch=7.8,reference_pitch=7.8,courts=[],columns=order,grid=grid,bays=bays,shift_limit=3.9)
 entries=[z|dict(kind='entry') for z in doors if z['kind']=='interface']
 try:
  resolve_exterior(p,plan|dict(doors=entries))
  paths={z['id']:z['path'] for z in entries}
  for z in doors:
   if z['id'] in paths:z['path']=paths[z['id']]
 except Exception as exc:errors.append('actual entrance: '+str(exc))
 env=enclosure(plan|dict(doors=entries));cover={(i,j):kind for i,j,kind in v['categories']};lin=v['lines'];nx,ny=len(lin[0])-1,len(lin[1])-1
 for (i,j),kind in cover.items():
  pt=Point((lin[0][i]+lin[0][i+1])/20,(lin[1][j]+lin[1][j+1])/20)
  hit=sum(box(*r).contains(pt) for r in geom.values())
  if hit!=int(kind=='inside'):errors.append(f'cell_owner {i},{j}')
 ext={z for z,k in cover.items() if k=='outside'};seen={z for z in ext if z[0] in (0,nx-1) or z[1] in (0,ny-1)};q=deque(seen)
 while q:
  i,j=q.popleft()
  for z in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
   if z in ext and z not in seen:seen.add(z);q.append(z)
 if seen!=ext:errors.append('exterior connectivity')
 if env['shell_m2']>v['shell']+.002:errors.append('shell exceeds certified upper bound')
 hits=[];core_width={};posts=union_all([box(x-.18,y-.18,x+.18,y+.18) for x,y in order])
 for k,t in v['cores'].items():
  b=geom[k];j=t['long'];n=1-j;z=list(b);z[j]+=.1;z[j+2]-=.1;z[n]=t['start'];z[n+2]=t['start']+t['width']; seat=.6 if g['nodes'][k].get('kind')=='waiting' else 0
  blocked=box(*z).intersection(posts).area;valid=blocked<1e-7 and z[n]>=b[n]+.1+seat-1e-7 and z[n+2]<=b[n+2]-.1-seat+1e-7
  if not valid:hits.append(k)
  core_width[k]=dict(width=t['width'],seat_band_each=seat,blocked_area=blocked,valid=valid,bounds=z)
 if hits:errors.extend('blocked core '+k for k in hits)
 # Independent original exact wall support / access / door audit, not the CP's own booleans.
 try:original=audit(p,g,sizes,plan);origerr=original['errors']
 except Exception as exc:original={};origerr=['audit exception '+str(exc)]
 try:meas=measure(U.OLD,dict(version=g['version'],graph=g,sizes=sizes,concept=c,internal=d['internal'],area_policy=d['area_policy']),plan);merr=meas['errors']
 except Exception as exc:meas={};merr=['measure exception '+str(exc)]
 actual=C.actual_concept('central',d,plan);form=list(failures(c,plan,g))
 return dict(plan=plan,errors=sorted(set(errors)),original_errors=origerr,measurement_errors=merr,original=original,measurement=meas,form_errors=form,concept=actual,core_width=core_width,enclosure={k:env[k] for k in ['axis_holes','wall_cavities_m2','unassigned_m2','shell_m2','voids']},cells=dict(inside=len(cover)-len(ext),outside=len(ext),reachable=len(seen)),column_audit=column_audit(plan),shell_upper=v['shell'],shell_overestimate=round(v['shell']-env['shell_m2'],4),strict=(not errors and not origerr and not merr and not form and not env['unassigned_m2'] and not env['wall_cavities_m2'] and not env['axis_holes']))
def main():
 out={}
 for f in sorted(P.glob('joint_phase*.json'))+sorted(P.glob('continue_phase*.json')):
  x=read(f)
  if not x.get('candidates'):continue
  phase=x['protocol'].get('phase',int(f.stem.split('phase')[1].split('_')[0]));seed=42 if phase==0 else 43;contract=read(P/f'phase{phase}_seed{seed}'/'contract.json')
  seen=set();rows=[]
  for i,v in enumerate(x['candidates']):
   k=fingerprint(dict(boxes=v['boxes'],doors=v['doors'],actual_columns=v['actual_columns']))
   if k in seen:continue
   seen.add(k)
   try:r=check(v,contract,x['reference_grid_dm']);r['index']=i;rows.append(r)
   except Exception as exc:rows.append(dict(index=i,exception=str(exc)))
  out[f.stem]=dict(raw=len(x['candidates']),unique=len(seen),rows=rows)
  print(f.stem,'raw',len(x['candidates']),'unique',len(seen),'strict',sum(z.get('strict',False) for z in rows),'error_types',Counter(e for z in rows for e in z.get('original_errors',[])),'exceptions',[z for z in rows if 'exception' in z],flush=True)
 write(P/'independent_audit.json',out)
if __name__=='__main__':main()

