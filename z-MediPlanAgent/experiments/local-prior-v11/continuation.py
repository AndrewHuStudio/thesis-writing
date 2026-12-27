"""Fixed no-residual mask continuation from real structure-bearing candidates.
No room positions frozen; exact prior structure phase retained; strict mask forces actual room occupancy."""
from pathlib import Path
import sys,inspect
import joint_phase as J
src=inspect.getsource(J.run)
src=src.replace("REF=rr['assessment']['plan'];e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))", """old_seed=42 if phase==0 else 43
 parent=read(P/f'joint_phase{phase}_{old_seed}.json')
 def quality(v):
  r=U.enclosure(dict(boxes=v['boxes'],doors=[z|dict(kind='entry') for z in v['doors'] if z['kind']=='interface']))
  return (r['unassigned_m2']+sum(r['wall_cavities_m2']),r['axis_holes'],v['shell'])
 idx,prior=min(enumerate(parent['candidates']),key=lambda iv:quality(iv[1]))
 REF=rr['assessment']['plan']|dict(boxes=prior['boxes'],doors=prior['doors'],courts=[])
 e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))
 print('CONTINUATION',phase,'parent candidate',idx,'source residual',e['unassigned_m2'],flush=True)""")
src=src.replace("cfg=dict(id=f'joint_phase{phase}_{seed}',seed=seed,radius_dm=36,index_radius=2,seconds=100)","cfg=dict(id=f'continue_phase{phase}_{seed}',phase=phase,seed=seed,radius_dm=25,index_radius=1,seconds=100,parent_candidate=idx)")
src=src.replace("src=src[:x]+block+src[y:];src=src.replace('return m,R,I,L,cats,doors,shell,per,active,ax','return m,R,I,L,inside,doors,shell,per,active,ax')","src=src.replace('shell-2434*10000',f'shell-{round(e[\"shell_m2\"])*10000}')")
src=src.replace("src=src.replace(\"active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))\",\"active.update(raw)\")","")
src=src.replace("square(m,xy,[x,y],39,'shift');m.add(sx==x)","pk=f'{x},{y}'; m.add_hint(q,pk in prior['actual_columns']); m.add_hint(sx,round(prior['actual_columns'].get(pk,[x/10,y/10])[0]*10));m.add_hint(sy,round(prior['actual_columns'].get(pk,[x/10,y/10])[1]*10));square(m,xy,[x,y],39,'shift');m.add(sx==x)")
src=src.replace("categories=[[i,j,'inside' if self.value(z) else 'outside'] for (i,j),z in cats.items()]","categories=[[i,j,z] for (i,j),z in cats.items()]")
src=src.replace("rr=read(P/f'phase{phase}_seed{seed}'/'result.json')","rr=read(P/f'phase{phase}_seed{42 if phase==0 else 43}'/'result.json')")
env=dict(J.__dict__);exec(compile(src,'<fixed-no-residual-continuation>','exec'),env)
if __name__=='__main__':env['run'](int(sys.argv[1]),int(sys.argv[2]))
