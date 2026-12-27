from run import *
from ortools.sat.python import cp_model as cp
import time
# Equal additional compute budget 12s, matching historical geometry hint (not target built truth).
base_solve=sk.solve
src=inspect.getsource(base_solve);old='solver.parameters.max_time_in_seconds = 6 if len(hubs) > 10 else 4'
assert src.count(old)==1
src=src.replace(old,'solver.parameters.max_time_in_seconds = 12')
env=base_solve.__globals__
# Exec into a copy would disconnect later patch globals; define then swap __globals__ by injecting explicit dependencies at run.
def extended_model(name,mode):
 a=read(BASE/f'caseB_{name}_prior.json');t=a['study']['trials'][0]
 trace=next(z for tr in t['trace'] for z in tr.get('tested',[]) if z.get('plan_id')==t['metrics']['plan_id'])
 model=ORIGINAL_MODEL if mode=='warm_base' else clone_model(cell=True,grid=True,contour=True)[0]
 receipt=[]
 def wrapped(p,o,control,variants,*,bundled=False):
  m,origin,rects,choices=model(p,o,control,variants,bundled=bundled)
  for k,values in trace['bounds'].items():
   if k in rects:
    for var,v in zip(rects[k],values):m.add_hint(var,v)
  for k,i in trace['alternatives'].items():
   if k in choices and i<len(variants[k]):m.add_hint(choices[k],i)
  ss=cp.CpSolver();ss.parameters.max_time_in_seconds=2;ss.parameters.num_search_workers=1
  ss.parameters.fix_variables_to_their_hinted_value=True
  start=time.monotonic();st=ss.solve(m)
  row=dict(status=ss.status_name(st),seconds=round(time.monotonic()-start,3),variables=len(m.proto.variables),constraints=len(m.proto.constraints),variants={k:len(v) for k,v in variants.items()})
  if st in (cp.OPTIMAL,cp.FEASIBLE):
   m.clear_hints()
   for j in range(len(m.proto.variables)):
    var=m.get_int_var_from_proto_index(j);m.add_hint(var,ss.value(var))
   row['full_hint']=True
  else:row['full_hint']=False
  receipt.append(row);print('HINT',name,mode,row,flush=True)
  return m,origin,rects,choices
 return wrapped,receipt
def experiment(name,mode):
 a=read(BASE/f'caseB_{name}_prior.json');p=read(BASE/'caseB_input.json')['problem'];o=a['proposal']['intent'];control=a['controls'];start=time.monotonic()
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 out=dict(mode=mode,problem_sha=fingerprint(p),proposal=a['proposal'],control=control,historical_plan_sha=a['readback']['check']['plan_id'],main_time_limit=12,hint_limit=2)
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='exact replay'),get);assert org['intent']==a['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  model,receipt=extended_model(name,mode)
  options=ORIGINAL_OPTIONS if mode=='warm_base' else variant_options
  detail=original_detail if mode=='warm_base' else fixed_grid_detail
  localenv=dict(env);localenv.update(model=model,options=options,detail=detail)
  exec(compile(src,'<isolated-extended-solve>','exec'),localenv)
  with patch.object(sk,'solve',localenv['solve']):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='equal extended budget probe'),get)
  out['study']=g;out['hint_receipt']=receipt;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errors=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
   assert not q['errors'] and not errors and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   old=a['study']['trials'][0]['plan'];assert old['access']==pl['access']
   def dp(z):return sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert dp(old)==dp(pl)
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=enclosure(pl),same_access=True,same_nonentry_openings=True)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 out['seconds']=round(time.monotonic()-start,3);write(f'{name}_{mode}.json',out);print('DONE',name,mode,out.get('errors','PASS'),out['seconds'],flush=True)
if __name__=='__main__':
 for n in ['chain','ring']:
  for m in ['warm_base','warm_joint']:
   print('START',n,m,flush=True);experiment(n,m)

