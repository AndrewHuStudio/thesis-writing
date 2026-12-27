from pathlib import Path
import json,math,networkx as nx
from shapely.geometry import Polygon
from shapely.ops import unary_union
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];DATA=next(ROOT.parent.glob('p-*'));M=ROOT.parent/'m-MediGraph'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda n,o:(P/n).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf8')
train=read(M/'experiments/organization-v1-training/run01/fold0/data.json')['sets']['train']
def extract(sid):
 a=read(DATA/'geometry-v1-20261225'/'full'/sid/'geometry.json');s={r['id']:r for r in a['spaces']}
 pub={k for k,r in s.items() if r['type'] in ('hall','corridor','entrance','vestibule','vertical_core','waiting')}
 # Retrospective reviewed direct access: not design-time predictor input.
 raw=a['frozen_reviewed_direct_access']; print('SCHEMA',type(raw),str(raw)[:200]) if sid==train[0] else None
 if isinstance(raw,dict):raw=raw.get('access',[])
 pairs=[]
 for e in raw:
  if isinstance(e,list) and len(e)==2:pairs.append(e)
  elif isinstance(e,dict):
   x=e.get('source',e.get('a',e.get('from_id')));y=e.get('target',e.get('b',e.get('to_id')))
   if x and y:pairs.append([x,y])
 g=nx.Graph();g.add_nodes_from(pub);g.add_edges_from((x,y) for x,y in pairs if x in pub and y in pub)
 c=sorted(nx.connected_components(g),key=len,reverse=True)
 halls=[k for k in pub if s[k]['type']=='hall'];corr=[k for k in pub if s[k]['type']=='corridor']
 courts=[k for k,r in s.items() if r['type']=='courtyard']
 connected=len(c[0]) if c else 0
 maxcorr=max([s[k]['oriented_aspect_ratio'] or 0 for k in corr]+[0])
 degree=max([v for _,v in g.degree]+[0])
 deg=nx.Graph();deg.add_nodes_from(pub);deg.add_edges_from(pairs)
 # Actual public node links to other annotated real rooms are independent of physical geometry.
 max_room_degree=max([deg.degree(k) for k in pub]+[0])
 norm={k:dict(type=s[k]['type'],centroid=s[k]['centroid_relative_annotation_bounds'],aspect=s[k]['oriented_aspect_ratio']) for k in pub}
 return dict(sid=sid,project=a['project'],sample_class=a['sample_class'],rooms=len(s),public_nodes=len(pub),public_edges=g.number_of_edges(),connected_public=connected,cycle_rank=sum(len(nx.cycle_basis(g.subgraph(z))) for z in c),max_public_degree=degree,max_room_degree=max_room_degree,public_halls=len(halls),courtyard_ids=courts,max_corridor_aspect=maxcorr,public_edges_list=sorted([sorted(z) for z in g.edges]),public_nodes_info=norm,annotation_bounds=a['annotation_bounds_px'],metric_scale=a['metric_scale'],source=a['source'])
rows=[extract(sid) for sid in train]
write('history_scan.json',rows)
print('N',len(rows),'examples')
for k in ['public_nodes','public_edges','cycle_rank','max_corridor_aspect','max_room_degree']:
 print(k,[(r['sid'],r[k],r['rooms'],len(r['courtyard_ids'])) for r in sorted(rows,key=lambda r:r[k],reverse=True)[:10]])
print('court',[(r['sid'],len(r['courtyard_ids']),r['public_edges']) for r in rows if r['courtyard_ids']])


