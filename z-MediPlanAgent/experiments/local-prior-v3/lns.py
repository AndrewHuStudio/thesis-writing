from extended import *
from shapely.geometry import Polygon,box
from itertools import permutations
def target(a):
 pl=a['study']['trials'][0]['plan'];bs=pl['boxes'];pocket=a['readback']['enclosure']['voids'][0];poly=Polygon(pocket['outline'],pocket['holes'])
 group={k:pl['groups'].get(k,'FOY' if k=='$hall' else k) for k in bs};cand=[]
 for x,y in permutations(pocket['spaces'],2):
  if group[x]==group[y]:continue
  A,B=bs[x],bs[y]
  for j in [0,1]:
   k=1-j;gap=B[j]-A[j+2];lo=max(A[k],B[k]);hi=min(A[k+2],B[k+2])
   if gap<.05 or hi-lo<.3:continue
   region=box(*( [A[j+2],lo,B[j],hi] if j==0 else [lo,A[j+2],hi,B[j]] ))
   coverage=region.intersection(poly).area/region.area
   if coverage<.9:continue
   cand.append((region.intersection(poly).area,x,y,j,gap,hi-lo))
 if not cand:return None
 ar,x,y,j,gap,span=max(cand);return dict(a=x,b=y,axis=j,gap=gap,span=span,covered=ar,groups=[group[x],group[y]],pocket=pocket)
def run(name):
 a=read(P/f'{name}_warm_joint.json');p=read(BASE/'caseB_input.json')['problem'];o=a['proposal']['intent'];control=a['control'];t=a['study']['trials'][0]
 diagnostic=target(a);print('LNS TARGET',name,diagnostic,flush=True)
 if diagnostic is None:
  write(f'{name}_lns.json',dict(errors=['no measured opposite pair']));return
 trace=next(z for tr in t['trace'] for z in tr.get('tested',[]) if z.get('plan_id')==t['metrics']['plan_id'])
 model,ms=clone_model();ms=ms.replace('    return m, origin, rects, choices','    m._local_physical = physical\n    return m, origin, rects, choices')
 localenv=dict(ORIGINAL_MODEL.__globals__);exec(compile(ms,'<local-pair-refit>','exec'),localenv);model=localenv['model'];receipt=[]
 def wrap(p,o,control,variants,*,bundled=False):
  m,origin,rects,choices=model(p,o,control,variants,bundled=bundled)
  physical=m._local_physical
  x='FOY' if diagnostic['a']=='$hall' else diagnostic['a'];y='FOY' if diagnostic['b']=='$hall' else diagnostic['b'];j=diagnostic['axis'];k=1-j
  A,B=physical[x],physical[y]
  gap=m.new_int_var(0,1000,'target_gap_dm')
  m.add(gap==B[j]-A[j+2]);span=max(1,round(10*diagnostic['span']*.75))
  m.add(A[k]+span<=B[k+2]);m.add(B[k]+span<=A[k+2])
  # Keep unrelated units' selected internal variants. All positions remain jointly solved.
  groups={h['name']:g['name'] for g in o['groups'] for h in g['hubs']}
  frozen=[]
  for key,i in trace['alternatives'].items():
   if groups[key] not in diagnostic['groups']:m.add(choices[key]==i);frozen.append(key)
  obj=m.proto.objective
  raw=sum(int(c)*m.get_int_var_from_proto_index(v) for v,c in zip(obj.vars,obj.coeffs))
  m.minimize(raw+20*gap)
  for key,values in trace['bounds'].items():
   if key in rects:
    for var,v in zip(rects[key],values):m.add_hint(var,v)
  for key,i in trace['alternatives'].items():m.add_hint(choices[key],i)
  ss=cp.CpSolver();ss.parameters.max_time_in_seconds=2;ss.parameters.num_search_workers=1;ss.parameters.fix_variables_to_their_hinted_value=True
  st=ss.solve(m);row=dict(status=ss.status_name(st),frozen_variants=frozen,variables=len(m.proto.variables),constraints=len(m.proto.constraints))
  if st in (cp.OPTIMAL,cp.FEASIBLE):
   m.clear_hints()
   for idx in range(len(m.proto.variables)):
    var=m.get_int_var_from_proto_index(idx);m.add_hint(var,ss.value(var))
   row['full_hint']=True
  receipt.append(row);print('LNS HINT',name,row,flush=True)
  return m,origin,rects,choices
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 out=dict(mode='diagnostic_lns',problem_sha=fingerprint(p),proposal=a['proposal'],control=control,diagnostic=diagnostic,main_time_limit=12,hint_limit=2)
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='unchanged topology'),get);assert org['intent']==a['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  le=dict(env);le.update(model=wrap,options=variant_options,detail=fixed_grid_detail)
  exec(compile(src,'<local-lns-solve>','exec'),le)
  with patch.object(sk,'solve',le['solve']):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='diagnostic local area contact'),get)
  out['study']=g;out['hint_receipt']=receipt;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errors=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl);assert not q['errors'] and not errors and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   old=a['study']['trials'][0]['plan'];assert old['access']==pl['access']
   def dp(z):return sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert dp(old)==dp(pl)
   d=diagnostic;gap=pl['boxes'][d['b']][d['axis']]-pl['boxes'][d['a']][d['axis']+2]
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=enclosure(pl),same_access=True,same_nonentry_openings=True,target_gap_m=gap)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write(f'{name}_lns.json',out);print('LNS DONE',name,out.get('errors','PASS'),out.get('readback',{}).get('target_gap_m'),out.get('readback',{}).get('enclosure',{}).get('unassigned_m2'),flush=True)
if __name__=='__main__':
 for n in ['chain','ring']:run(n)

