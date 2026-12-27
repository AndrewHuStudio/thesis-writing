"""Local exact partition independent task: 3 functional pods, 2 matched seeds, same hard contracts."""
from pathlib import Path
import sys,inspect,json
P=Path(__file__).resolve().parent;V15=P.parent/'local-prior-v15';sys.path.insert(0,str(V15))
import pods as Q
from fit import read,write
hist=read(P/'historical_priors.json')['source_profiles'];anchor=17.5
src=inspect.getsource(Q.solve)
src=src.replace("cost.append(dev)","""cost.append(dev)
  typ='hall/waiting' if r['kind']=='hall' else r['kind']
  hh=HIST.get(typ,{})
  if typ!='traffic' and 'aspect' in hh and 'area_anchor_ratio' in hh:
   mn=m.new_int_var(1,max(w,h),'hist_short');mx=m.new_int_var(1,max(w,h),'hist_long')
   m.add_min_equality(mn,d);m.add_max_equality(mx,d)
   dd=m.new_int_var(0,100000,'hist_aspect_dev')
   m.add_abs_equality(dd,100*(3*mx-2)-round(100*hh['aspect']['median'])*(3*mn-2))
   dm=m.new_int_var(0,10000,'hist_shape_m');m.add(1000*dm>=dd)
   target=max(r['low'],min(r['high'],hh['area_anchor_ratio']['median']*ANCHOR))
   a=m.new_int_var(0,100000,'hist_area_dev');m.add_abs_equality(a,ar-round(target*100));half=m.new_int_var(0,100000,'hist_area_weight');m.add(2*half>=a)
   cost.append(HW*(250*dm+half))""")
src=src.replace("solver.parameters.num_search_workers=4","solver.parameters.num_search_workers=1")
src=src.replace("(P/f'pod_{kind}_{seed}_{w}_{h}.json')","(OUT/f'local_{ARM}_{kind}_{seed}.json')")
for kind,w,h in [('A',52,39),('B',39,39),('S',39,26)]:
 for seed in (71,72):
  for arm in ('baseline','history'):
   env=dict(Q.__dict__);env.update(OUT=P,ARM=arm,HW=int(arm=='history'),HIST=hist,ANCHOR=anchor)
   exec(compile(src,'<paired-history-pod>','exec'),env)
   env['solve'](kind,seed,w,h,8)
