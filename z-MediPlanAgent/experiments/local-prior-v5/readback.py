from pathlib import Path
import json,sys,math
from collections import defaultdict,deque
from itertools import combinations
from shapely import box,union_all
import networkx as nx
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT));V4=P.parent/'local-prior-v4'
from layout_engine.validation import measure,fingerprint
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
from layout_engine.structure import network
from layout_engine.openings import common
read=lambda p:json.loads(p.read_text(encoding='utf8'))
TASK=read(P.parent/'local-prior-v2/caseB_input.json')['problem']
def validate_complex(proof,pl):
 lines=proof['lines'];origin=proof['origin'];inds=proof['indices'];cats=proof['categories'];assert all(all(a<=b for a,b in zip(z,z[1:])) for z in lines)
 for k,I in inds.items():
  K='$hall' if k=='FOY' else k;vals=[(lines[i%2][I[i]]+origin[i%2])/10 for i in range(4)]
  assert all(abs(x-y)<1e-5 for x,y in zip(vals,pl['boxes'][K]))
 boxes={k:box(*v) for k,v in pl['boxes'].items()};positive_in={};positive_out={};positive_reserved={};collapsed=defaultdict(int)
 X=sorted(set(lines[0]));Y=sorted(set(lines[1]));Xidx={x:i for i,x in enumerate(X)};Yidx={x:i for i,x in enumerate(Y)}
 old_axes=proof['original_axis'];old_cells=0;new_area=defaultdict(float);owners=defaultdict(float)
 for i,j,c in cats:
  a,b=lines[0][i:i+2];x,y=lines[1][j:j+2]
  if a==b or x==y:collapsed[c]+=1;continue
  assert Xidx[b]==Xidx[a]+1 and Yidx[y]==Yidx[x]+1
  cell=box((a+origin[0])/10,(x+origin[1])/10,(b+origin[0])/10,(y+origin[1])/10);pt=cell.representative_point()
  hit=[k for k,v in boxes.items() if v.covers(pt)]
  # Independent exact cell geometry, not solver coverage booleans.
  assert all(v.intersection(cell).area<1e-6 or abs(v.intersection(cell).area-cell.area)<1e-5 for v in boxes.values())
  key=(Xidx[a],Yidx[x]);new_area[c]+=cell.area
  if c=='inside':
   assert len(hit)==1;positive_in[key]=hit[0];owners[hit[0]]+=cell.area
  elif c=='outside':
   assert not hit;positive_out[key]=True
  else:
   assert not hit;positive_reserved[key]=True
 assert set(owners)==set(boxes)
 for k,v in boxes.items():assert abs(v.area-owners[k])<1e-4
 # BFS on compressed actual 2D coordinates: collapsed strips vanish, no hypothetical connecting edge.
 external=set(positive_out);bounds={(i,j) for i,j in external if i in [0,len(X)-2] or j in [0,len(Y)-2]}
 seen=set(bounds);queue=deque(bounds)
 while queue:
  i,j=queue.popleft()
  for v in [(i-1,j),(i+1,j),(i,j-1),(i,j+1)]:
   if v in external and v not in seen:seen.add(v);queue.append(v)
 assert seen==external
 assert abs(sum(v.area for v in boxes.values())-new_area['inside'])<1e-4
 return dict(positive_indoor=len(positive_in),positive_outdoor=len(positive_out),positive_reserved=len(positive_reserved),collapsed_cells=dict(collapsed),area_by_category_m2={k:round(v,4) for k,v in new_area.items()},unowned_indoor_positive=0,multiple_indoor_owners=0,reachable_outdoor=len(seen),all_outside_reaches_boundary=True,room_area_sum_m2=round(sum(v.area for v in boxes.values()),4),actual_room_ids=len(owners),face_index_changes=sum(inds[k][i]!=old_axes[i%2].index(round(10*REF['study']['trials'][0]['plan']['boxes']['$hall' if k=='FOY' else k][i])-origin[i%2]) for k in inds for i in range(4)))
