"""Scalable whole-floor shared-coordinate axis solves for actual 46/88-room frozen briefs."""
from pathlib import Path
import sys,json,math,time,copy,itertools
from collections import Counter
from unittest.mock import patch
from shapely.geometry import box,Point
from shapely.ops import unary_union
from ortools.sat.python import cp_model as cp
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure
from layout_engine.boundaries import enclosure
from layout_engine.layer_patch import schedule
from layout_engine.floor_check import assemble
from layout_engine.concept_grid import review_with_grid
from layout_engine.site import domain
from layout_engine.openings import common
from layout_engine.traffic import OPENINGS
import layout_engine.floor_check as FC
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def width_need(g,k):
 n=g['nodes'][k]
 if n.get('kind')=='waiting':return 4.4,3.,.6
 if n.get('transit'):
  back=n.get('group')=='back' or k.startswith('_staff')
  return (2.6,2.4,0) if back else (3.2,3.,0)
 return None
def trans(p,g,sizes,pose,j,cap,target,seed,radius=20):
 t=1-j;raw={k:[round(v*10) for v in r] for k,r in pose['boxes'].items()};axis=[sorted({v for r in raw.values() for v in r[q::2]}) for q in range(2)];m=cp.CpModel();pos={}
 for a in axis[j]:
  q=m.new_int_var(a-radius,a+radius,'shared_line');m.add_hint(q,a);pos[a]=q
 for a,b in zip(axis[j],axis[j][1:]):m.add(pos[b]>=pos[a]+1)
 vars={k:[pos[v] if i%2==j else v for i,v in enumerate(r)] for k,r in raw.items()};gross=[];cost=[]
 for k,b in vars.items():
  sp=sizes[k];other=raw[k][t+2]-raw[k][t]-2;length=b[j+2]-b[j]-2
  m.add(length>=math.ceil(sp['short']*10-1e-8));need=width_need(g,k)
  if need:m.add(length>=math.ceil((need[0]-.2)*10-1e-8))
  # preserve all current task-safety minima; target remains a soft allocation. modest column reserve based on old room area.
  floor=math.ceil(sp['area']*100-1e-8);old=(raw[k][j+2]-raw[k][j]-2)*other;pad=min(15,max(0,old-floor))
  m.add(length*other>=floor+pad);m.add(length*other<=math.floor(sp['cap']*100+1e-8))
  ratio=round(sp.get('aspect',2.35)*100);m.add(100*length<=ratio*other);m.add(100*other<=ratio*length)
  target_room=sp.get('programme_target',sp['area']);ex=m.new_int_var(0,10000000,'allocation_excess');m.add_abs_equality(ex,length*other-round(target_room*100));cost.append((3 if k in p['rooms'] else 1)*ex)
  gross.append((b[j+2]-b[j])*(other+2))
 # Preserve every actual cell occupancy under monotone shared lines. Compute exposed perimeter by original cell partition.
 cells={}
 for i,a in enumerate(axis[0][:-1]):
  for h,b in enumerate(axis[1][:-1]):
   x=(a+axis[0][i+1])/2;y=(b+axis[1][h+1])/2
   cells[i,h]=any(r[0]<x<r[2] and r[1]<y<r[3] for r in raw.values())
 per=[]
 for (i,h),v in cells.items():
  if not v:continue
  for n,d in itertools.product((0,1),(-1,1)):
   z=(i+d,h) if n==0 else (i,h+d)
   if cells.get(z,False):continue
   q=1-n;index=(i,h)[q];a,b=axis[q][index:index+2]
   per.append(pos[b]-pos[a] if q==j else b-a)
 shell=100*sum(gross)+160*sum(per)+1024
 m.add(shell<=round(cap*10000));m.add(shell>=round(p['gross'][0]*10000))
 dev=m.new_int_var(0,200000000,'shell_excess');m.add_max_equality(dev,[shell-round(target*10000),0]);cost.append(2*dev)
 # All frozen opening contacts stay; >=2.4m public open edges with actual original margin.
 for e in g['relations']:
  if e['type'] not in OPENINGS or e['level']!='must' or e['type']=='interface':continue
  a,b=e['a'],e['b'];r,s=raw[a],raw[b];normal=0 if r[0]==s[2] or r[2]==s[0] else 1;along=1-normal
  if along!=j:continue
  w=e.get('width',1.8 if e['type']=='open' else 1.1);req=math.ceil(10*(w+.48)-1e-8)
  for k,l in ((a,b),(b,a)):m.add(vars[k][j+2]>=vars[l][j]+req)
 for a,q in pos.items():
  d=m.new_int_var(0,radius,'line_deviation');m.add_abs_equality(d,q-a);cost.append(d*10)
 m.minimize(sum(cost));s=cp.CpSolver();s.parameters.max_time_in_seconds=12;s.parameters.num_search_workers=4;s.parameters.random_seed=seed;st=s.solve(m)
 trace=dict(axis=j,lines=len(pos),variables=len(m.proto.variables),constraints=len(m.proto.constraints),status=s.status_name(st),elapsed=s.wall_time)
 if st not in (cp.FEASIBLE,cp.OPTIMAL):return pose,trace
 out={'boxes':{k:[(s.value(v) if i%2==j else v)/10 for i,v in enumerate(b)] for k,b in vars.items()},'gates':copy.deepcopy(pose['gates'])}
 # Gate tangential coordinate follows same shared line interpolation; preserve actual gate role and facade.
 for k,(u,face) in pose['gates'].items():
  if (1-face%2)!=j:continue
  z=u*10;old=axis[j];q0=next((h for h in range(len(old)-1) if old[h]-1e-5<=z<=old[h+1]+1e-5),None)
  if q0 is None:continue
  a,b=old[q0:q0+2];v=s.value(pos[a])+(z-a)/(b-a)*(s.value(pos[b])-s.value(pos[a]));out['gates'][k]=[round(v/10,4),face]
 trace['shell_upper_m2']=s.value(shell)/10000;trace['changed_lines']=sum(s.value(q)!=a for a,q in pos.items());return out,trace
