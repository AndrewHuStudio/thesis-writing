"""Bounded domain decomposition: solve patient/reference cells then actual support/route with feedback."""
from macro import *
def run(kind,seed):
 public,tags,court=skeleton(kind);cand={k:candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')}
 out=dict(kind=kind,seed=seed,scope='same design skeletons and structural phase, patient/clinical pod packing then support/route; no model scores',public_cells=sorted(public),tags=[[*z,t] for z,t in tags.items()],court_cells=sorted(court),attempts=[],candidate_counts={k:len(v) for k,v in cand.items()})
 units={f'{g}/{k}':k for g in DEPS for k in ('A','B')}|{k:k for k in ('MAIN','TECH','H1','H2')}
 m=cp.CpModel();pick={};occ=defaultdict(list);C={}
 for u,k in units.items():
  ls=cand[k];z=[m.new_bool_var(u) for _ in ls];m.add_exactly_one(z);pick[u]=z
  a=m.new_int_var(0,NX*2,'cx');b=m.new_int_var(0,NY*2,'cy');m.add(a==sum(round(v['centre'][0]*2)*q for q,v in zip(z,ls)));m.add(b==sum(round(v['centre'][1]*2)*q for q,v in zip(z,ls)));C[u]=(a,b)
  for q,v in zip(z,ls):
   for c in v['occ']:occ[c].append(q)
  if '耳鼻喉' in u:m.add(a>=38)
 for qs in occ.values():m.add(sum(qs)<=1)
 cost=[]
 for g in DEPS:
  a,b=f'{g}/A',f'{g}/B';ds=[]
  for x,y in zip(C[a],C[b]):
   d=m.new_int_var(0,150,'near');m.add_abs_equality(d,x-y);ds.append(d)
  m.add(sum(ds)<=20);cost.append(sum(ds))
 normal=[g for g in DEPS if '耳鼻喉' not in g]
 for a,b in zip(normal,normal[1:]):m.add(C[f'{a}/A'][0]*100+C[f'{a}/A'][1]<=C[f'{b}/A'][0]*100+C[f'{b}/A'][1])
 m.minimize(sum(cost))
 for attempt in range(3):
  sol=cp.CpSolver();sol.parameters.max_time_in_seconds=35;sol.parameters.num_search_workers=6;sol.parameters.random_seed=seed+attempt;st=sol.solve(m)
  rec=dict(attempt=attempt,patient_status=sol.status_name(st),patient_seconds=sol.wall_time);out['attempts'].append(rec)
  if st not in (cp.FEASIBLE,cp.OPTIMAL):write(P/f'decompose_{kind}_{seed}.json',out);print('PATIENT',kind,rec,flush=True);break
  chosen={u:next(v for q,v in zip(z,cand[units[u]]) if sol.value(q)) for u,z in pick.items()}
  used=set().union(*(v['occ'] for v in chosen.values()))|public
  sm=cp.CpModel();soc=defaultdict(list);sopts={};spick={};sport=defaultdict(list);scost=[]
  for g in DEPS:
   a=chosen[f'{g}/A']['centre'];b=chosen[f'{g}/B']['centre'];options=[];seen=set()
   vv=sorted((v for v in cand['S'] if not(v['occ']&used) and v['port'] not in used and min(dist(v['centre'],a),dist(v['centre'],b))<=15),key=lambda v:(dist(v['centre'],a)+dist(v['centre'],b),v['x'],v['y'],v['variant']['id'],v['port']))
   # Each candidate actual portal and geometry, nearest feasible 256 canonical options. Keep diverse placements.
   for v in vv:
    key=(v['x'],v['y'],v['variant']['domain'][0],v['variant']['domain'][1],v['port'])
    if key in seen:continue
    seen.add(key);options.append(v)
    if len(options)>=256:break
   if not options:break
   sopts[g]=options;z=[sm.new_bool_var(g) for v in options];spick[g]=z;sm.add_exactly_one(z)
   for q,v in zip(z,options):
    for c in v['occ']:soc[c].append(q)
    sport[v['port']].append(q)
    scost.append(round(2*(dist(v['centre'],a)+dist(v['centre'],b)))*q)
  if len(spick)!=len(DEPS):
   rec['support_status']='missing_domain';m.add(sum(q for z in pick.values() for q in z if sol.value(q))<=len(pick)-1);continue
  for qs in soc.values():sm.add(sum(qs)<=1)
  for c,qs in sport.items():
   if c in soc:
    for q in qs:sm.add(sum(soc[c])==0).only_enforce_if(q)
  sm.minimize(sum(scost));ss=cp.CpSolver();ss.parameters.max_time_in_seconds=20;ss.parameters.num_search_workers=4;ss.parameters.random_seed=seed+attempt;status=ss.solve(sm)
  rec['support_status']=ss.status_name(status);rec['support_seconds']=ss.wall_time;print('SUPPORT',kind,attempt,rec,flush=True)
  if status not in (cp.FEASIBLE,cp.OPTIMAL):
   m.add(sum(q for z in pick.values() for q in z if sol.value(q))<=len(pick)-1);continue
  chosen.update({f'{g}/S':next(v for q,v in zip(spick[g],sopts[g]) if ss.value(q)) for g in DEPS});used=set().union(*(v['occ'] for v in chosen.values()))|public
  ports=[v['port'] for u,v in chosen.items() if u.endswith('/S')];service=service_tree(GRID-used-court,ports);holes=bfs_exterior(used|(service or set()),court)
  rec.update(choices={u:{k:(sorted(vv) if k=='occ' else vv) for k,vv in z.items() if k!='variant'}|dict(variant=z['variant']) for u,z in chosen.items()},service_cells=sorted(service) if service is not None else None,used_cells=len(used),service_cells_count=len(service) if service is not None else None,unplanned_enclosed_exterior=sorted(holes),rough_area=(len(used)+len(service or []))*Q*Q,objective=sol.objective_value)
  write(P/f'decompose_{kind}_{seed}.json',out);print('ACTUAL MACRO',kind,attempt,'service',rec['service_cells_count'],'gross axis',rec['rough_area'],'closed holes',len(holes),flush=True)
  if service is not None and not holes and rec['rough_area']<7100:break
  m.add(sum(q for z in pick.values() for q in z if sol.value(q))<=len(pick)-1)
 write(P/f'decompose_{kind}_{seed}.json',out)
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
