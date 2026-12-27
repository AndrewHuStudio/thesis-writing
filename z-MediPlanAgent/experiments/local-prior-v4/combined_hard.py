"""Combine actual interlock and continuous global shared-line partition; diagnostic only."""
import partition as part
from partition import *
import inspect as inspect_module
from shapely.geometry import Polygon,box
from itertools import permutations
REF=read(P/'chain_local_interlock.json');trial=contract('chain');trial['warm_start_sha']=REF['readback']['check']['plan_id'];trial['intent']['interlock_preference']['status']='confirmed geometric hypothesis; preserve positive envelope overlap, never overlap actual cells'
warm=REF['study']['trials'][0]['plan'];prior_build=part.build
def targets():
 vals=[]
 for pocket in REF['readback']['enclosure']['voids']:
  poly=Polygon(pocket['outline'],pocket['holes']);c=[]
  for a,b in permutations(pocket['spaces'],2):
   A=warm['boxes'][a];B=warm['boxes'][b]
   for j in [0,1]:
    k=1-j;gap=B[j]-A[j+2];lo=max(A[k],B[k]);hi=min(A[k+2],B[k+2])
    if gap<=.05 or hi-lo<.3:continue
    coords=[A[j+2],lo,B[j],hi] if j==0 else [lo,A[j+2],hi,B[j]]
    reg=box(*coords);area=reg.intersection(poly).area
    if area/reg.area>=.9:c.append((area,a,b,j,gap,hi-lo))
  if c:
   area,a,b,j,gap,span=max(c);vals.append(dict(a=a,b=b,axis=j,gap=gap,span=span,covered=area,pocket_area=pocket['axis_m2']))
 return vals
targets_=targets();write('combined_diagnostic_targets.json',targets_);print('TARGETS',targets_,flush=True)
def combined_build(p,o,control,ref,trial,style,locked=None):
 m,R,origin,groups=prior_build(p,o,control,ref,trial,'interlock_diagnostic',None)
 old={('FOY' if k=='$hall' else k):v for k,v in ref['boxes'].items()}
 for j in [0,1]:
  by=defaultdict(list)
  for k,b in R.items():
   for i in [j,j+2]:by[round(old[k][i]*10)].append(b[i])
  last=None
  for x in sorted(by):
   z=by[x][0]
   for a in by[x][1:]:m.add(a==z)
   if last is not None:m.add(z>=last)
   last=z
 gs=[]
 for t in targets_:
  a,b,j=t['a'],t['b'],t['axis'];a='FOY' if a=='$hall' else a;b='FOY' if b=='$hall' else b;k=1-j
  A,B=R[a],R[b];g=m.new_int_var(0,800,'measured_gap_dm');m.add(g==B[j]-A[j+2]);m.add(g==0);span=max(1,round(10*t['span']*.75))
  m.add(A[k]+span<=B[k+2]);m.add(B[k]+span<=A[k+2]);gs.append(g)
 obj=m.proto.objective;cost=sum(int(c)*m.get_int_var_from_proto_index(v) for v,c in zip(obj.vars,obj.coeffs))
 m.minimize(cost+20*sum(gs))
 return m,R,origin,groups
src=inspect_module.getsource(part.solver_adapter)
src=src.replace('pool.samples[::-1][:24]','pool.samples[::-1][:64] + pool.samples[:4]')
env=dict(part.solver_adapter.__globals__);env['build']=combined_build;exec(compile(src,'<combined-interlock-shared-partition>','exec'),env)
p=TASK;o=trial['proposal'];control=trial['control'];data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
get=lambda ks:{k:data[k] for k in ks}
out=dict(style='combined_hard_targets',contract=trial,locked=None,seconds_limit=24,targets=targets_)
try:
 org=organize(dict(brief_revision=1,intent=o,decision='same graph, interlock-preserving shared partition'),get);assert org['intent']==REF['topology']['intent'];data[ORG]=(1,org);out['topology']=org
 with patch.object(sk,'solve',env['solver_adapter'](warm,trial,'combined_hard_targets',24)):
  g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='combined actual geometry diagnostic'),get)
 out['study']=g;t=g['trials'][0]
 if t['errors']:out['errors']=t['errors']
 else:
  pl=t['plan'];q=measure(p,org['intent'],pl);paths,err=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
  assert not q['errors'] and not err and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
  assert warm['access']==pl['access']
  dp=lambda z:sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
  assert dp(warm)==dp(pl)
  out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=enclosure(pl),same_nonentry_openings=True,same_access=True)
except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
write('chain_combined_hard_targets.json',out);print('RESULT',out.get('errors','PASS'),out.get('readback',{}).get('enclosure',{}).get('unassigned_m2'),flush=True)


