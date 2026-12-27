"""Follow-up: actual shared interfaces require 2.4m opening, no automatic narrower fallback."""
import compact as K
import v6 as A
from v6 import *
from pathlib import Path
P=Path(__file__).resolve().parent;OUT=P/'portal_safe';OUT.mkdir(exist_ok=True)
import layout_engine.interfaces as I
from layout_engine.packing import Conflict
original=I.connect
def connect(p,o,plan,footprint,fit,join):
 def strict(a,b,kind='door',width=1.1):
  if kind=='open' and width<2.4:raise Conflict('public junction minimum 2.4m',a,b)
  return join(a,b,kind,width)
 return original(p,o,plan,footprint,fit,strict)
def opening_constraints(m,R,p,o,control):
 pitch=round(control['pitch']*10);pairs=[]
 for g in o['groups']:
  for h in g['hubs']:
   for k in h['rooms']:pairs.append((k,h['name'],22 if p['rooms'][k]['kind'] not in ('registration','pharmacy_counter') else 40))
 pairs += [(a,b,30) for a,b in list(o['links'])+list(o['attach'].items())]
 # Candidate crossing coordinate exists on actual common wall, away from every fixed grid post.
 N=1000
 all_open=[]
 for a,b,w in pairs:
  A0,B=R[a],R[b];dirs=[]
  X=m.new_int_var(0,N,'opening_x');Y=m.new_int_var(0,N,'opening_y');xy=[X,Y]
  for i in range(4):
   j=i%2;k=1-j;q=m.new_bool_var('opening_side');dirs.append(q)
   m.add(A0[i]==B[(i+2)%4]).only_enforce_if(q);m.add(xy[j]==A0[i]).only_enforce_if(q)
   margin=math.ceil(w/2)
   for z in [A0,B]:
    m.add(xy[k]>=z[k]+margin).only_enforce_if(q);m.add(xy[k]<=z[k+2]-margin).only_enforce_if(q)
   # if wall is near a column axis, corresponding tangential opening center must be remote from column grid.
   rx=m.new_int_var(0,pitch-1,'opening_phase_normal');ry=m.new_int_var(0,pitch-1,'opening_phase_tangent')
   m.add_modulo_equality(rx,xy[j],pitch);m.add_modulo_equality(ry,xy[k],pitch)
   far=m.new_bool_var('normal_far');tan=m.new_bool_var('tangent_far')
   m.add(rx>=7).only_enforce_if(far);m.add(rx<=pitch-7).only_enforce_if(far)
   m.add(ry>=margin).only_enforce_if(tan);m.add(ry<=pitch-margin).only_enforce_if(tan)
   m.add_bool_or([q.Not(),far,tan])
  m.add_exactly_one(dirs);all_open.append((a,b,w,X,Y))
 return all_open
def safer(p,o,control,ref,trial,style,locked=None):
 m,R,origin,G=A.refinebuild(p,o,control,ref,trial,style,locked);opening_constraints(m,R,p,o,control);return m,R,origin,G
def adapt(ref,trial):
 env=dict(C.ENV);env['build']=safer;env['audit']=A.audit
 src=C.S.replace('e=enclosure(plan);groups=defaultdict(list)','audit(p,o,plan);e=enclosure(plan);groups=defaultdict(list)')
 exec(compile(src,'<portal-safe-shared-cells>','exec'),env);return env['solver_adapter'](ref,trial,'complex_adaptive',60)
if __name__=='__main__':
 # Initial is actual compact verified geometry, not a target historical plan. All fixed inputs same.
 old=A.P;A.P=OUT
 for shape,form,seed in [('chain','three_face',42)]:
  source=read(P/'compact'/f'{shape}_{form}_{seed}.json')
  fixed=source['initial'];stub=lambda *args,**kwargs: fixed['trials'][0]['plan']
  # Use actual generate twice, including strict portal fitting in refinement. Initial replay is explicitly logged.
  def replay(*args,**kwargs):return stub
  with patch.object(A,'initial_adapter',replay),patch.object(A,'refined_adapter',adapt),patch.object(I,'connect',connect):
   A.execute(shape,form,seed)
