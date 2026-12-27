"""Actual structural bay/post solve with continuous clear-core transverse position variables."""
from pathlib import Path
import inspect,math,json,copy,itertools
from shapely import box
from unittest.mock import patch
import unified as U
P=Path(__file__).resolve().parent
import layout_engine.post_grid as PG
import layout_engine.floor_check as FC
src=inspect.getsource(PG.posts)
src=src.replace("    choices = {}","""
    cores={}
    for k,r in boxes.items():
        req=need(k)
        if not req:continue
        width,seat=req
        dims=[r[j+2]-r[j] for j in (0,1)];long=0 if dims[0]>=dims[1] else 1;trans=1-long
        lo=math.ceil((r[trans]+.1+seat)*100-1e-7);hi=math.floor((r[trans+2]-.1-seat)*100+1e-7);widthcm=round(width*100)
        if hi-lo<widthcm:raise Conflict('continuous clear-core width',k,hi-lo,widthcm)
        u=m.new_int_var(lo,hi-widthcm,'protected_core_position')
        cores[k]=dict(var=u,long=long,trans=trans,width=widthcm,lo=lo,hi=hi,along=(r[long]+.1,r[long+2]-.1))
    choices = {}
""")
src=src.replace("        d = m.new_int_var(0, round(shift * 100), \"shift\")","""
        for idx,pt in enumerate(opts):
            relevant=[]
            for k,c in cores.items():
                long_dim=c['long'];trans_dim=c['trans'];a,b=c['along']
                if pt[long_dim]+.18<=a+1e-8 or pt[long_dim]-.18>=b-1e-8:continue
                pmin=math.floor((pt[trans_dim]-.18)*100+1e-7);pmax=math.ceil((pt[trans_dim]+.18)*100-1e-7)
                if pmax<=c['lo'] or pmin>=c['hi']:continue
                relevant.append((c,pmin,pmax))
            if not relevant:continue
            selected=m.new_bool_var('selected_post_for_core');m.add(q==idx).only_enforce_if(selected);m.add(q!=idx).only_enforce_if(selected.Not())
            for c,lo,hi in relevant:
                a=m.new_bool_var('core_before_post');b=m.new_bool_var('core_after_post')
                m.add(c['var']+c['width']<=lo).only_enforce_if(a);m.add(c['var']>=hi).only_enforce_if(b);m.add_bool_or([selected.Not(),a,b])
        d = m.new_int_var(0, round(shift * 100), "shift")
""")
src=src.replace('solver.parameters.max_deterministic_time = 1','solver.parameters.max_deterministic_time = 1.0')
src=src.replace('columns=cols, grid=grid, bays=links, reference_pitch=pitch, shift_limit=shift','columns=cols, grid=grid, bays=links, reference_pitch=pitch, shift_limit=shift, protected_cores={k:dict(long=c["long"],trans=c["trans"],start=solver.value(c["var"])/100,width=c["width"]/100,along=list(c["along"])) for k,c in cores.items()}')
env=dict(PG.__dict__);env.update(math=math,need=U.need);exec(compile(src,'<original-structural-cp-plus-core-domains>','exec'),env);posts=env['posts']
# Actual review uses CP-selected door centers and same original fit/exterior/measure; substitute original structure only with joint column/core constraints.
source=inspect.getsource(U.actual_review)
a=source.index(' protected=core_boxes');b=source.index(' if row.get')
source=source[:a]+''' with patch.object(FC,'cuts',cuts),patch.object(FC,'posts',posts),patch.object(PG,'posts',posts):
  row=review_with_grid(EFFECTIVE,G,SIZES,pose,C['pitch'],seed)
'''+source[b:]
source=source.replace("  for k,z in protected.items():",'''  for k,c in pl['protected_cores'].items():
   j=c['long'];t=c['trans'];v=[0,0,0,0];v[j],v[j+2]=c['along'];v[t]=c['start'];v[t+2]=c['start']+c['width'];z=box(*v)''')
review_env=dict(U.__dict__);review_env['posts']=posts;exec(compile(source,'<joint-structural-review>','exec'),review_env);actual_review=review_env['actual_review']
def diagnostic():
 r=U.read(P/'dynamic_seed42.json');a=U.read(P/'pool_audit42.json');best=a['all'][0]['index'];v=r['solutions_geometry'][best];pl=dict(boxes=v['boxes'],doors=[{k:x for k,x in a.items() if k!='face'} for a in v['doors']]);out=dict(candidate=best,scope='structural feasibility diagnosis only; remaining exterior pocket prevents complete building acceptance',steps=[])
 for extra in (None,0,1,2):
  row=dict(extra=extra,seed=42)
  try:
   struct=posts(pl,7.8,42,extra,row);row['support']=struct
   for k,c in struct['protected_cores'].items():
    j=c['long'];t=c['trans'];v0=[0,0,0,0];v0[j],v0[j+2]=c['along'];v0[t]=c['start'];v0[t+2]=c['start']+c['width'];z=box(*v0);assert not any(z.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in struct['columns'])
   print('STRUCTURAL CORE',extra,row.get('status'),len(struct['columns']),flush=True);out['steps'].append(row);break
  except Exception as exc:row['error']=type(exc).__name__+': '+str(exc);print('STRUCTURAL CORE FAIL',extra,row['error'],flush=True);out['steps'].append(row)
 U.write('core_structure_diagnostic.json',out)
if __name__=='__main__':diagnostic()


