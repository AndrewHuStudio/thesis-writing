"""Frozen pressure plan: all variants equal 30s CP cap + 2s hint check where applicable."""
from pathlib import Path
import sys,json,copy,time
P=Path(__file__).resolve().parent;sys.path.insert(0,str(P))
import cell_partition as C
from cell_partition import *
P5=Path(__file__).resolve().parent;OUT=P5/'pressure';OUT.mkdir(exist_ok=True)
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda n,d:(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
plan=[
 dict(id='chain_seed43',shape='chain',style='complex_adaptive',seed=43,ref='v4',cold=False),
 dict(id='chain_seed44_new_start',shape='chain',style='complex_adaptive',seed=44,ref='v5',cold=False),
 dict(id='chain_cold42',shape='chain',style='complex_adaptive',seed=42,ref='v4',cold=True),
 dict(id='ring_seed43',shape='ring',style='complex_shared',seed=43,ref='v4',cold=False),
 dict(id='ring_cold44',shape='ring',style='complex_adaptive',seed=44,ref='v4',cold=True),
 dict(id='chain_area_perturb',shape='chain',style='complex_adaptive',seed=42,ref='v4',cold=False,perturb=dict(room='F1',target_delta_m2=2)),
 dict(id='new24_ring',shape='ring',style='complex_adaptive',seed=42,ref='caseA',cold=False)
]
write('protocol.json',dict(variants=plan,cp_limit_seconds=30,hint_check_limit_seconds=2,selection='same existing geometry-first acceptance, no retries or outcome-dependent tuning',failure='all results retained; CP UNKNOWN is not infeasible; CP feasible but readback fail retained',perturbation='one explicit task room target increases by 2m2 within original cap; unchanged all other task fields and hard relations'))
def source(r):
 n=r['shape'];p=copy.deepcopy(TASK);trial=V.contract(n)
 if r['ref']=='v4':ref=C.task_ref(n)
 elif r['ref']=='v5':ref=read(P5/'chain_complex_shared.json')
 else:
  ref=read(P5.parent/'local-prior-v2/caseA_ring_prior.json');p=read(P5.parent/'local-prior-v2/caseA_input.json')['problem']
  trial['proposal']=ref['proposal']['intent'];trial['intent']['public_graph']=trial['proposal']['links'];trial['intent']['clinical_groups']=trial['proposal']['units'];trial['task_sha']=fingerprint(p)
 if 'perturb' in r:
  k=r['perturb']['room'];p['rooms'][k]['area']+=r['perturb']['target_delta_m2'];assert p['rooms'][k]['area']<=p['rooms'][k]['cap']
 trial['task_sha']=fingerprint(p);trial['mode_name']=n
 trial['warm_start_sha']=ref['readback']['check']['plan_id'];control=copy.deepcopy(ref['study']['trials'][0]['control']);control['seed']=r['seed'];trial['control']=control
 trial['intent']['cell_complex']=dict(ownership='exactly_one_positive_inside_cell',exterior='positive-face path to exterior',reserve='explicit only',line_index_radius=0 if r['style']=='complex_shared' else 1,line_radius_dm=25,outer_shape='mask topology from legal design plus measured undesigned recess; all coordinates variable')
 return p,trial,ref,control
def adapter(cold):
 if not cold:return C.ENV['solver_adapter']
 s=C.S
 old='hs=hint.solve(m);full=hs in (cp.OPTIMAL,cp.FEASIBLE)'
 assert s.count(old)==1
 s=s.replace(old,'m.clear_hints();hs=cp.UNKNOWN;full=False')
 env=dict(C.ENV);exec(compile(s,'<cold-cell-complex-solver>','exec'),env)
 return env['solver_adapter']
def run(r):
 p,trial,ref,control=source(r);o=trial['proposal'];warm=ref['study']['trials'][0]['plan'];out=dict(pressure=r,contract=trial,task=p,reference=ref['readback']['check']['plan_id'],reference_plan=warm)
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='pressure unchanged topology'),get);assert org['intent']==ref['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(sk,'solve',adapter(r['cold'])(warm,trial,r['style'],30)):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='cell complex pressure'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errs=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
   assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   assert warm['access']==pl['access'];dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert dp(warm)==dp(pl);en=enclosure(pl);assert en['unassigned_m2']<=.001 and not en['wall_cavities_m2']
   proof=next(z['cell_complex'] for tr in t['trace'] for z in tr['tested'] if z.get('plan_id')==q['plan_id'])
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=en,same_nonentry_openings=True,same_access=True,cell_complex=proof)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write(r['id']+'.json',out);print('RESULT',r['id'],out.get('errors','PASS'),flush=True)
if __name__=='__main__':
 for r in plan:
  print('START',r,flush=True);run(r)

