from pathlib import Path
import json,math
from collections import Counter
from shapely.geometry import Polygon,box
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;root=P.parents[1];data=next(root.parent.glob("p-*"));mr=root.parent/'m-MediGraph'
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
ids=read(mr/'experiments/organization-v1-training/run01/fold0/data.json')['sets']['train'];rows=[]
for sid in ids:
 a=read(data/'geometry-v1-20261225/full'/sid/'geometry.json');rooms={s['id']:s for s in a['spaces']};rel=a['frozen_reviewed_direct_access']['access']
 graph={k:[] for k in rooms}
 for x,y in rel:graph[x].append(y);graph[y].append(x)
 for k,h in rooms.items():
  if h['type'] not in ('hall','waiting','corridor'):continue
  if h['rectangularity']<.85:continue
  bb=h['bbox_px'];x,y=h['centroid_px'];sx=(bb[2]-bb[0])/2;sy=(bb[3]-bb[1])/2
  faces={};other=[]
  for z in graph[k]:
   r=rooms[z]
   if r['type'] in ('hall','waiting','corridor','entrance','vertical_core','vestibule'):
    other.append(z);continue
   xx,yy=r['centroid_px'];dx=(xx-x)/sx;dy=(yy-y)/sy
   # Proxy classification by centre offset relative to hub bbox, not exact door direction.
   side=('E' if dx>0 else 'W') if abs(dx)>abs(dy) else ('S' if dy>0 else 'N')
   faces[z]=side
  n=Counter(faces.values())
  if len(faces)<4:continue
  tag='three_face' if len(n)>=3 else 'adjacent_face' if len(n)==2 and not ({'N','S'}<=n.keys() or {'E','W'}<=n.keys()) else 'opposite_or_single'
  rows.append(dict(sample=sid,hub=k,name=h['name'],kind=h['type'],aspect=h['oriented_aspect_ratio'],rectangularity=h['rectangularity'],faces=faces,counts=dict(n),public_neighbors=other,tag=tag))
picked=[]
for tag in ['three_face','adjacent_face']:
 rr=sorted([r for r in rows if r['tag']==tag and r['kind']!='corridor'],key=lambda r:(abs(len(r['faces'])-7),r['aspect'],r['sample']))
 for r in rr:
  if r['sample'] not in [z['sample'] for z in picked]:picked.append(r)
  if len([x for x in picked if x['tag']==tag])>=2:break
(P/'historical_forms.json').write_text(json.dumps(dict(train_sources=ids,total=len(rows),distribution=dict(Counter(r['tag'] for r in rows)),selected=picked,all=rows,limitation='normalized bbox-centroid sector, historical reviewed links only; not true door directions, original scale/column grid unknown'),ensure_ascii=False,indent=2),encoding='utf8')
im=Image.new('RGB',(1400,900),'white');d=ImageDraw.Draw(im);f=ImageFont.truetype('arial.ttf',20)
for ix,r in enumerate(picked):
 x0=(ix%2)*700;y0=(ix//2)*450
 a=read(data/'geometry-v1-20261225/full'/r['sample']/'geometry.json');rs={s['id']:s for s in a['spaces']};keys=[r['hub'],*r['faces'],*r['public_neighbors']];polys=[Polygon(rs[k]['polygon_px']) for k in keys];bounds=[min(v.bounds[0] for v in polys),min(v.bounds[1] for v in polys),max(v.bounds[2] for v in polys),max(v.bounds[3] for v in polys)];scale=min(620/max(1,bounds[2]-bounds[0]),340/max(1,bounds[3]-bounds[1]));tx=lambda x,y:(x0+40+(x-bounds[0])*scale,y0+55+(y-bounds[1])*scale)
 d.text((x0+20,y0+10),f"Case {r['sample']} / {r['hub']} | {r['tag']} {r['counts']}",fill='#202020',font=f)
 for k in keys:
  poly=rs[k]['polygon_px'];c='#f5b6ad' if k==r['hub'] else '#cbd7dd' if k in r['faces'] else '#dddddd'
  d.polygon([tx(*v) for v in poly],fill=c,outline='#555555');d.text(tx(*rs[k]['centroid_px']),k,fill='#333333',font=f)
im.save(P/'historical_forms.png');print(len(rows),dict(Counter(r['tag'] for r in rows)),picked)

