"""Structure-first macro organization; isolated real coordinate engine and phase-specific support check."""
from pathlib import Path
import sys,copy,json,time,inspect,math,itertools
P=Path(__file__).resolve().parent;ROOT=P.parents[1]
sys.path[:0]=[str(ROOT),str(P.parent/'local-prior-v9')]
import objective as O
from layout_engine import coordination_graph as CG,post_grid as PG
from layout_engine.floor_concept import structural_limits,compile_mass
from layout_engine.floor_policy import support_span
from layout_engine.layer_search import assess
from layout_engine.validation import measure
from layout_engine.boundaries import enclosure
from shapely import box,union_all,Point
from unittest.mock import patch
from ortools.sat.python import cp_model as cp
C=O.C;BASE=O.BASE;CTRL=O.CTRL
# Existing original legal structural reference, no v9/v10 geometry used.
PHASES=[
 [[round(x*10) for x in axis] for axis in BASE['grid']],
 [[x for x in range(40,1000,78)], [y for y in range(35,900,78)]],
]
# Copy ONLY coordinate function into a local module namespace. Retain actual original contact and parcel engine.
src=inspect.getsource(CG.coordinate).replace('if not exact and k not in ports:', 'if False:').replace('constrain(m, regions)','constrain(m, regions, rects)')
ns=dict(CG.__dict__);exec(compile(src,'isolated_structure_first_coordinate','exec'),ns);coordinate=ns['coordinate']
def write(p,x):C.write(P/p,x)
def near(m,value,coords,margin,name):
 opts=[]
 for v in coords:
  z=m.new_bool_var(name);m.add(value>=v-margin).only_enforce_if(z);m.add(value<=v+margin).only_enforce_if(z);opts.append(z)
 return opts