def architecture(r,ref):
 p=TASK;pl=r['study']['trials'][0]['plan'];o=r['topology']['intent'];q=measure(p,o,pl);paths,errs=journeys(p,o,pl);rel=link_report(o,pl);ee=enclosure(pl)
 assert o==ref['topology']['intent'];assert q==r['readback']['check'] and not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
 old=ref['study']['trials'][0]['plan'];assert old['access']==pl['access']
 dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
 assert dp(old)==dp(pl)
 groups=defaultdict(list)
 for k,g in pl['groups'].items():groups[g].append(box(*pl['boxes'][k]))
 u={g:union_all(v) for g,v in groups.items()};cross=[]
 for a,b in combinations(u,2):
  ov=u[a].envelope.intersection(u[b].envelope).area
  if ov>.0001:cross.append(dict(a=a,b=b,envelope_overlap_m2=round(ov,4),occupied_overlap_m2=round(u[a].intersection(u[b]).area,6),actual_shared_boundary_m=round(u[a].boundary.intersection(u[b].boundary).length,4)))
 dims={k:[round(pl['boxes'][k][i+2]-pl['boxes'][k][i],3) for i in [0,1]] for k in p['rooms']}
 changed=[k for k,d in dims.items() if any(abs(d[i]-(old['boxes'][k][i+2]-old['boxes'][k][i]))>.01 for i in [0,1])]
 g=network(pl);u0=r['study']['trials'][0]['usage'];spacing=[[round(b-a,4) for a,b in zip(axis,axis[1:])] for axis in pl['grid']]
 centers={c['id']:dict(clear_area=q['clear']['$hall' if c['id']=='FOY' else c['id']],target_min=c['area'],shape=[round(pl['boxes']['$hall' if c['id']=='FOY' else c['id']][i+2]-pl['boxes']['$hall' if c['id']=='FOY' else c['id']][i],3) for i in range(2)]) for c in o['centres']}
 for c,row in centers.items():assert row['clear_area']>=row['target_min']-.001
 links=[dict(a=a,b=b,contact_span_m=round(common(pl['boxes']['$hall' if a=='FOY' else a],pl['boxes']['$hall' if b=='FOY' else b])[3]-common(pl['boxes']['$hall' if a=='FOY' else a],pl['boxes']['$hall' if b=='FOY' else b])[2],3)) for a,b in o['links']]
 return dict(net=q['net'],footprint=q['footprint'],traffic=q['traffic_ratio'],unassigned=ee['unassigned_m2'],wall_cavities=ee['wall_cavities_m2'],axis_holes=ee['axis_holes'],other_recesses=ee['other_recesses'],short_steps=len(ee['short_steps']),shared_wall=ee['shared_m'],actual_group_interlock=cross,actual_overlap=round(sum(box(*v).area for v in pl['boxes'].values())-union_all([box(*v) for v in pl['boxes'].values()]).area,6),dimension_changed_rooms=changed,dimensions=dims,clear_areas=q['clear'],public_centers=centers,public_interfaces=links,public_graph=dict(nodes=sorted(g.nodes),edges=sorted([sorted(v) for v in g.edges]),cycles=len(nx.cycle_basis(g)),max_degree=max(dict(g.degree).values())),uniform_grid=all(abs(x-7.5)<.00001 for z in spacing for x in z),columns=len(pl['columns']),column_audit=column_audit(pl),paths=len(paths),patient=u0['journeys']['patient']['mean'],staff=u0['journeys']['staff']['mean'],warnings=u0['warnings'],entries=pl['entries'])
out={}
for name,ref_name in [('chain','chain_local_interlock.json'),('ring','ring_line_generic.json')]:
 REF=read(V4/ref_name);out[name]={'v4_reference':architecture(REF,REF)}
 for style in ['complex_shared','complex_adaptive','complex_wide']:
  path=P/f'{name}_{style}.json'
  if not path.exists():path=V4/f'{name}_{style}.json'
  if not path.exists():continue
  r=read(path)
  if 'readback' not in r:out[name][style]=dict(errors=r.get('errors'));continue
  m=architecture(r,REF);proof=r['readback']['cell_complex'];m['cell_certificate']=validate_complex(proof,r['study']['trials'][0]['plan']);assert m['unassigned']<=.001 and not m['wall_cavities'] and m['axis_holes']==0
  if name=='chain':assert m['actual_group_interlock'] and all(v['occupied_overlap_m2']<.0001 for v in m['actual_group_interlock'])
  out[name][style]=m
(P/'readback.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print({n:{k:{kk:v for kk,v in r.items() if kk in ['errors','unassigned','actual_group_interlock','cell_certificate','dimension_changed_rooms','patient','staff','footprint','net','traffic','public_centers','short_steps','warnings']} for k,r in d.items()} for n,d in out.items()},flush=True)


