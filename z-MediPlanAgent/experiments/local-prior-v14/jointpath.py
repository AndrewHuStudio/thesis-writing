"""Actual support pod + physical connected service path joint second stage, with patient feedback."""
from macro import *
def newskel(kind):
 p,t,c=skeleton(kind)
 if kind=='court':
  for z in cells(2,16,5,1)|cells(30,16,5,1):p.add(z);t[z]='street'
 return p,t,c
def run(kind,seed):
 public,tags,court=newskel(kind);cand={k:candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')}
 out=dict(kind=kind,seed=seed,scope='same patient backbone with explicit reserved court, room/structure phase, service paths jointly selected in CP before geometry',public_cells=sorted(public),tags=[[*z,t] for z,t in tags.items()],court_cells=sorted(court),attempts=[],candidate_counts={k:len(v) for k,v in cand.items()})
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
  # Preserve named department identity; proximity is soft, avoid arbitrary hard infeasibility threshold.
  cost.append(sum(ds))
 normal=[g for g in DEPS if '耳鼻喉' not in g]
 for a,b in zip(normal,normal[1:]):m.add(C[f'{a}/A'][0]*100+C[f'{a}/A'][1]<=C[f'{b}/A'][0]*100+C[f'{b}/A'][1])
 m.minimize(sum(cost))
 for attempt in range(2):
  sol=cp.CpSolver();sol.parameters.max_time_in_seconds=25;sol.parameters.num_search_workers=6;sol.parameters.random_seed=seed+attempt;st=sol.solve(m)
  rec=dict(attempt=attempt,patient_status=sol.status_name(st),patient_seconds=sol.wall_time,roots=[]);out['attempts'].append(rec)
  if st not in (cp.FEASIBLE,cp.OPTIMAL):write(P/f'jointpath_{kind}_{seed}.json',out);print('PATIENT',kind,rec,flush=True);break
  chosen={u:next(v for q,v in zip(z,cand[units[u]]) if sol.value(q)) for u,z in pick.items()}
  used=set().union(*(v['occ'] for v in chosen.values()))|public
  free=GRID-used-court
  # Only exterior-connected free domains can receive support, so no enclosed disconnected route component.
  holes=bfs_exterior(used,court);free-=holes
  ports0={v for z in public for v in neighbors(z) if v in free}
  roots=sorted(ports0,key=lambda z:(sum(dist(z,v['centre']) for u,v in chosen.items() if u.endswith('/A')),z))
  # Diverse candidate branch attachment roots; all have actual shared public interface, no target geometry.
  roots=[z for i,z in enumerate(roots) if i==0 or all(dist(z,x)>=5 for x in roots[:1])][:4]
  for root in roots:
   # Shared shortest path tree before pod choices. Candidate's own occupancy cannot block its path.
   prev={root:None};q=deque([root])
   while q:
    u=q.popleft()
    for z in neighbors(u):
     if z in free and z not in prev:prev[z]=u;q.append(z)
   sm=cp.CpModel();soc=defaultdict(list);routes=defaultdict(list);sopts={};spick={};scost=[]
   for g in DEPS:
    a=chosen[f'{g}/A']['centre'];b=chosen[f'{g}/B']['centre'];rawopts=[];seen=set()
    for v in cand['S']:
     if v['occ']&used or v['occ']&holes or v['port'] not in prev or root in v['occ']:continue
     if min(dist(v['centre'],a),dist(v['centre'],b))>24:continue
     z=v['port'];path=set()
     while z is not None:path.add(z);z=prev[z]
     if path&v['occ']:continue
     key=(v['x'],v['y'],tuple(v['variant']['domain']),v['port'])
     if key in seen:continue
     seen.add(key);rawopts.append((v,path))
    rawopts.sort(key=lambda t:(len(t[1])*2+dist(t[0]['centre'],a)+dist(t[0]['centre'],b),t[0]['x'],t[0]['y']))
    options=rawopts[:320]
    if not options:break
    sopts[g]=options;z=[sm.new_bool_var(g) for v in options];spick[g]=z;sm.add_exactly_one(z)
    for q,(v,path) in zip(z,options):
     for c in v['occ']:soc[c].append(q)
     for c in path:routes[c].append(q)
     scost.append(round(2*(dist(v['centre'],a)+dist(v['centre'],b)))*q)
   if len(spick)!=len(DEPS):rec['roots'].append(dict(root=root,status='empty_support_domain'));continue
   for qs in soc.values():sm.add(sum(qs)<=1)
   rv={}
   for c,qs in routes.items():
    z=sm.new_bool_var('actual_route');rv[c]=z
    for q in qs:sm.add_implication(q,z)
    sm.add(z<=sum(qs))
    if c in soc:sm.add(sum(soc[c])+z<=1)
   # Occupied axis budget is conservative, leaves allowance for actual envelope walls. No post-hoc area fill.
   support_total=sum(len(x[0][0]['occ']) for x in sopts.values());limit=math.floor(7110/(Q*Q))-len(used)-support_total
   sm.add(sum(rv.values())<=limit);sm.minimize(15*sum(rv.values())+sum(scost))
   ss=cp.CpSolver();ss.parameters.max_time_in_seconds=20;ss.parameters.num_search_workers=4;ss.parameters.random_seed=seed+attempt;status=ss.solve(sm)
   rr=dict(root=root,status=ss.status_name(status),seconds=ss.wall_time,route_budget_cells=limit,support_options={g:len(v) for g,v in sopts.items()});rec['roots'].append(rr);print('ROOT',kind,attempt,rr,flush=True)
   if status not in (cp.FEASIBLE,cp.OPTIMAL):continue
   final=chosen|{f'{g}/S':next(v for q,(v,path) in zip(spick[g],sopts[g]) if ss.value(q)) for g in DEPS};service={c for c,z in rv.items() if ss.value(z)};occupied=set().union(*(v['occ'] for v in final.values()))|public
   assert not occupied&service
   rr.update(choices={u:{k:(sorted(vv) if k=='occ' else vv) for k,vv in z.items() if k!='variant'}|dict(variant=z['variant']) for u,z in final.items()},service_cells=sorted(service),used_cells=len(occupied),service_cells_count=len(service),unplanned_enclosed_exterior=sorted(bfs_exterior(occupied|service,court)),rough_area=(len(occupied)+len(service))*Q*Q,objective=ss.objective_value)
   # Flatten actual candidates for independent room-level review.
   out.setdefault('geometry_candidates',[]).append(rr);write(P/f'jointpath_{kind}_{seed}.json',out);print('ACTUAL',kind,rr['rough_area'],'holes',len(rr['unplanned_enclosed_exterior']),flush=True)
   if not rr['unplanned_enclosed_exterior']:break
  if any('choices' in z and not z['unplanned_enclosed_exterior'] for z in rec['roots']):break
  m.add(sum(q for z in pick.values() for q in z if sol.value(q))<=len(pick)-1)
 write(P/f'jointpath_{kind}_{seed}.json',out)
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]))
