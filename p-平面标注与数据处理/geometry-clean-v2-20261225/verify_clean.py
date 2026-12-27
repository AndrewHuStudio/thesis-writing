import pathlib,argparse,json,hashlib,collections,csv,math,xml.etree.ElementTree as E
from PIL import Image
from shapely.geometry import Polygon,Point
from shapely.ops import unary_union
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 a=argparse.ArgumentParser();a.add_argument('--root',type=pathlib.Path,required=True);a.add_argument('--output',type=pathlib.Path,required=True);args=a.parse_args();root=args.root.resolve();out=args.output.resolve();m=read(out/'manifest.json');geom=root/'p-平面标注与数据处理/geometry-v1-20261225/full'
 assert len(m['samples'])==110;assert all(sha(root/f)==h for f,h in read(out/'source-freeze.json').items())
 totals=collections.Counter();ar=collections.Counter();roles=collections.Counter();unresolved=[];backs=[];holes=[]
 for s in m['samples']:
  sid=s['sample_id'];t=out/sid;assert all(sha(t/f)==h for f,h in s['files'].items());d=read(t/'display_geometry.json');g=read(geom/sid/'geometry.json')
  raw={x['id']:x for x in g['spaces']};rooms={x['id']:x for x in d['rooms']};voids={x['id']:x for x in d['preserved_voids']};excluded={x['id']:x for x in d['excluded_external_background']};assert set(rooms)|set(voids)|set(excluded)==set(raw) and len(rooms)+len(voids)+len(excluded)==len(raw)
  assert all(raw[x]==q for k in [rooms,voids,excluded] for x,q in k.items());assert d['original_raw_typed_relations']==g['raw_typed_relations'];assert d['original_reviewed_edges']==g['frozen_reviewed_direct_access']['access']
  draw_edges={tuple(e) for e in d['display_reviewed_access_edges']};orig_edges={tuple(e) for e in g['frozen_reviewed_direct_access']['access']};assert draw_edges=={e for e in orig_edges if set(e)<=set(rooms)} and set(map(tuple,d['excluded_reviewed_edges']))==orig_edges-draw_edges
  indoor=unary_union([Polygon(x['polygon_px']) for x in rooms.values()]);nonroom=unary_union([Polygon(x['polygon_px']) for x in list(voids.values())+list(excluded.values())])
  for e in d['display_gap_layer']:
   for q in e['geometry']:
    v=Polygon(q['exterior'],q['interiors']);assert v.intersection(indoor).area<max(1e-3,indoor.area*1e-10) and v.intersection(nonroom).area<1e-5
  for e in d['entrance_directions']:
   st=e['status'];ar[st]+=1
   if st.startswith('direction_verified'):
    u=e['edge_tangent_xy'];v=e['inward_normal_xy'];assert abs(u[0]*v[0]+u[1]*v[1])<1e-10 and abs(math.hypot(*v)-1)<1e-10 and Polygon(rooms[e['target']]['polygon_px']).contains(Point(*e['inside_probe_px']))
   else:unresolved.append(dict(sample_id=sid,**e))
  for name in ['annotation','graph']:
   r=E.parse(t/(name+'.svg')).getroot();ids={x.get('id') for x in r.iter() if x.get('id')};assert {x[6:] for x in ids if x.startswith('space-')}==set(rooms);assert {x[5:] for x in ids if x.startswith('void-')}==set(voids)
   if name=='graph':assert {x[5:] for x in ids if x.startswith('edge-')}=={'-'.join(e) for e in draw_edges}
   assert {x[9:] for x in ids if x.startswith('entrance-') and not x.startswith('entrance-unresolved-')}=={e['entrance_id'] for e in d['entrance_directions'] if e['status'].startswith('direction_verified')}
  for name in ['original','annotation','graph']:
   with Image.open(t/(name+'.png')) as im:im.verify()
  for q in d['display_roles']:
   roles[q['role']]+=1
   if q['role']!='indoor':backs.append(dict(sample_id=sid,**q))
  for q in d['unfilled_candidates']:holes.append(dict(sample_id=sid,kind=q['kind'],area_px2=q['area_px2'],bounds_px=q['bounds_px'],reason=q['reason']))
  totals.update(source_nodes=len(raw),display_nodes=len(rooms),voids=len(voids),excluded_external=len(excluded),source_edges=len(orig_edges),display_edges=len(draw_edges),excluded_edges=len(orig_edges-draw_edges),gap_count=len(d['display_gap_layer']),unfilled_gap_count=len(d['unfilled_candidates']))
 assert totals=={'source_nodes':10523,'display_nodes':10374,'voids':135,'excluded_external':14,'source_edges':10494,'display_edges':10474,'excluded_edges':20,'gap_count':711,'unfilled_gap_count':356},totals
 assert ar.total()==652 and roles.total()==10523
 for name,rows in [('entrance-review.tsv',unresolved),('background-review.tsv',backs),('unfilled-gap-review.tsv',holes)]:
  fields=list(dict.fromkeys(k for row in rows for k in row));f=out/name
  with f.open('w',encoding='utf-8-sig',newline='') as ff:
   w=csv.DictWriter(ff,fieldnames=fields,delimiter='\t');w.writeheader();w.writerows(rows)
 report=dict(status='PASS',samples=110,svg_count=220,png_count=330,json_count=110,totals=dict(totals),entrance_status_totals=dict(ar),display_roles=dict(roles),source_hash_verified=len(read(out/'source-freeze.json')),added_edges=0,source_geometry_unchanged=True,source_training_labels_unchanged=True)
 (out/'independent-validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()

