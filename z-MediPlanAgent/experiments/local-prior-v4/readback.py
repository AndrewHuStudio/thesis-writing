from partition import *
from itertools import combinations
from statistics import mean
from layout_engine.structure import network
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.openings import common
from layout_engine.relations import link_report
from shapely import box,union_all
def check(name,r,ref):
 if 'readback' not in r:return dict(errors=r.get('errors'),trace=r.get('study',{}).get('trials',[{}])[0].get('trace',[]))
 p=TASK;org=r['topology']['intent'];pl=r['study']['trials'][0]['plan'];q=measure(p,org,pl);paths,errs=journeys(p,org,pl);rel=link_report(org,pl)
 assert q==r['readback']['check'] and not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','unapproved','forbidden'])
 assert org==ref['topology']['intent']
 base=ref['study']['trials'][0]['plan'];assert base['access']==pl['access']
 dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
 assert dp(base)==dp(pl)
 group=defaultdict(list)
 for k,g in pl['groups'].items():group[g].append(box(*pl['boxes'][k]))
 unions={k:union_all(v) for k,v in group.items()};inter=[]
 for a,b in combinations(unions,2):
  ov=unions[a].envelope.intersection(unions[b].envelope).area
  if ov>0.0001:inter.append(dict(a=a,b=b,overlap_m2=round(ov,4),occupied_intersection_m2=round(unions[a].intersection(unions[b]).area,5)))
 dims={k:[round(pl['boxes'][k][i+2]-pl['boxes'][k][i],3) for i in [0,1]] for k in p['rooms']}
 depth={}
 for k,h in pl['access'].items():
  w=common(pl['boxes'][k],pl['boxes'][h]);assert w
  depth[k]=dims[k][w[0]]
 gd={g:sorted(set(depth[k] for k in depth if pl['groups'].get(k)==g)) for g in group}
 e=enclosure(pl);u=r['study']['trials'][0]['usage'];g=network(pl)
 spacing=[[round(b-a,4) for a,b in zip(axis,axis[1:])] for axis in pl['grid']]
 moved=[k for k in p['rooms'] if base['boxes'][k]!=pl['boxes'][k]]
 changed=[k for k in p['rooms'] if any(abs(dims[k][i]-(base['boxes'][k][i+2]-base['boxes'][k][i]))>.01 for i in [0,1])]
 return dict(net=q['net'],footprint=q['footprint'],traffic=q['traffic_ratio'],unassigned=e['unassigned_m2'],axis_holes=e['axis_holes'],wall_cavities=e['wall_cavities_m2'],voids=e['voids'],short_steps=len(e['short_steps']),shared_wall=e['shared_m'],moved_rooms=moved,dimension_changed_rooms=changed,actual_group_envelope_overlap=inter,group_depth_variations=gd,public_graph=dict(nodes=sorted(g.nodes),edges=sorted([sorted(x) for x in g.edges]),cycles=len(nx.cycle_basis(g)) if False else len(g.edges)-len(g.nodes)+1),same_nonentry_openings=True,same_access=True,actual_overlap=round(sum(box(*v).area for v in pl['boxes'].values())-union_all([box(*v) for v in pl['boxes'].values()]).area,6),uniform_grid=all(abs(x-7.5)<1e-6 for a in spacing for x in a),columns=len(pl['columns']),column_audit=column_audit(pl),room_dimensions=dims,clear=q['clear'],patient=u['journeys']['patient']['mean'],staff=u['journeys']['staff']['mean'],wait_max=u['journeys']['from_wait']['max'],paths=len(paths),warnings=u['warnings'],entries=pl['entries'])
if __name__=='__main__':
 out={}
 for n in ['chain','ring']:
  ref=read(V3/f'{n}_lns.json');out[n]={'v3_reference':check(n,ref,ref)}
  for path in P.glob(n+'_*.json'):
   if path.name.endswith('_contract.json'):continue
   r=read(path);out[n][path.stem.removeprefix(n+'_')]=check(n,r,ref)
 write('readback.json',out)
 print({n:{k:{kk:v for kk,v in r.items() if kk in ['errors','unassigned','dimension_changed_rooms','actual_group_envelope_overlap','patient','staff','footprint','net','uniform_grid']} for k,r in d.items()} for n,d in out.items()},flush=True)

