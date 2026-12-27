"""Identical V11 full geometry continuation; optional source-history soft objective only."""
from pathlib import Path
import sys,json,inspect
P=Path(__file__).resolve().parent;V11=P.parent/'local-prior-v11';V10=P.parent/'local-prior-v10';Z=P.parents[1]
sys.path[:0]=[str(V11),str(V10),str(P.parent/'local-prior-v9'),str(Z)]
import joint_phase as J
from fit import read
arm=sys.argv[1];seed=int(sys.argv[2]);sec=int(sys.argv[3]) if len(sys.argv)>3 else 100
hist=read(P/'task46_priors.json')['nodes'];weight=int(arm=='history')
wrapper=(V11/'recess_cut_corrected.py').read_text(encoding='utf-8-sig')
prefix=wrapper.rsplit('env=dict(J.__dict__)',1)[0];context={'__name__':'__main__','__file__':str(V11/'recess_cut_corrected.py')};exec(compile(prefix,'<same-v11-protocol>','exec'),context)
src=context['src']
# Only output path and equal thread/time/candidate limits. Input artifacts remain old read-only.
src=src.replace("seconds=100,parent_candidate=idx",f"seconds={sec},parent_candidate=idx")
src=src.replace("fp=P/(cfg['id']+'.json')","fp=OUT/(ARM+'_'+str(seed)+'.json')")
src=src.replace("solver.parameters.num_search_workers=4","solver.parameters.num_search_workers=2")
src=src.replace("self.rows.append(dict(boxes=geom","self.rows.append(dict(boxes=geom")
# Stop at fixed callback budget for both arms; log actual count if fewer.
src=src.replace("objective=self.objective_value))","objective=self.objective_value))\n    if len(self.rows)>=12:self.stop_search()")
# Embed additional soft penalty on same geometric variables, after task area policy is defined.
marker="  for j in range(2):\n   for i in range(ranges[j][0],ranges[j+2][1]):"
extra="""  if k in HIST:
   hh=HIST[k];mn=m.new_int_var(1,1200,'history_short');mx=m.new_int_var(1,1200,'history_long');m.add_min_equality(mn,dim);m.add_max_equality(mx,dim)
   delta=m.new_int_var(0,10000000,'history_aspect_dev');m.add_abs_equality(delta,100*mx-round(hh['aspect']*100)*mn)
   dm=m.new_int_var(0,10000,'history_shape_m');m.add(1000*dm>=delta)
   areat=max(low,min(cap,hh['area_target']));ad=m.new_int_var(0,1000000,'history_area_dev');m.add_abs_equality(ad,area-round(areat*100));am=m.new_int_var(0,10000,'history_area_m2');m.add(100*am>=ad)
   cost.append(HW*(5*dm+am))
"""
insert="src=src.replace("+repr(marker)+","+repr(extra+marker)+");"
needle="env=dict(U.__dict__);exec(compile(src,'<phase-adaptive-build>','exec'),env)"
assert needle in src
src=src.replace(needle,insert+"env=dict(U.__dict__);env.update(HIST=HIST,HW=HW);exec(compile(src,'<history-geometry-objective>','exec'),env)")
env=dict(J.__dict__);env.update(OUT=P,ARM=arm,HIST=hist,HW=weight,add_recess_cuts=context['add_recess_cuts'])
exec(compile(src,'<same-v11-history-experiment>','exec'),env)
env['run'](1,seed)
