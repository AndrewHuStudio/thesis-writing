"""Whole-floor monotone shared-axis domain decomposition: room area, shell, public shape, residual strips.
A qualifying incumbent must pass actual structural/core and original intended graph review."""
from pathlib import Path
import sys,json,math,copy,itertools,time
from unittest.mock import patch
from shapely import box,union_all
from shapely.geometry import Point
from ortools.sat.python import cp_model as cp
import unified as U
P=Path(__file__).resolve().parent
from layout_engine.parcel import Parcel
from layout_engine.site import domain
from layout_engine.layer_patch import schedule
from layout_engine.fit_detail import cuts
from layout_engine.floor_concept import failures
from layout_engine.concept_grid import review_with_grid
from layout_engine.validation import measure
from layout_engine.boundaries import enclosure
from layout_engine.traffic import OPENINGS
import layout_engine.post_grid as PG
def solve_axis(pose,axis,seed,radius=35):
 raw={k:[round(v*10) for v in q] for k,q in pose['boxes'].items()};t=1-axis
 axes=[sorted({z for b in raw.values() for z in b[j::2]}) for j in (0,1)]
 # Residual geometry is independently derived from this actual pose and door cuts.
 try:
  ds=cuts(U.G,pose);e=enclosure(dict(boxes=pose['boxes'],doors=[z|dict(kind='entry') for z in ds if z['kind']=='interface'],pitch=U.C['pitch'],courts=[]));gaps=e['voids']
 except Exception:gaps=[]
 for g in gaps:
  for j in (0,1):axes[j]=sorted(set(axes[j]+[round(g['bounds'][j]*10),round(g['bounds'][j+2]*10)]))
 m=cp.CpModel();L={v:m.new_int_var(v-radius,v+radius,'line') for v in axes[axis]}
 for v,q in L.items():m.add_hint(q,v)
 for a,b in zip(axes[axis],axes[axis][1:]):m.add(L[b]>=L[a])
 R={k:[L[z] if i%2==axis else z for i,z in enumerate(r)] for k,r in raw.items()}
 parcel=Parcel(domain(U.OLD),.18);gross=[];cost=[]
 for k,b in R.items():
  parcel.contain(m,b);short,low,cap,ratio=U.spec(k);other=raw[k][t+2]-raw[k][t]-2;dim=b[axis+2]-b[axis]-2
  m.add(dim>=math.ceil(short*10-1e-8));m.add(100*dim<=round(ratio*100)*other);m.add(100*other<=round(ratio*100)*dim);m.add(dim*other>=math.ceil(low*100-1e-8));m.add(dim*other<=math.floor(cap*100+1e-8))
  area=dim*other;target=U.SIZES[k].get('programme_target',low)
  if k=='arrive':m.add(area>=10500);m.add(area<=15000);target=123
  dev=m.new_int_var(0,1000000,'room_area_deviation');m.add_abs_equality(dev,area-round(target*100));cost.append((7 if U.G['nodes'][k]['group'] in ('back','public') else 2)*dev)
  gross.append((dim+2)*(other+2))
 # Monotone shared lines preserve nonoverlap and original actual positive contact face if still positive span.
 # All hard opening contacts checked; strengthen tangential actual aperture margin.
 for e in U.G['relations']:
  if e['type'] not in OPENINGS or e['level']!='must' or e['type']=='interface':continue
  a,b=e['a'],e['b'];x,y=raw[a],raw[b];normal=0 if x[0]==y[2] or x[2]==y[0] else 1;j=1-normal
  width=e.get('width',1.8 if e['type']=='open' else 1.1);req=math.ceil(10*(width+.48)-1e-8)
  if j==axis:
   for k,l in ((a,b),(b,a)):m.add(R[k][j+2]>=R[l][j]+req)
 # Global area budget: original occupied cell boundary contributions linear in moving axis.
 cells={}
 for i,j in itertools.product(range(len(axes[0])-1),range(len(axes[1])-1)):
  x=sum(axes[0][i:i+2])/2;y=sum(axes[1][j:j+2])/2;cells[i,j]=any(r[0]<x<r[2] and r[1]<y<r[3] for r in raw.values())
 per=[]
 for (i,j),own in cells.items():
  if not own:continue
  for a,d in itertools.product((0,1),(-1,1)):
   z=(i+d,j) if a==0 else (i,j+d)
   if cells.get(z,False):continue
   dim=1-a;idx=(i,j)[dim];x,y=axes[dim][idx:idx+2];per.append(L[y]-L[x] if dim==axis else y-x)
 shell=100*sum(gross)+160*sum(per)+1024;m.add(shell<=2550*10000);m.add(shell>=1450*10000)
 dev=m.new_int_var(0,100000000,'whole_shell');m.add_abs_equality(dev,shell-2434*10000);cost.append(dev//1 if False else dev)
 # Rather than fill a gap with a fake room, allow its actual shared lines to collapse under all other constraints.
 for g in gaps:
  b=[round(z*10) for z in g['bounds']];w=L[b[axis+2]]-L[b[axis]];h=b[t+2]-b[t];cost.append(25000*w*h)
 for v,z in L.items():
  q=m.new_int_var(0,radius,'line_delta');m.add_abs_equality(q,z-v);cost.append(q*500)
 m.minimize(sum(cost));solver=cp.CpSolver();solver.parameters.max_time_in_seconds=20;solver.parameters.num_search_workers=4;solver.parameters.random_seed=seed;status=solver.solve(m)
 trace=dict(axis=axis,status=solver.status_name(status),seconds=solver.wall_time,variables=len(m.proto.variables),constraints=len(m.proto.constraints),old_gap_m2=sum(g['axis_m2'] for g in gaps))
 if status not in (cp.FEASIBLE,cp.OPTIMAL):return pose,trace
 out=dict(boxes={k:[(solver.value(v) if i%2==axis else v)/10 for i,v in enumerate(b)] for k,b in R.items()},gates=dict(pose['gates']))
 for eid,(u,f) in pose['gates'].items():
  if (1-f%2)!=axis:continue
  a=u*10;old=axes[axis];i=next((i for i in range(len(old)-1) if old[i]-1e-5<=a<=old[i+1]+1e-5),None)
  if i is not None:
   x,y=old[i:i+2];out['gates'][eid]=[round((solver.value(L[x])+(a-x)/(y-x)*(solver.value(L[y])-solver.value(L[x])))/10,4),f]
 trace['conservative_shell_upper']=solver.value(shell)/10000;trace['changed_lines']=sum(solver.value(z)!=v for v,z in L.items());return out,trace
def verify(pose,seed):
 try:protected=U.core_boxes(pose)
 except Exception as exc:
  # Preserve actual incomplete geometry for diagnosis; no false strict width pass.
  protected={};pre_width_error=str(exc)
 else:pre_width_error=None
 orig=PG.support_options
 def support(origin,walls,doors,shift):
  return [q for q in orig(origin,walls,doors,shift) if not any(z.intersection(box(q[0]-.18,q[1]-.18,q[0]+.18,q[1]+.18)).area>1e-8 for z in protected.values())]
 with patch.object(PG,'support_options',support):row=review_with_grid(U.EFFECTIVE,U.G,U.SIZES,pose,U.C['pitch'],seed)
 row['pre_width_error']=pre_width_error
 if row.get('plan') and 'columns' in row['plan']:
  pl=row['plan'];q=measure(U.OLD,U.INTENT,pl);row['actual_check']=q;row['form_errors']=list(failures(U.C,pl,U.G));row['core_hits']={k:sum(z.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in pl['columns']) for k,z in protected.items()}
  row['complete_errors']=row['errors']+q['errors']+row['form_errors']+([pre_width_error] if pre_width_error else [])+[k+' core post' for k,v in row['core_hits'].items() if v]
 return row
if __name__=='__main__':
 for seed in (42,43):
  pose=dict(boxes=U.REF['boxes'],gates=schedule(U.REF));out=dict(seed=seed,stages=[],source='same v9 B real geometry; whole-floor axis decomposition, actual shape/area constraints, no fake filling')
  for i,axis in enumerate((0,1,0,1)):
   try:pose,tr=solve_axis(pose,axis,seed,40);out['stages'].append(dict(trace=tr,position=pose));print('AXIS',seed,tr,flush=True)
   except Exception as exc:out['stages'].append(dict(error=str(exc)));print('ERROR',exc,flush=True)
   U.write(f'axis_seed{seed}.json',out)
   if i%2==1:
    try:row=verify(pose,seed);out['stages'][-1]['review']=row;print('REVIEW',seed,row.get('errors'),row.get('complete_errors'),row.get('pre_width_error'),flush=True)
    except Exception as exc:out['stages'][-1]['review']=dict(errors=[type(exc).__name__+': '+str(exc)])
    U.write(f'axis_seed{seed}.json',out)
    if out['stages'][-1]['review'].get('complete_errors')==[]:out['accepted']=i;break
  U.write(f'axis_seed{seed}.json',out);print('RESULT AXIS',seed,out.get('accepted'),flush=True)
