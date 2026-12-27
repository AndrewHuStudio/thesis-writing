"""Large public skeleton placement on shared structural cells; model scores deliberately OFF."""
from pathlib import Path
import sys,json,math,itertools,copy,time
from collections import defaultdict,deque,Counter
from ortools.sat.python import cp_model as cp
from shapely import box,Point,LineString,Polygon,union_all
from shapely.geometry import MultiPolygon
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from local import case,raw
from layout_engine.openings import common
from layout_engine.boundaries import enclosure
import networkx as nx
Q=3.9;NX=37;NY=34;O=(5.,5.);GRID=set(itertools.product(range(NX),range(NY)))
SITE=box(5,5,150,141)
DEPS=list(case['departments'])
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def cells(x,y,w,h):return {(a,b) for a in range(x,x+w) for b in range(y,y+h)}
def rectcells(ss):return [min(x for x,y in ss),min(y for x,y in ss),max(x for x,y in ss)+1,max(y for x,y in ss)+1]
def geomcell(c):x,y=c;return [O[0]+x*Q,O[1]+y*Q,O[0]+(x+1)*Q,O[1]+(y+1)*Q]
def neighbors(c):x,y=c;return [(x-1,y),(x+1,y),(x,y-1),(x,y+1)]
def skeleton(kind):
 # Relative conceptual options are explicit research hypotheses; no clinical room coordinates are prescribed.
 p=set();tags={};court=set()
 def add(s,tag='street'):
  p.update(s)
  for z in s:tags[z]=tag
 if kind=='branch':
  add(cells(16,3,4,5),'lobby')
  add(cells(17,8,1,19));add(cells(7,11,22,1));add(cells(10,22,17,1))
  add(cells(7,10,3,2),'hub1');add(cells(24,21,3,2),'hub2')
 else:
  court=cells(17,15,3,3);ring=cells(16,14,5,5)-court
  add(ring,'court_ring');add(cells(16,3,4,5),'lobby');add(cells(17,8,1,6))
  add(cells(7,16,9,1));add(cells(21,16,9,1));add(cells(18,19,1,9))
  add(cells(7,15,3,2),'hub1');add(cells(27,15,3,2),'hub2')
 assert p<=GRID and not p&court
 assert nx.is_connected(nx.Graph([(a,b) for a in p for b in neighbors(a) if b in p]))
 return p,tags,court
def transform(b,w,h,turn):
 x,y,u,v=b
 if turn==0:return [x,y,u,v]
 if turn==1:return [h-v,x,h-y,u]
 if turn==2:return [w-u,h-v,w-x,h-y]
 return [y,w-u,v,w-x]
def variants(kind):
 rows=[read(x) for x in P.glob(f'pod_{kind}_*.json') if read(x).get('boxes')]
 out=[]
 for r in rows:
  w,h=r['domain']
  for turn in range(4):
   geom={k:transform(b,w,h,turn) for k,b in r['boxes'].items()};ww,hh=(w,h) if turn%2==0 else (h,w)
   out.append(dict(id=f"{kind}_{r['seed']}_{turn}",kind=kind,domain=[ww,hh],boxes=geom,hub=r['hub'],specs=r['specs'],contacts=r['contacts'],turn=turn))
 return out
def room_rect(variant,x,y):
 return {k:[round(v+O[j%2]+[x,y][j%2]*Q,6) for j,v in enumerate(b)] for k,b in variant['boxes'].items()}
def support_ok(g):
 for b in g.values():
  for x in range(0,NX+1,2):
   for y in range(0,NY+1,2):
    a,z=O[0]+x*Q,O[1]+y*Q
    if b[0]+1e-6<a<b[2]-1e-6 and b[1]+1e-6<z<b[3]-1e-6:return False
 return True
def candidates(kind,public,tags,court):
 out=[];vs=variants(kind);assert vs,kind
 for v in vs:
  w,h=[round(x/Q) for x in v['domain']];hub=v['boxes'][v['hub']]
  # Structural phase compatibility is periodic; test local offset parities once, not every placement.
  par={ (a,b):support_ok(room_rect(v,a,b)) for a,b in itertools.product(range(2),repeat=2)}
  for x in range(NX-w+1):
   for y in range(NY-h+1):
    if not par[x%2,y%2]:continue
    occ=cells(x,y,w,h)
    if occ&(public|court):continue
    realhub=[z+O[j%2]+[x,y][j%2]*Q for j,z in enumerate(hub)]
    for z in {q for c in occ for q in neighbors(c) if q not in occ and q in GRID}:
     wall=common(realhub,geomcell(z))
     if not wall or wall[3]-wall[2]<2.95-1e-7:continue
     if kind=='S':
      if z in public or z in court:continue
     else:
      if z not in public:continue
      if kind=='MAIN' and tags[z]!='lobby':continue
      if kind in ('H1','H2') and tags[z]!=kind.lower().replace('h','hub'):continue
     out.append(dict(kind=kind,variant=v,x=x,y=y,occ=occ,port=z,centre=(x+w/2,y+h/2)))
 # canonical geometry options per unit. Different local pattern seeds preserved.
 return out
def dist(a,b):return abs(a[0]-b[0])+abs(a[1]-b[1])
def service_tree(free,ports):
 if not ports:return None
 # Deterministic actual Steiner-like paths over free grid cells. Every branch is an occupied real service space.
 seed=ports[0];tree={seed}
 for target in sorted(ports,key=lambda q:min(dist(q,z) for z in tree)):
  if target in tree:continue
  q=deque([target]);prev={target:None};found=None
  while q:
   u=q.popleft()
   if u in tree:found=u;break
   for v in neighbors(u):
    if v in free and v not in prev:prev[v]=u;q.append(v)
  if found is None:return None
  while found is not None:tree.add(found);found=prev[found]
 return tree
