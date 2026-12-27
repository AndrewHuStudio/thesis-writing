"""Exact bounded two-unit shared interface enumeration under fixed other units & service graph."""
from solve import *
import audit_multi as audit
oldgeom=M.geomcell
M.geomcell=lambda c:[round(t,6) for t in oldgeom(c)]
audit.geomcell=M.geomcell
d=read(P/'v15_branch_68_09.json');r=d['geometry_candidates'][0]
orig={u:norm(z) for u,z in r['choices'].items()};pub={tuple(c) for c in d['public_cells']};court={tuple(c) for c in d['court_cells']};tags={tuple(x[:2]):x[2] for x in d['tags']};service={tuple(c) for c in r['service_cells']};old=audit.actual(r,d)
targets={c for c in GRID if any(Polygon(z['outline']).covers(Point((M.geomcell(c)[0]+M.geomcell(c)[2])/2,(M.geomcell(c)[1]+M.geomcell(c)[3])/2)) for z in old['enclosure']['voids'])}
u='TECH';v=next(k for k in orig if '口腔科' in k and k.endswith('/A'))
fixed=pub|service|set().union(*(z['occ'] for k,z in orig.items() if k not in (u,v)))
A=options(u,orig[u],pub,tags,court,4);B=options(v,orig[v],pub,tags,court,4)
print('local domains',len(A),len(B),'target',targets,flush=True)
ranked=[]
for a,b in itertools.product(A,B):
 if a['occ']&b['occ'] or (a['occ']|b['occ'])&fixed:continue
 missing=len(targets-(a['occ']|b['occ']))
 # no new exterior holes or expansion above cap; actual geometry verified below.
 occupied=fixed|a['occ']|b['occ']
 if bfs_exterior(occupied,court):continue
 if len(occupied)*Q*Q>7100:continue
 ranked.append((missing,len(occupied),dist(a['centre'],orig[u]['centre'])+dist(b['centre'],orig[v]['centre']),a,b))
ranked.sort(key=lambda t:t[:3]);print('valid candidates',len(ranked),'hist',Counter(t[0] for t in ranked),flush=True)
out=[]
for i,(missing,_,q,a,b) in enumerate(ranked[:25]):
 row=r|dict(choices={k:serial(z) for k,z in (orig|{u:a,v:b}).items()},service_cells=sorted(service),method='exact joint enumeration',missing_old_recess_cells=missing)
 x=d|dict(geometry_candidates=[row]);res=audit.actual(row,x)
 print('PAIR',i,missing,res['gross'],res['enclosure']['unassigned_m2'],res['errors'],flush=True)
 out.append(dict(index=i,missing=missing,errors=res['errors'],gross=res['gross'],recess=res['enclosure']['unassigned_m2'],variants=[a['variant']['id'],b['variant']['id']]))
 if i==0 or res['strict'] or res['enclosure']['unassigned_m2']<91.26:
  name=f'v15_pair_{i:02}';write(P/(name+'.json'),x);write(P/(name+'_audit.json'),res);audit.draw(res,name)
 if res['strict']:break
write(P/'pair_evidence.json',out)
