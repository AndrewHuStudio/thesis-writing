"""Fold0 historical whole-floor shape evidence; never fed as heldout geometry."""
from pathlib import Path
import json,statistics,math
from collections import Counter,defaultdict
import networkx as nx
from PIL import Image,ImageDraw,ImageFont
from shapely.geometry import Polygon
from shapely.ops import unary_union
P=Path(__file__).resolve().parent;ROOT=P.parents[1];DATA=next(ROOT.parent.glob('p-*'));M=ROOT.parent/'m-MediGraph'
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
ids=read(M/'experiments/organization-v1-training/run01/fold0/data.json')['sets']['train']
public={'hall','waiting','corridor','entrance','vestibule','vertical_core'}
roles=defaultdict(list);rows=[];case_rows=[]
def quant(v):v=sorted(v);return dict(n=len(v),median=statistics.median(v),q25=v[len(v)//4],q75=v[3*len(v)//4])
for sid in ids:
 g=read(DATA/'hierarchy-v1-20261225/full/observed'/f'{sid}.json');n={x['space_id']:x for x in g['nodes']};r={x['region_id']:x for x in g['regions']}
 pairs=g['frozen_reviewed_direct_access'];pairs=pairs.get('access',[]) if isinstance(pairs,dict) else pairs
 G=nx.Graph();G.add_nodes_from(n);G.add_edges_from(pairs);pub={k for k,v in n.items() if v['geometry']['type'] in public};pg=G.subgraph(pub)
 for k,v in n.items():
  q=v['geometry'];aspect=q.get('oriented_aspect_ratio')
  if aspect and q['type'] in public|{'consultation','treatment','imaging','laboratory','auxiliary_room'}:roles[q['type']].append(aspect)
 for k in pub:
  q=n[k]['geometry'];neighbors=[v for v in G[k] if v not in pub]
  reg=sorted({t for v in neighbors for t in n[v]['observed_region_ids']});members={t:[v for v in neighbors if t in n[v]['observed_region_ids']] for t in reg}
  if len(reg)>=2 and len(neighbors)>=4:rows.append(dict(sid=sid,hub=k,name=q['name'],type=q['type'],aspect=q['oriented_aspect_ratio'],known_region_count=len(reg),region_members=members,neighbor_count=len(neighbors),public_neighbors=list(pg[k]),region_labels={t:r[t]['label'] for t in reg if t in r}))
 case_rows.append(dict(sid=sid,public_nodes=len(pub),public_edges=pg.number_of_edges(),cycle_rank=len(nx.cycle_basis(pg)),public_components=nx.number_connected_components(pg),observed_region_count=len(r),multiple_region_serving_hubs=sum(x['sid']==sid for x in rows)))
chosen=[]
for r in sorted(rows,key=lambda x:(-x['known_region_count'],-x['neighbor_count'],x['sid'])):
 if r['sid'] not in {x['sid'] for x in chosen}:chosen.append(r)
 if len(chosen)==4:break
out=dict(train_ids=ids,public_shared_candidates=len(rows),represented_cases=len({r['sid'] for r in rows}),cases_with_observed_regions=sum(x['observed_region_count']>0 for x in case_rows),public_cycle_cases=sum(x['cycle_rank']>0 for x in case_rows),aspect_distributions={k:quant(v) for k,v in roles.items()},selected=chosen,all_shared_candidates=rows,all_cases=case_rows,limits='original observed regions are retrospective region annotations, not department truth; original reviewed direct access is design precedent only; no target plan geometry, no metric scale/site envelope inference')
(P/'historical_joint_evidence.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
im=Image.new('RGB',(1400,960),'white');d=ImageDraw.Draw(im);f=ImageFont.truetype('arial.ttf',20);colors=['#e3ead6','#e7d6c4','#d7dfef','#e4d8ee','#e0d9d0','#e5d8d8']
for ix,r in enumerate(chosen):
 x0=(ix%2)*700;y0=(ix//2)*480;a=read(DATA/'hierarchy-v1-20261225/full/observed'/f'{r["sid"]}.json');n={v['space_id']:v['geometry'] for v in a['nodes']}
 keys={r['hub'],*r['public_neighbors'],*[k for v in r['region_members'].values() for k in v]};polys=[Polygon(n[k]['polygon_px']) for k in keys];bounds=[min(v.bounds[0] for v in polys),min(v.bounds[1] for v in polys),max(v.bounds[2] for v in polys),max(v.bounds[3] for v in polys)];s=min(620/max(1,bounds[2]-bounds[0]),380/max(1,bounds[3]-bounds[1]));tx=lambda x,y:(x0+40+(x-bounds[0])*s,y0+65+(y-bounds[1])*s)
 d.text((x0+20,y0+10),f"Case {r['sid']} / {r['hub']} | {r['known_region_count']} observed regions",fill='#222',font=f)
 for k in sorted(keys):
  color='#efa9a1' if k==r['hub'] else '#dddddd'
  for j,v in enumerate(r['region_members'].values()):
   if k in v:color=colors[j%len(colors)];break
  d.polygon([tx(*v) for v in n[k]['polygon_px']],fill=color,outline='#555')
  d.text(tx(*n[k]['centroid_px']),k,fill='#333',font=f)
im.save(P/'historical_joint_evidence.png')
print('HISTORY',len(ids),len(rows),out['represented_cases'],out['cases_with_observed_regions'],out['public_cycle_cases'],out['aspect_distributions']);print('cases',[(r['sid'],r['hub'],r['known_region_count'],r['neighbor_count']) for r in chosen])
