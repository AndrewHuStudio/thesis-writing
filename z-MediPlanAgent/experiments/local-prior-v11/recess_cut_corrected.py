"""Adaptive whole-floor actual residual cuts generated from opposing physical faces."""
from pathlib import Path
import sys,inspect
import joint_phase as J
P=Path(__file__).resolve().parent
src=inspect.getsource(J.run)
src=src.replace("rr=read(P/f'phase{phase}_seed{seed}'/'result.json')","rr=read(P/f'phase{phase}_seed{42 if phase==0 else 43}'/'result.json')")
src=src.replace("REF=rr['assessment']['plan'];e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))", """parent=read(P/'continue_phase1_46_span_corrected.json')
 def quality(v):
  r=U.enclosure(dict(boxes=v['boxes'],doors=[z|dict(kind='entry') for z in v['doors'] if z['kind']=='interface']))
  return (r['unassigned_m2']+sum(r['wall_cavities_m2']),r['axis_holes'],v['shell'])
 idx,prior=min(enumerate(parent['candidates']),key=lambda iv:quality(iv[1]))
 REF=rr['assessment']['plan']|dict(boxes=prior['boxes'],doors=prior['doors'],courts=[])
 e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))
 print('CONTINUATION CUT',phase,idx,e['unassigned_m2'],flush=True)""")
src=src.replace("cfg=dict(id=f'joint_phase{phase}_{seed}',seed=seed,radius_dm=36,index_radius=2,seconds=100)","cfg=dict(id=f'continue_phase{phase}_{seed}_adaptive_recess_cut_corrected',phase=phase,seed=seed,radius_dm=25,index_radius=2,seconds=100,parent_candidate=idx)")
src=src.replace("src=src.replace(\"active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))\",\"active.update(raw)\")","")
src=src.replace("rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}","from layout_engine.floor_policy import span_limits,public_spans;span_limits(m,R,public_spans(C));add_recess_cuts(m,R,REF,U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface'])));rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}")
src=src.replace("square(m,xy,[x,y],39,'shift');m.add(sx==x)","pk=f'{x},{y}'; m.add_hint(q,pk in prior['actual_columns']); m.add_hint(sx,round(prior['actual_columns'].get(pk,[x/10,y/10])[0]*10));m.add_hint(sy,round(prior['actual_columns'].get(pk,[x/10,y/10])[1]*10));square(m,xy,[x,y],39,'shift');m.add(sx==x)")
def add_recess_cuts(m,R,ref,env):
 for z in env['voids']:
  a=z['bounds'];opts=[]
  for j in (0,1):
   t=1-j
   low=[k for k,r in ref['boxes'].items() if abs(r[j+2]-a[j])<1e-6 and min(r[t+2],a[t+2])-max(r[t],a[t])>1e-6]
   high=[k for k,r in ref['boxes'].items() if abs(r[j]-a[j+2])<1e-6 and min(r[t+2],a[t+2])-max(r[t],a[t])>1e-6]
   for u in low:
    for v in high:
     f=m.new_bool_var('recess_opposite_face_join');m.add(R[u][j+2]==R[v][j]).only_enforce_if(f);opts.append(f)
  if opts:m.add_bool_or(opts)
  print('ACTUAL OPPOSED FACE CUT',z['bounds'],len(opts),flush=True)
env=dict(J.__dict__);env['add_recess_cuts']=add_recess_cuts;exec(compile(src,'<residual-cut>','exec'),env)
if __name__=='__main__':env['run'](int(sys.argv[1]),int(sys.argv[2]))


