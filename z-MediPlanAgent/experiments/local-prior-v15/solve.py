"""Joint local-neighbourhood envelope optimization: all rooms, service path, exterior geometry, and actual structural lattice."""
from macro import *
import macro as M
import audit
P=Path(__file__).resolve().parent
OLD=P.parent/'local-prior-v14'
M.O=(5.3,5.3)
from functools import lru_cache
@lru_cache(None)
def compatible(vstr,a,b):
 v=json.loads(vstr);g=M.room_rect(v,a,b)
 if not M.support_ok(g):return False
 for e in v['contacts']:
  wall=common(g[e['a']],g[e['b']])
  if not wall:return False
  j,c,lo,hi=wall;space=.55+.24
  if hi-lo<2*space-1e-7:return False
  opts=[lo+space+(hi-lo-2*space)*i/20 for i in range(21)]
  cols=[(M.O[0]+i*Q,M.O[1]+k*Q) for i,k in itertools.product(range(0,10,2),repeat=2)]
  if not any(all(abs(p[j]-c)>=.65-1e-7 or abs(p[1-j]-t)>=.81-1e-7 for p in cols) for t in opts):return False
 return True
def norm(z):return z|{'occ':{tuple(c) for c in z['occ']},'port':tuple(z['port']),'centre':tuple(z['centre'])}
def serial(z):return z|{'occ':sorted(z['occ'])}
def options(u,z,public,tags,court,radius):
 k=z['kind'];base=norm(z);out=[base];seen={(z['x'],z['y'],z['variant']['id'],tuple(z['port']))}
 vs=M.variants(k)
 if k in ('S','B'):
  small=min(v['domain'][0]*v['domain'][1] for v in vs);vs=[v for v in vs if abs(v['domain'][0]*v['domain'][1]-small)<.001]
 for v in vs:
  w,h=[round(a/Q) for a in v['domain']];hub=v['boxes'][v['hub']];s=json.dumps(v,sort_keys=True)
  for x in range(max(0,z['x']-radius),min(NX-w,z['x']+radius)+1):
   for y in range(max(0,z['y']-radius),min(NY-h,z['y']+radius)+1):
    if not compatible(s,x%2,y%2):continue
    occ=cells(x,y,w,h)
    if occ&(public|court):continue
    realhub=M.room_rect(v,x,y)[v['hub']]
    for port in {q for c in occ for q in neighbors(c) if q not in occ and q in GRID}:
     wall=common(realhub,M.geomcell(port))
     if not wall or wall[3]-wall[2]<2.95:continue
     if k=='S':
      if port in public|court:continue
     elif port not in public or (k=='MAIN' and tags[port]!='lobby') or (k in ('H1','H2') and tags[port]!=k.lower().replace('h','hub')):continue
     key=(x,y,v['id'],port)
     if key in seen:continue
     seen.add(key);out.append(dict(kind=k,variant=v,x=x,y=y,occ=occ,port=port,centre=(x+w/2,y+h/2)))
 return out