def bfs_exterior(occ,court):
 free=GRID-occ-court;seen={z for z in free if z[0] in (0,NX-1) or z[1] in (0,NY-1)};todo=deque(seen)
 while todo:
  u=todo.popleft()
  for z in neighbors(u):
   if z in free and z not in seen:seen.add(z);todo.append(z)
 return free-seen
def macro(kind,seed,seconds=100):
 public,tags,court=skeleton(kind);cand={k:candidates(k,public,tags,court) for k in ('A','B','S','MAIN','TECH','H1','H2')};print('CANDIDATES',kind,{k:len(v) for k,v in cand.items()},flush=True)
 units={f'{g}/{k}':k for g in DEPS for k in ('A','B','S')}|{k:k for k in ('MAIN','TECH','H1','H2')}
 out=dict(kind=kind,seed=seed,scope='model scores disabled; actual public skeleton, structural phase-aware free pod placement, exact local cell partition, service network real grid',public_cells=sorted(public),tags=[[*z,t] for z,t in tags.items()],court_cells=sorted(court),attempts=[],candidate_counts={k:len(v) for k,v in cand.items()})
 if any(not cand[k] for k in units.values()):write(P/f'macro_{kind}_{seed}.json',out|dict(status='missing_candidate_domain'));return
 m=cp.CpModel();pick={};occ=defaultdict(list);ports=defaultdict(list);C={}
 # Use candidate index choice with actual occupied cell constraints. Group same membership, flexible relative arrangement.
 for u,k in units.items():
  ls=cand[k];z=[m.new_bool_var(u) for _ in ls];m.add_exactly_one(z);pick[u]=z
  a=m.new_int_var(0,NX*2,u+'/cx');b=m.new_int_var(0,NY*2,u+'/cy');m.add(a==sum(round(v['centre'][0]*2)*q for q,v in zip(z,ls)));m.add(b==sum(round(v['centre'][1]*2)*q for q,v in zip(z,ls)));C[u]=(a,b)
  for q,v in zip(z,ls):
   for c in v['occ']:occ[c].append(q)
   if k=='S':ports[v['port']].append(q)
  # ENT explicit dedicated east entrance: constrain actual patient unit to east approach region.
  if '耳鼻喉' in u and k in ('A','B'):m.add(a>=38)
 for c,qs in occ.items():m.add(sum(qs)<=1)
 for c,qs in ports.items():
  if c in occ:
   for q in qs:m.add(sum(occ[c])==0).only_enforce_if(q)
 cost=[]
 for g in DEPS:
  for a,b in ((f'{g}/A',f'{g}/B'),(f'{g}/A',f'{g}/S')):
   ds=[]
   for x,y in zip(C[a],C[b]):
    d=m.new_int_var(0,150,'near');m.add_abs_equality(d,x-y);ds.append(d)
   m.add(sum(ds)<=20 if b.endswith('/B') else sum(ds)<=32);cost.append(sum(ds)*(3 if b.endswith('/B') else 1))
 # Avoid equivalent group symmetry where no specific dedicated requirement; canonical coordinate order is tie-break only.
 normal=[g for g in DEPS if '耳鼻喉' not in g]
 for a,b in zip(normal,normal[1:]):m.add(C[f'{a}/A'][0]*100+C[f'{a}/A'][1]<=C[f'{b}/A'][0]*100+C[f'{b}/A'][1])
 m.minimize(sum(cost));solver=cp.CpSolver();solver.parameters.num_search_workers=6;solver.parameters.random_seed=seed;solver.parameters.max_time_in_seconds=seconds
 # Upstream solver actual room placement, service route is separately verified and rejected if infeasible.
 st=solver.solve(m);out['status']=solver.status_name(st);out['seconds']=solver.wall_time;out['variables']=len(m.proto.variables);out['constraints']=len(m.proto.constraints)
 if st not in (cp.FEASIBLE,cp.OPTIMAL):write(P/f'macro_{kind}_{seed}.json',out);print('MACRO',kind,out['status'],flush=True);return
 chosen={u:next(v for q,v in zip(pick[u],cand[k]) if solver.value(q)) for u,k in units.items()};used=set().union(*(v['occ'] for v in chosen.values()))|public
 ports=[v['port'] for u,v in chosen.items() if units[u]=='S'];free=GRID-used-court
 service=service_tree(free,ports)
 row=dict(choices={u:{k:(sorted(vv) if k=='occ' else vv) for k,vv in z.items() if k!='variant'}|dict(variant=z['variant']) for u,z in chosen.items()},service_cells=sorted(service) if service is not None else None,used_cells=len(used),service_cells_count=len(service) if service is not None else None,unplanned_enclosed_exterior=sorted(bfs_exterior(used|(service or set()),court)),rough_area=(len(used)+len(service or []))*Q*Q,objective=solver.objective_value)
 out['attempts'].append(row);write(P/f'macro_{kind}_{seed}.json',out);print('MACRO',kind,out['status'],'service',row['service_cells_count'],'area',row['rough_area'],'holes',len(row['unplanned_enclosed_exterior']),flush=True)
if __name__=='__main__':macro(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]) if len(sys.argv)>3 else 100)
