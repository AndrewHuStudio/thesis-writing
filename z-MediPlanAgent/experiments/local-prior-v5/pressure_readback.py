from pathlib import Path
import json,runpy,sys
from collections import Counter
P=Path(__file__).resolve().parent;OUT=P/'pressure';sys.path.insert(0,str(P))
ns=runpy.run_path(str(P/'readback.py'));validate=ns['validate_complex'];architecture=ns['architecture']
read=lambda p:json.loads(p.read_text(encoding='utf8'))
protocol=read(OUT/'protocol.json');rows=[]
followup=[dict(s,id='column_safe_'+s['id']) for s in protocol['variants'] if s['id'] in ['chain_seed43','ring_cold44','new24_ring']]
for s in protocol['variants']+followup:
 path=OUT/(s['id']+'.json')
 if not path.exists():rows.append(dict(id=s['id'],status='pending'));continue
 r=read(path);t=r.get('study',{}).get('trials',[{}])[0];tr=t.get('trace',[]);states=[{k:x.get(k) for k in ['status','hint_status','full_hint','variables','constraints','seconds_limit','solutions','elapsed']} for x in tr]
 row=dict(id=s['id'],shape=s['shape'],style=s['style'],seed=s['seed'],ref=s['ref'],cold=s['cold'],room_count=len(r['task']['rooms']),trace=states)
 if 'readback' not in r:
  row.update(status='rejected_or_incomplete',errors=r.get('errors'),solver_status=states[0]['status'] if states else None)
 else:
  ref=dict(topology=r['topology'],study=dict(trials=[dict(plan=r['reference_plan'])]))
  architecture.__globals__['TASK']=r['task']
  m=architecture(r,ref)
  validate.__globals__['REF']=ref
  c=validate(r['readback']['cell_complex'],t['plan'])
  assert m['unassigned']<=.001 and not m['wall_cavities'] and m['axis_holes']==0 and r['readback']['same_access'] and r['readback']['same_nonentry_openings']
  assert m['actual_overlap']<=.0001 and m['uniform_grid']
  if s['shape']=='chain':assert m['actual_group_interlock'] and all(z['occupied_overlap_m2']<.0001 for z in m['actual_group_interlock'])
  if s['cold']:assert not states[0]['full_hint']
  row.update(status='pass',quality=m,certificate=c)
  if 'perturb' in s:
   k=s['perturb']['room'];row['perturbed_actual_clear_m2']=m['clear_areas'][k];row['perturbed_target_m2']=r['task']['rooms'][k]['area'];assert row['perturbed_actual_clear_m2']>=row['perturbed_target_m2']-.001
 rows.append(row)
(OUT/'summary.json').write_text(json.dumps(dict(protocol=protocol,counts=Counter(r['status'] for r in rows if not r['id'].startswith('column_safe_')),followup_counts=Counter(r['status'] for r in rows if r['id'].startswith('column_safe_')),rows=rows),ensure_ascii=False,indent=2),encoding='utf8')
for r in rows:
 q=r.get('quality',{});c=r.get('certificate',{})
 print(r['id'],r['status'],r.get('solver_status'),r.get('errors'),{k:q.get(k) for k in ['unassigned','actual_group_interlock','net','footprint','patient','staff','short_steps']},c.get('positive_indoor'),c.get('positive_outdoor'),r.get('perturbed_target_m2'),r.get('perturbed_actual_clear_m2'))



