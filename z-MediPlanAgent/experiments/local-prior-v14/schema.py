"""Executable design-availability and physical public route contract; no target geometry for scores."""
from pathlib import Path
import json,copy
from shapely import box,LineString,Point,union_all
import networkx as nx
P=Path(__file__).resolve().parent;BASE=P.parents[2]/'p-平面标注与数据处理'
def relation(a,b,kind,role,locator,status,approval,available=True):
 return dict(a=a,b=b,kind=kind,role=role,source_locator=locator,evidence_status=status,available_at_brief=available,approval=approval)
def usable(r):
 assert r['evidence_status'] in ('explicit','inferred','unknown') and r['approval'] in ('approved','pending','not_required','rejected')
 if not r['available_at_brief'] or r['evidence_status']=='unknown' or r['approval']=='rejected':return False
 return r['kind'] not in ('TARGET_ACCESS_LABEL','TARGET_GEOMETRY')
def human_access(r):
 return usable(r) and r['kind']=='HUMAN_ACCESS_REQUIRED' and r['approval']=='approved' and r['role'] in ('patient','staff','public','logistics','waste')
# Fixture intentionally differs from archived target geometry; this is schema/graph QA, not design experiment.
rels=[relation('group:lab','room:lab','CONTAINS','membership','Campus brief schedule / shared medical technical','explicit','not_required'),
relation('group:diagnostic','group:lab','ADJACENT_TO','clinical_support','AusHFG HPU155 2.3.2-2.3.3 (soft planning adjacency; parent-verified reference)','inferred','pending'),
relation('room:specimen','room:lab','ITEM_TRANSFER','specimen','approved research microfixture; specimen only','explicit','approved'),
relation('room:consult','room:hall','HUMAN_ACCESS_REQUIRED','patient','approved research microfixture','explicit','approved'),
relation('room:x','room:y','TARGET_ACCESS_LABEL','patient','held-out drawing only','explicit','not_required',False),
relation('room:a','room:b','SUPPORTS','staff','unknown brief','unknown','pending')]
assert sum(usable(r) for r in rels)==4 and sum(human_access(r) for r in rels)==1
# Actual physical public ring: A,B are two junctions; two separate indoor routes A-N-B and A-S-B.
court=box(3,3,9,9);spaces={'west':box(0,0,3,12),'east':box(9,0,12,12),'north':box(3,9,9,12),'south':box(3,0,9,3)}
junctions={'A':(1.5,6),'B':(10.5,6),'NW':(1.5,10.5),'NE':(10.5,10.5),'SW':(1.5,1.5),'SE':(10.5,1.5)}
portals=[dict(a='NW',b='NE',space=['west','north','east'],points=[(1.5,10.5),(3,10.5),(9,10.5),(10.5,10.5)],actual_opening_width=2.4),dict(a='SW',b='SE',space=['west','south','east'],points=[(1.5,1.5),(3,1.5),(9,1.5),(10.5,1.5)],actual_opening_width=2.4)]
legs=[('A','NW','west'),('NE','B','east'),('A','SW','west'),('SE','B','east')]
def ring_check(block=None):
 net=nx.Graph();indoor=union_all(list(spaces.values()))
 for a,b,k in legs:
  if (a,b)==block or (b,a)==block:continue
  line=LineString([junctions[a],junctions[b]]);assert spaces[k].covers(line) and not line.intersects(court);net.add_edge(a,b,public_space=k)
 for r in portals:
  a,b=r['a'],r['b']
  if (a,b)==block or (b,a)==block:continue
  line=LineString(r['points']);assert indoor.covers(line) and not line.intersects(court) and r['actual_opening_width']>=2.4;net.add_edge(a,b,public_space=r['space'][1])
 paths=list(nx.edge_disjoint_paths(net,'A','B')) if nx.has_path(net,'A','B') else []
 # Distinct actual indoor path interiors (the shared endpoints are allowable).
 curves=[LineString([junctions[k] for k in path]) for path in paths]
 valid=len(paths)>=2 and all(not c.intersects(court) and indoor.covers(c) for c in curves)
 if valid:assert curves[0].intersection(curves[1]).length<1e-8
 return dict(valid_two_indoor_paths=valid,paths=paths,blocked=block,room_level_graph_edges=[['corridor','courtyard']])
clear=ring_check();blocked=ring_check(('NW','NE'));assert clear['valid_two_indoor_paths'] and not blocked['valid_two_indoor_paths'] and clear['room_level_graph_edges']==blocked['room_level_graph_edges']
# Authorized historical example, evidence only, never imported into target model.
g=json.loads((BASE/'geometry-v1-20261225/full/107/geometry.json').read_text(encoding='utf8'));edge=next(x for x in g['raw_typed_relations'] if {x['source'],x['target']}=={'S111','S112'})
assert len(edge['openings'])==3
out=dict(schema='design-organization/1',relations=rels,passing=clear,blocked_counterexample=blocked,junctions=junctions,public_spaces={k:list(v.bounds) for k,v in spaces.items()},protected_exterior=list(court.bounds),public_portals=portals,source107=dict(sample='107',edge=edge,source=g['source']['annotation'],interpretation='three physical doors in one room-level relation, courtyard not treated as indoor passage; example graph cannot establish two indoor alternatives'))
(P/'schema_qa.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print('SCHEMA QA',clear,blocked,'real openings',len(edge['openings']))
