"""Stage3: compact/near-continuous whole-floor objective, common warm start and same budget.
Central revised hierarchical hub; explicitly different concept, no pretending first succeeded.
"""
from pathlib import Path
import sys,json,copy,time
P=Path(__file__).resolve().parent
import assembly as A
import concepts as C
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_concept import structural_limits,compile_mass
from layout_engine.floor_policy import support_span
from layout_engine.layer_search import assess
from layout_engine.validation import measure
from layout_engine.programme_area import effective
from layout_engine.form_intent import formulate
from shapely import box,union_all
import importlib
OUT=P/'objective_corrected';OUT.mkdir(exist_ok=True)
BASE=C.BASE['plan'];POOL=A.POOL;CTRL=A.CONTROL
SPEC=copy.deepcopy(C.CONCEPTS)
SPEC['central']['edges']=[('arrive','west'),('arrive','east'),('arrive','south'),('west','ped'),('south','treat')]
SPEC['central']['form']=dict(before=[['arrive','east',0],['south','arrive',1],['arrive','west',1]])
SPEC['central']['central_aspect']=1.85
def prepare(name):
 old=C.CONCEPTS;C.CONCEPTS=SPEC
 try:d=A.setup(name)
 finally:C.CONCEPTS=old
 if name=='central':d['sizes']['arrive']['short']=max(5.5,d['sizes']['arrive']['short']);d['sizes']['arrive']['aspect']=1.85
 return d
def run(name):
 folder=OUT/name;folder.mkdir(exist_ok=True);d=prepare(name);g=d['graph'];s=d['sizes'];c=d['concept'];p=d['effective'];_,_,units=compile_mass(g,s,c);singles={u:ids[0] for u,ids in units.items() if len(ids)==1};work=g|dict(nodes={k:(v|dict(group='back') if k in singles.values() else v) for k,v in g['nodes'].items()})
 options={u:rows for u,rows in POOL['options'].items() if u not in singles}
 support={k:support_span(c['pitch']) for k,n in work['nodes'].items() if n['group'] in ('public','back')}
 # Same original generated plan is a position hint, never locked; local options retain real rotations and independent sizes.
 hint={}
 for k,n in work['nodes'].items():
  if n['group'] in ('public','back'):hint[k]=[round(BASE['boxes'][k][j]*10) for j in (0,1)]
 for u,ids in units.items():
  if u not in singles:hint[u]=[min(round(BASE['boxes'][k][j]*10) for k in ids) for j in (0,1)]+[0]
 def guard(m,r):
  structural_limits(m,r,c);z=[]
  for j in (0,1):
   lo=m.new_int_var(0,1200,'extent_lo');hi=m.new_int_var(0,1200,'extent_hi');m.add_min_equality(lo,[a[j] for a in r.values()]);m.add_max_equality(hi,[a[j+2] for a in r.values()]);width=m.new_int_var(0,1200,'extent_width');m.add(width==hi-lo);z.append(width)
  env=m.new_int_var(0,2000000,'whole_envelope');m.add_multiplication_equality(env,z);m.add(env<=420000)
  dev=[]
  for a,b in c['near']:
   a,b=singles.get(a,a),singles.get(b,b)
   for j in (0,1):
    v=m.new_int_var(0,3000,'functional_near');m.add_abs_equality(v,r[a][j]+r[a][j+2]-r[b][j]-r[b][j+2]);dev.append(v)
  m.minimize(env+20*sum(dev))
 C.write(folder/'contract.json',dict(compiled=d,concept=SPEC[name],scope='same task/pool/solver/6 deterministic budget. All use archived global pose as movable hint, no fixed positions. Central revised from blocked star to compact 3-direction hall with two fed branches. Bbox max4200m2 (research preference) and compactness objective.'))
 out=dict(name=name,events=[],scope='exploratory layout from executable concepts; fixed nonpublic graph and original task; architectural shape acceptance independently checked')
 start=time.monotonic()
 try:
  q=coordinate(p,work,s,options,budget=6,exact=False,seed=11,clearance=3.2,hint=hint,constrain=guard,footprint=('assembly',None,support),report_time=True,workers=2)
  out['position']=q;C.write(folder/'position.json',q);print(name,'COORD',q['status'],len(q.get('boxes',{})),flush=True)
  if 'state' in q:
   row,tr=assess(p,g,s,c,q,CTRL,11);out['assessment']=row;out['repair']=tr;print(name,'ASSESS',row.get('errors'),flush=True)
   if row.get('plan') and 'columns' in row['plan']:
    intent=dict(version=g['version'],graph=g,sizes=s,concept=c,internal=d['internal'],area_policy=d['area_policy']);check=measure(C.P0,intent,row['plan']);out['check']=check;out['concept_actual']=C.actual_concept(name,d,row['plan']);out['accepted']=not row['errors'] and not check['errors']
 except Exception as exc:out['error']=type(exc).__name__+': '+str(exc);print(name,'ERROR',exc,flush=True)
 out['seconds']=round(time.monotonic()-start,3);C.write(folder/'result.json',out);print('RESULT',name,out.get('accepted'),flush=True)
if __name__=='__main__':run(sys.argv[1])