def net_width(pl,g):
 result={}
 for k,n in g['nodes'].items():
  need=width_need(g,k)
  if not need:continue
  b=pl['boxes'][k];dims=[b[i+2]-b[i] for i in range(2)];long=0 if dims[0]>=dims[1] else 1;trans=1-long
  low=b[trans]+.1+need[2];hi=b[trans+2]-.1-need[2];a=b[long]+.1;z=b[long+2]-.1
  blocks=[]
  for x,y in pl['columns']:
   q=[x,y]
   if q[long]+.18>a and q[long]-.18<z and q[trans]+.18>low and q[trans]-.18<hi:blocks.append((max(low,q[trans]-.18),min(hi,q[trans]+.18)))
  best=0;start=low
  for u,v in sorted(blocks):best=max(best,u-start);start=max(start,v)
  best=max(best,hi-start);result[k]=dict(required=need[1],seat_band=need[2],continuous_strip=round(max(0,best),4),wall_clear=round(min(dims)-.2,3),posts_blocking=len(blocks),pass_width=best>=need[1]-1e-6)
 return result
def verify(p,o,g,sizes,pose,ref,seed,cap):
 # Reuse original actual support solver, first try same reference grid; no post coordinates fabricated.
 orig=FC.posts
 def anchored(plan,pitch,seed,extra,record,reference=None):return orig(plan,pitch,seed,extra,record,reference=ref['grid'])
 with patch.object(FC,'posts',anchored):row=assemble(p,g,sizes,pose,ref['reference_pitch'],seed)
 if row.get('errors'):
  # Explicit fallback original independent grid search, recorded separately.
  row['fixed_grid_errors']=row['errors'];second=review_with_grid(p,g,sizes,pose,ref['reference_pitch'],seed)
  second['fixed_grid_errors']=row['errors'];row=second
 if not row.get('errors') and row.get('plan'):
  pl=row['plan'];q=measure(p,o,pl);row['actual_measure']=q;row['width_audit']=net_width(pl,g);row['same_grid']=pl['grid']==ref['grid'];row['width_failures']=[k for k,v in row['width_audit'].items() if not v['pass_width']]
  row['public_openings']=[dict(a=d['a'],b=d['b'],width=d['width']) for d in pl['doors'] if d['kind']=='open']
  assert {tuple(sorted([x['a'],x['b']]))+(x['kind'],) for x in ref['doors']}=={tuple(sorted([x['a'],x['b']]))+(x['kind'],) for x in pl['doors']}
  row['strict_errors']=q['errors']+(['gross budget exceeded'] if q['footprint']>cap+.001 else [])+(['net width '+','.join(row['width_failures'])] if row['width_failures'] else [])+(['public opening minimum'] if any(x['width']<2.4 for x in row['public_openings']) else [])
 return row
def run(name,seed,cap,target):
 src=ROOT/'workspace/acceptance/06-1223'/name;p=read(src/'input.json')['project'];s=read(src/'layout-replay.json')['study'];o=s['intent'];ref=s['trials'][0]['plan'];g=copy.deepcopy(o['graph']);sizes=o['sizes']
 # Only width changes, graph nodes/edges/roles identical.
 for e in g['relations']:
  if e['type']=='open' and e['level']=='must':e['width']=max(2.4,e.get('width',1.8))
 assert not measure(p,o,ref)['errors']
 out=dict(task=p,topology=o,ref_plan=ref,reference_measure=measure(p,o,ref),budget=dict(task_gross=p['gross'],research_cap=cap,soft_target=target),seed=seed,reference_width=net_width(ref,o['graph']),trace=[],trials=[])
 pose=dict(boxes=ref['boxes'],gates=schedule(ref))
 for it,j in enumerate([0,1,0,1]):
  pose,tr=trans(p,g,sizes,pose,j,cap,target,seed,25);out['trace'].append(tr);print(name,tr,flush=True)
  if it%2==1:
   try:row=verify(p,o,g,sizes,pose,ref,seed,cap)
   except Exception as exc:row=dict(errors=[type(exc).__name__+': '+str(exc)])
   out['trials'].append(row);print(name,'REVIEW',row.get('errors'),row.get('strict_errors'),flush=True)
   if not row.get('errors') and not row.get('strict_errors'):out['accepted']=len(out['trials'])-1;break
 write(name+'_scaled.json',out);print('RESULT',name,'ACCEPTED',out.get('accepted'),flush=True)
if __name__=='__main__':
 write('scale_protocol.json',dict(cases=[('medium',46,2500,2350),('large',88,4500,4300)],axis_budget_seconds=12,axis_schedule=[0,1,0,1],radius_dm=25,scope='actual prior 06-1223 immutable task/graph, geometric public open width strengthened; same reference grid first, actual support placement; no fixed room sizes, no claiming dynamic cell reclassification',strict='same hard topology, original current measure, public 2.4m open, waiting 3m core with bands, public 3m/back 2.4m net core'))
 for a in [('medium',42,2500,2350),('large',43,4500,4300)]:run(*a)
