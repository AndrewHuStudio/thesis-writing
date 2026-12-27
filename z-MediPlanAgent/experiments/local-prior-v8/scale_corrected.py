"""Scale correction: apply the existing frozen programme-area policy in actual review and use original layer sweep."""
from pathlib import Path
import json,copy,sys,time
from unittest.mock import patch
import scale as S
from scale import *
P=Path(__file__).resolve().parent;ROOT=P.parents[1];OUT=P/'scale_corrected';OUT.mkdir(exist_ok=True)
from layout_engine.programme_area import effective
from layout_engine.form_lines import sweep
from layout_engine.floor_policy import wall_load
def verify(p,o,g,sizes,pose,ref,seed,cap):
 eff=effective(p,o['area_policy'])
 # Use original area policy effective project for the original floor checker, and original project for measure.
 orig=FC.posts
 def anchored(plan,pitch,seed,extra,record,reference=None):return orig(plan,pitch,seed,extra,record,reference=ref['grid'])
 with patch.object(FC,'posts',anchored):row=assemble(eff,g,sizes,pose,ref['reference_pitch'],seed)
 if row.get('errors'):
  second=review_with_grid(eff,g,sizes,pose,ref['reference_pitch'],seed);second['fixed_grid_errors']=row['errors'];row=second
 if row.get('plan'):
  pl=row['plan'];q=measure(p,o,pl);row['actual_measure']=q;row['width_audit']=S.net_width(pl,g);row['same_grid']=pl.get('grid')==ref['grid'];row['width_failures']=[k for k,v in row['width_audit'].items() if not v['pass_width']]
  row['public_openings']=[dict(a=d['a'],b=d['b'],width=d['width']) for d in pl['doors'] if d['kind']=='open']
  dp=lambda z:{tuple(sorted([x['a'],x['b']]))+(x['kind'],) for x in z['doors']}
  row['same_graph_actual']=dp(pl)==dp(ref);row['strict_errors']=q['errors']+(['budget'] if q['footprint']>cap+.001 else [])+(['net width '+','.join(row['width_failures'])] if row['width_failures'] else [])+(['public opening'] if any(x['width']<2.4 for x in row['public_openings']) else [])+(['changed door graph'] if not row['same_graph_actual'] else [])
 return row
def run(name,seed,cap,target):
 src=ROOT/'workspace/acceptance/06-1223'/name;p=read(src/'input.json')['project'];st=read(src/'layout-replay.json')['study'];o=st['intent'];reference=st['trials'][0]['plan'];g=copy.deepcopy(o['graph']);sizes=copy.deepcopy(o['sizes']);eff=effective(p,o['area_policy']);eff=eff|dict(gross=[p['gross'][0],cap])
 for e in g['relations']:
  if e['type']=='open' and e['level']=='must':e['width']=max(2.4,e.get('width',1.8))
 for k,v in sizes.items():
  need=S.width_need(g,k)
  if need:v['short']=max(v['short'],need[0]-.2)
 out=dict(task=p,topology=o,ref_plan=reference,reference_measure=measure(p,o,reference),budget=dict(task_gross=p['gross'],research_cap=cap,soft_target=target),seed=seed,trace=[],trials=[])
 pose=dict(boxes=reference['boxes'],gates=schedule(reference));init=copy.deepcopy(pose)
 # Baseline true regenerated widened openings, same geometry; no claim of joint optimization.
 try:row=verify(p,o,g,o['sizes'],pose,reference,seed,cap);out['initial']=row;print('REGENERATED',name,row.get('errors'),row.get('strict_errors'),flush=True)
 except Exception as exc:out['initial']=dict(errors=[str(exc)])
 (OUT/(name+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
 intent=o|dict(graph=g,sizes=sizes);profile=dict(consult=[1.19,1.357,1.512],depth=[3.616,4.353,5.252])
 for ix,j in enumerate([0,1,0,1]):
  control=dict(radius=35,budget=.35,seed=seed,pitch=reference['reference_pitch'],shell_dm2=wall_load(pose['boxes']))
  # original form_lines solver already includes global area bounds prior to detail
  try:r=sweep(eff,intent,pose,j,profile,control)
  except Exception as exc:r=dict(status='ERROR',error=str(exc))
  out['trace'].append({k:v for k,v in r.items() if k!='position'});print('SWEEP',name,j,r.get('status'),r.get('error'),flush=True)
  if 'position' in r:pose=r['position']
  if ix%2==1:
   try:row=verify(p,o,g,sizes,pose,reference,seed,cap);out['trials'].append(row);print('REVIEW',name,row.get('errors'),row.get('strict_errors'),flush=True)
   except Exception as exc:out['trials'].append(dict(errors=[str(exc)]))
   (OUT/(name+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
   if out['trials'][-1].get('strict_errors')==[] and not out['trials'][-1].get('errors'):out['accepted']=len(out['trials'])-1;break
 (OUT/(name+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print('SCALE CORRECTED',name,out.get('accepted'),flush=True)
if __name__=='__main__':
 for a in [('medium',42,2500,2350),('large',43,4500,4300)]:run(*a)
