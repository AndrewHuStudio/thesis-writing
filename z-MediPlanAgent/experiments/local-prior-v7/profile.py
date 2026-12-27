"""History-based shape regularization; separate pre-specified profile runs."""
from pathlib import Path
import json,math,inspect
from collections import Counter
from unittest.mock import patch
import joint as J
P=Path(__file__).resolve().parent;OUT=P/'profile';OUT.mkdir(exist_ok=True)
stats=J.read(P/'historical_joint_evidence.json')['aspect_distributions'];orig=J.build
J.v6['audit'].__globals__['Counter']=Counter
def build(p,o,control,ref,trial,style,locked=None):
 m,R,origin,G=orig(p,o,control,ref,trial,style,locked);cost=[]
 commons={c['id']:c for c in o['centres']}
 hubs={h['name'] for g in o['groups'] for h in g['hubs']}
 for k,b in R.items():
  dim=[m.new_int_var(1,1000,'shape_net_dimension') for _ in range(2)]
  for j in range(2):m.add(dim[j]==b[j+2]-b[j]-2)
  l=m.new_int_var(1,1000,'long');s=m.new_int_var(1,1000,'short');m.add_max_equality(l,dim);m.add_min_equality(s,dim)
  role=p['rooms'].get(k,{}).get('kind','hall' if k in hubs or commons.get(k,{}).get('use')=='hall' else 'corridor')
  # Median is a soft shape prior in ratio space; no actual dimensions imposed from cases.
  if role in stats:
   med=round(100*stats[role]['median']);dev=m.new_int_var(0,1000000,'historical_ratio_deviation');m.add_abs_equality(dev,100*l-med*s);scaled=m.new_int_var(0,10000,'ratio_deviation_dm');m.add(100*scaled>=dev);cost.append(3*scaled)
  target=max(p['rooms'][k]['area'],p['rooms'][k].get('minimum',0)) if k in p['rooms'] else commons.get(k,{}).get('area',9.6)
  ar=m.new_int_var(0,1000000,'nominal_area_dm2');m.add_multiplication_equality(ar,dim);excess=m.new_int_var(0,1000000,'planning_excess_dm2');m.add_max_equality(excess,[ar-round(105*target),0]);em=m.new_int_var(0,10000,'planning_excess_m2');m.add(100*em>=excess);cost.append(28*em)
 po=m.proto.objective;original=sum(int(c)*m.get_int_var_from_proto_index(i) for i,c in zip(po.vars,po.coeffs));m.minimize(original+sum(cost));return m,R,origin,G
# Runner supports unseen 24-room task using previously frozen actual taskbook, not a target geometry.
src=inspect.getsource(J.run).replace("'v5chain':P5/'chain_complex_adaptive.json'","'v5chain':P5/'chain_complex_adaptive.json','new24':P5/'pressure/column_safe_new24_ring.json'")
src=src.replace("p=TASK;trial=V.contract(shape);trial.update(r);trial['mode_name']=shape","p=ref['task'] if r['ref']=='new24' else TASK;trial=copy.deepcopy(ref['contract']) if r['ref']=='new24' else V.contract(shape);trial.update(r);trial['mode_name']=shape")
env=dict(J.__dict__);env['write']=lambda n,d:(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
exec(compile(src,'<profile-runner>','exec'),env)
spec=[
 dict(id='ring_profile42',shape='ring',ref='v6ring',seed=42,radius=35,ir=1,coverage_min_pct=78,gap_weight=22,route_weight=3,interface_reward=40),
 dict(id='chain_profile42',shape='chain',ref='v6chain',seed=42,radius=35,ir=1,coverage_min_pct=70,gap_weight=22,route_weight=3,interface_reward=40),
 dict(id='new24_profile43',shape='ring',ref='new24',seed=43,radius=35,ir=1,coverage_min_pct=70,gap_weight=22,route_weight=3,interface_reward=40)]
(OUT/'protocol.json').write_text(json.dumps(dict(scenarios=spec,seconds_each=65,history='training fold0 normalized medians, penalty absolute ratio deviation; role not observed omit penalty',soft_area='penalty 28 per excess m2 over 105% task target; does not narrow old hard room caps',scope='same fixed geometry task and topology; distinct new24 task separately'),ensure_ascii=False,indent=2),encoding='utf8')
with patch.object(J,'build',build):
 for r in spec:
  print('PROFILE START',r,flush=True);env['run'](r)