def run(kind,seed,sec,radius):
 name={'branch':'connected_branch_48','dual':'connected_dual_50'}[kind]
 data=read(OLD/(name+'.json'));base=data['geometry_candidates'][0];o=read(OLD/'actual_audit.json');old=o[name+('_attempt2' if kind=='branch' else '_attempt1')]
 public={tuple(z) for z in data['public_cells']};court={tuple(z) for z in data['court_cells']};tags={tuple(z[:2]):z[2] for z in data['tags']};orig={u:norm(z) for u,z in base['choices'].items()};service0={tuple(z) for z in base['service_cells']};root=tuple(base['root'])
 # Preserve real gate terminals and their exterior approach interface, not old exterior path coordinates.
 gatecells=set();gateoutside=set()
 for d in old['plan']['doors']:
  if d['kind']!='interface':continue
  c=tuple(map(int,d['a'].split(':')[1:]));j=d['axis'];b=M.geomcell(c);n=list(c);n[j]+=1 if abs(d['point'][j]-b[j+2])<.01 else -1
  if d['a'].startswith('back:'):gatecells.add(c)
  if tuple(n) in GRID:gateoutside.add(tuple(n))
 print('GATES',kind,gatecells,gateoutside,flush=True)
 opts={u:options(u,z,public,tags,court,radius) for u,z in orig.items()}
 print('DOMAIN',kind,{u:len(v) for u,v in opts.items()},flush=True)
 # Candidate neighborhood is geometry-independent from old positive supervision; old valid physical solution warm start.
 m=cp.CpModel();occ=defaultdict(list);ports=defaultdict(list);pick={};cost=[];C={}
 for u,ls in opts.items():
  z=[m.new_bool_var(u) for _ in ls];pick[u]=z;m.add_exactly_one(z)
  for i,(q,v) in enumerate(zip(z,ls)):
   m.add_hint(q,int(i==0))
   for c in v['occ']:occ[c].append(q)
   if u.endswith('/S'):ports[v['port']].append(q)
   cost.append(round(dist(v['centre'],orig[u]['centre']))*q)
  a=m.new_int_var(0,2*NX,'cx');b=m.new_int_var(0,2*NY,'cy')
  m.add(a==sum(round(2*v['centre'][0])*q for v,q in zip(ls,z)));m.add(b==sum(round(2*v['centre'][1])*q for v,q in zip(ls,z)));C[u]=(a,b)
  if '耳鼻喉' in u and not u.endswith('/S'):m.add(a>=38)
 near=[]
 for g in DEPS:
  for u,v in [(f'{g}/A',f'{g}/B'),(f'{g}/A',f'{g}/S')]:
   for a,b in zip(C[u],C[v]):
    d=m.new_int_var(0,150,'near');m.add_abs_equality(d,a-b);near.append(d)
 # Service route only within neighborhood around potentially occupied units/old routes; no arbitrary new rooms.
 candcells=set(occ)|service0|set(ports)
 active={q for c in candcells for q in GRID if dist(q,c)<=1} - public-court
 # Limit cost of broad expansion; all original service cells retained as feasible domain.
 rv={c:m.new_bool_var('service') for c in active}
 for c in rv:m.add_hint(rv[c],int(c in service0))
 for c,qs in ports.items():
  for q in qs:m.add_implication(q,rv[c])
 # Tree rooted at physical public/service transfer. Enforce every selected service cell supports a port or gate, not blanket filling.
 m.add(rv[root]==1)
 for c in gatecells:m.add(rv[c]==1)
 rank={c:m.new_int_var(0,len(active),'route_rank') for c in active};m.add(rank[root]==0)
 parent={};children=defaultdict(list)
 for c in active-{root}:
  pp=[]
  for n in neighbors(c):
   if n not in active:continue
   q=m.new_bool_var('route_parent');pp.append(q);children[n].append(q)
   m.add_implication(q,rv[c]);m.add_implication(q,rv[n]);m.add(rank[n]<rank[c]).only_enforce_if(q)
  m.add(sum(pp)==rv[c]);parent[c]=pp
 for c in active-{root}:
  if c in gatecells:continue
  m.add(rv[c]<=sum(ports.get(c,[]))+sum(children[c]))
 # Actual occupancy, exact exclusivity. Exterior connectivity rank on whole site.
 filled={};outside={};exrank={}
 for c in GRID-court:
  q=m.new_bool_var('inside');filled[c]=q
  if c in public:m.add(q==1)
  else:m.add(q==sum(occ.get(c,[]))+rv.get(c,0))
  if c in gateoutside:m.add(q==0)
  outside[c]=q.Not();exrank[c]=m.new_int_var(0,len(GRID),'exterior_rank')
  m.add_hint(q,int(c in public or c in service0 or any(c in z['occ'] for z in orig.values())))
 for c,q in outside.items():
  if c[0] in (0,NX-1) or c[1] in (0,NY-1):m.add(exrank[c]==0).only_enforce_if(q);continue
  ff=[]
  for n in neighbors(c):
   if n not in outside:continue
   z=m.new_bool_var('outer_parent');m.add_implication(z,q);m.add_implication(z,outside[n]);m.add(exrank[n]<exrank[c]).only_enforce_if(z);ff.append(z)
  m.add_bool_or([q.Not(),*ff])
 # Perimeter and one-/two-cell deep recess proxies, exact hard shell budget with conservative buffer allowance.
 perimeter=[];gaps=[]
 for c,q in filled.items():
  for n in neighbors(c):
   if n in filled and c<n:
    v=m.new_bool_var('edge');m.add_abs_equality(v,q-filled[n]);perimeter.append(v)
   elif n not in filled:perimeter.append(q)
  for axis in (0,1):
   for a,b in [(1,1),(1,2),(2,1)]:
    l=list(c);r=list(c);l[axis]-=a;r[axis]+=b;l=tuple(l);r=tuple(r)
    if l not in filled or r not in filled:continue
    v=m.new_bool_var('narrow_recess');m.add(v>=filled[l]+filled[r]-q-1);gaps.append(v)
 # Budget axis+0.16m perimeter+10m2 guard for convex corner term; strict original audit still decisive.
 m.add(1521*sum(filled.values())+63*sum(perimeter)<=719817)
 m.minimize(70*sum(gaps)+18*sum(perimeter)+8*sum(rv.values())+sum(near)+sum(cost))
 s=cp.CpSolver();s.parameters.num_search_workers=8;s.parameters.random_seed=seed;s.parameters.max_time_in_seconds=sec
 print('START',kind,len(m.proto.variables),len(m.proto.constraints),flush=True)
 class CB(cp.CpSolverSolutionCallback):
  def __init__(self):super().__init__();self.n=0
  def on_solution_callback(self):
   self.n+=1; rr={u:serial(next(v for q,v in zip(pick[u],ls) if self.value(q))) for u,ls in opts.items()}
   service=sorted(c for c,z in rv.items() if self.value(z)); row=dict(choices=rr,service_cells=service,root=root,objective=self.objective_value,seconds=self.wall_time,recess_proxy=sum(self.value(q) for q in gaps),perimeter_units=sum(self.value(q) for q in perimeter))
   output=dict(kind=kind,seed=seed,origin=data['origin'],public_cells=data['public_cells'],tags=data['tags'],court_cells=data['court_cells'],geometry_candidates=[row])
   write(P/f'v15_{kind}_{seed}_{self.n:02}.json',output);print('SOLUTION',kind,self.n,row['objective'],row['recess_proxy'],len(service),flush=True)
 cb=CB();st=s.solve(m,cb);write(P/f'status_{kind}_{seed}.json',dict(status=s.status_name(st),seconds=s.wall_time,solutions=cb.n,variables=len(m.proto.variables),constraints=len(m.proto.constraints),radius=radius));print('DONE',kind,s.status_name(st),cb.n,flush=True)
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]))