def run(phase,seed,hint_on):
 folder=P/f'phase{phase}_seed{seed}';folder.mkdir(exist_ok=True);d=O.prepare('central');g=d['graph'];s=copy.deepcopy(d['sizes']);c=d['concept'];p=d['effective'];_,_,units=compile_mass(g,s,c)
 singles={u:ids[0] for u,ids in units.items() if len(ids)==1}
 work=g|dict(nodes={k:(v|dict(group='back') if k in singles.values() else v) for k,v in g['nodes'].items()})
 options={u:rows for u,rows in O.POOL['options'].items() if u not in singles}
 # Explicit project-scale research guardrails, not new clinical rules. Prevent disproportionate service inflation.
 s['arrive']['cap']=180
 for k in ('staffN','wasteS','logS'):
  s[k]['cap']=max(120,round((BASE['boxes'][k][2]-BASE['boxes'][k][0])*(BASE['boxes'][k][3]-BASE['boxes'][k][1])*1.35))
 # Preserve clinical minima and nominal corridor wall allowances of original dimensions.
 support={k:support_span(c['pitch']) for k,n in work['nodes'].items() if n['group'] in ('public','back')}
 axes=PHASES[phase];hint={}
 if hint_on:
  for k,n in work['nodes'].items():
   if n['group'] in ('public','back'):hint[k]=[round(BASE['boxes'][k][j]*10) for j in (0,1)]
  for u,ids in units.items():
   if u not in singles:hint[u]=[min(round(BASE['boxes'][k][j]*10) for k in ids) for j in (0,1)]+[0]
 def guard(m,r,rooms):
  structural_limits(m,r,c);deviations=[];flags=[]
  # Centre spans use both transverse reference lines; public arms and group envelopes each
  # have at least one physical boundary deliberately near a predeclared grid line.
  for k,b in r.items():
   if k in singles.values():continue
   both=[]
   for j in (0,1):
    opts=near(m,b[j],axes[j],6,'support_line')+near(m,b[j+2],axes[j],6,'support_line')
    z=m.new_bool_var('axis_aligned')
    m.add_bool_or(opts).only_enforce_if(z);m.add_bool_and([x.Not() for x in opts]).only_enforce_if(z.Not());both.append(z)
   if k=='arrive':m.add(sum(both)==2)
   elif k in ('west','east','south','ped','treat','staffN','wasteS','logS'):m.add(sum(both)>=1)
   else:flags.extend(both)
  # For each reference crossing within a real room, ensure a potential wall within allowed
  # shift. This is necessary, not sufficient for actual post/bay compliance. Full post check follows.
  # A room may have both dimensions large but not contain any deep reference point.
  for k,b in rooms.items():
   if k not in ('arrive','staffN','wasteS','logS'):continue
   for x,y in itertools.product(*axes):
    if not (100<=x<=900 and 30<=y<=780):continue
    opts=[]
    for expr in (b[0]>=x-39,b[2]<=x+39,b[1]>=y-39,b[3]<=y+39):
     z=m.new_bool_var('within_shift_or_outside');m.add(expr).only_enforce_if(z);opts.append(z)
    m.add_bool_or(opts)
  span=[]
  for j in (0,1):
   lo=m.new_int_var(0,1200,'min');hi=m.new_int_var(0,1200,'max');m.add_min_equality(lo,[b[j] for b in r.values()]);m.add_max_equality(hi,[b[j+2] for b in r.values()]);z=m.new_int_var(0,1200,'span');m.add(z==hi-lo);span.append(z)
  env=m.new_int_var(0,2000000,'bbox');m.add_multiplication_equality(env,span);m.add(env<=420000)
  for a,b in c['near']:
   a,b=singles.get(a,a),singles.get(b,b)
   for j in (0,1):
    v=m.new_int_var(0,3000,'function_near');m.add_abs_equality(v,r[a][j]+r[a][j+2]-r[b][j]-r[b][j+2]);deviations.append(v)
  # Nonpublic group alignment preferred. No hard placement coordinates or fixed geometry.
  m.minimize(env+20*sum(deviations)-2500*sum(flags))
  print('MODEL',phase,seed,len(m.proto.variables),len(m.proto.constraints),flush=True)
 # Coordinate footprint accounting uses exact actual sum of local options if enabled;
 # real whole-shell measured by actual boundary engine afterwards, not confused with occupied area.
 protocol=dict(phase=phase,seed=seed,grid_dm=axes,grid=[[x/10 for x in a] for a in axes],fixed_nonpublic_graph=True,initial_position_hint=hint_on,center='three directional, same v9 five public edges',service_caps={k:s[k]['cap'] for k in ('staffN','wasteS','logS')},center_cap=180,source='original project legal structural grid or independent metric phase; no v9/v10 plan coordinates',scope='support corridor and hall axes chosen before global geometry; local actual room embeddings offered as alternatives; no fixed group coordinates; wall support feasibility exact audited separately',compiled=d|dict(sizes=s),budget=8)
 C.write(folder/'contract.json',protocol)
 out=dict(protocol=protocol,events=[])
 try:
  q=coordinate(p,work,s,options,budget=8,exact=False,seed=seed,clearance=0,hint=hint or None,constrain=guard,footprint=('assembly',None,support),report_time=True,workers=4)
  out['position']=q;C.write(folder/'position.json',q);print('COORD',phase,seed,q['status'],len(q.get('boxes',{})),flush=True)
  if 'state' in q:
   # Actual original assessment, plus independent predeclared phase exact wall support check.
   row,tr=assess(p,g,s,c,q,CTRL,seed);out['assessment']=row;out['repair']=tr
   plan=row.get('plan')
   if plan:
    intent=dict(version=g['version'],graph=g,sizes=s,concept=c,internal=d['internal'],area_policy=d['area_policy'])
    out['concept_actual']=C.actual_concept('central',d,plan);out['enclosure']=enclosure(plan)
    rec={};grid=protocol['grid']
    try:
     struct=PG.posts(plan,c['pitch'],seed,None,rec,reference=grid)
     plan2=plan|struct;out['phase_structure']=dict(status='actual_solved',structure=struct,record=rec)
     out['check']=measure(C.P0,intent,plan2);out['phase_plan']=plan2
    except Exception as exc:out['phase_structure']=dict(status='failed',error=str(exc),record=rec)
    out['accepted']=not row['errors'] and 'check' in out and not out['check']['errors']
 except Exception as exc:out['error']=type(exc).__name__+': '+str(exc);print('ERROR',exc,flush=True)
 C.write(folder/'result.json',out);print('RESULT',phase,seed,out.get('accepted'),out.get('phase_structure',{}).get('status'),flush=True)
if __name__=='__main__':run(int(sys.argv[1]),int(sys.argv[2]),bool(int(sys.argv[3])))
