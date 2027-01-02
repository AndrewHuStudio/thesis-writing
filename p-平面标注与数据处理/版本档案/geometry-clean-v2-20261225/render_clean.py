"""Display-only clean SVG/PNG for frozen medical floorplan data; no source edits."""
import argparse,collections,json,hashlib,math,pathlib,re,sys,xml.etree.ElementTree as ET
from PIL import Image,ImageDraw,ImageOps
import numpy as np
from shapely.geometry import Polygon,Point,LineString
from shapely.ops import unary_union
from shapely.strtree import STRtree
import matplotlib
matplotlib.use('Agg');matplotlib.rcParams['svg.fonttype']='path';matplotlib.rcParams['font.sans-serif']=['Microsoft YaHei','Arial','DejaVu Sans'];matplotlib.rcParams['axes.unicode_minus']=False
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as Patch,PathPatch,FancyArrowPatch
from matplotlib.path import Path
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def polys(g):
 if g.geom_type=='Polygon':return [g] if g.area>1e-7 else []
 if g.geom_type in ('MultiPolygon','GeometryCollection'):return [p for x in g.geoms for p in polys(x)]
 return []
def pjson(g):return [dict(exterior=list(map(list,x.exterior.coords)),interiors=[list(map(list,r.coords)) for r in x.interiors]) for x in polys(g)]
def fromjson(q):return Polygon(q['exterior'],q.get('interiors',[]))
def draw_poly(ax,p,fill,stroke,lw=.3,gid=None,hatch=None,alpha=1.0,zorder=1):
 # Matplotlib compound path uses orient() so holes remain holes.
 from shapely.geometry.polygon import orient
 p=orient(p,sign=1.0);coords=[];codes=[]
 for ring in [p.exterior,*p.interiors]:
  v=list(ring.coords);coords.extend(v);codes.extend([Path.MOVETO]+[Path.LINETO]*(len(v)-2)+[Path.CLOSEPOLY])
 el=PathPatch(Path(coords,codes),facecolor=fill,edgecolor=stroke,linewidth=lw,hatch=hatch,alpha=alpha,zorder=zorder)
 if gid:el.set_gid(gid)
 ax.add_patch(el);return el
def background_role(s,sid,indoor,tol):
 name=s['name'];typ=s['type'];g=Polygon(s['polygon_px']);contact=g.boundary.intersection(indoor.buffer(tol)).length/max(g.length,1e-9)
 explicit_inside=bool(re.search(r'内庭|内院|中庭|天井|门厅上空|中厅上空|中央庭院|center courtyard|inner courtyard|两层通高',name,re.I))
 explicit_outside=bool(re.search(r'室外绿化|入口外绿化|室外空间|室外庭院|back yard|药用植物区',name,re.I)) or s.get('scope')=='external_landscape'
 if sid=='98' and s['id']=='S027':return 'external_landscape_excluded',contact,'source image visually confirmed exterior planted court, user specified'
 exterior_verified={('02','S252'),('08','S311'),('08','S312'),('08','S313'),('08','S314'),('08','S321'),('80','S024')}
 if (sid,s['id']) in exterior_verified:return 'external_landscape_excluded',contact,'source image visually reviewed: planted perimeter or exterior garden beyond building, not indoor room'
 if (sid,s['id']) in {('77','S020'),('83','S021')}:return 'courtyard_void_preserved',contact,'source image visually reviewed: genuine landscaped courtyard in building notch, retain void outline'
 if (sid,s['id'])==('30','S071'):return 'nonroom_context_preserved',contact,'source image visually reviewed: interior water-landscape platform, preserve outline, not personnel room'
 if typ not in {'courtyard','landscape'}:
  if s.get('level')=='landscape' or s['id'] in []:return 'nonroom_context_preserved',contact,'source is outdoor or covered functional context; preserve outline, not grass'
  return 'indoor',contact,'source room type'
 if explicit_inside or contact>=.57:return 'courtyard_void_preserved',contact,'original background/void name or high boundary contact with room coverage; preserve void outline'
 if explicit_outside or (typ=='landscape' and contact<.32):return 'external_landscape_excluded',contact,'source background label and external placement/name'
 return 'unresolved_background_outline',contact,'background type but enclosure/location not independently established; outline only'
def dark_fraction(img,p):
 x,y,X,Y=p.bounds;bb=(max(0,math.floor(x)),max(0,math.floor(y)),min(img.width,math.ceil(X)+1),min(img.height,math.ceil(Y)+1))
 if bb[2]<=bb[0] or bb[3]<=bb[1]:return 0
 crop=img.crop(bb);mask=Image.new('1',crop.size);dr=ImageDraw.Draw(mask)
 def pts(r):return [(a-bb[0],b-bb[1]) for a,b in r]
 dr.polygon(pts(p.exterior.coords),fill=1)
 for r in p.interiors:dr.polygon(pts(r.coords),fill=0)
 m=np.asarray(mask,dtype=bool);a=np.asarray(crop);return float(np.mean(a[m]<140)) if m.any() else 0.
def get_gaps(sid,rooms,voids,outside,img,raw):
 pp={s['id']:Polygon(s['polygon_px']) for s in rooms};u=unary_union(list(pp.values()));x,y,X,Y=u.bounds;span=max(X-x,Y-y);rad=span*.004;area_med=float(np.median([q.area for q in pp.values()]))
 void=unary_union([Polygon(s['polygon_px']) for s in voids+outside]) if voids+outside else Polygon()
 enclosure=unary_union([u]+[Polygon(s['polygon_px']) for s in voids])
 knownwalls={tuple(sorted((r['source'],r['target']))) for r in raw if r['type']=='shared_wall'}
 # Candidate topology-free gap mask only; do not modify room polygons or add graph edges.
 closed=u.buffer(rad,join_style=2).buffer(-rad,join_style=2).difference(u).difference(void)
 hole_geoms=[Polygon(r).difference(void) for q in polys(enclosure) for r in q.interiors]
 holes=unary_union([q for x in hole_geoms for q in polys(x)]).difference(u).difference(void);strips=closed.difference(holes)
 verified_narrow=sid in {'17','73','54','108','98','77'}
 verified_holes=sid in {'77','108','54','98'}
 result=[];filtered=[];ks=list(pp);tree=STRtree([pp[k] for k in ks]);tol=max(.7,span*.0004)
 for kind,geoms in [('narrow',polys(strips)),('hole',polys(holes))]:
  for g in geoms:
   if g.area<max(.02,rad*rad*.035):continue
   inds=tree.query(g.buffer(tol),predicate='intersects')
   near=sorted({ks[int(i)] for i in inds if pp[ks[int(i)]].distance(g)<=tol})
   frac=dark_fraction(img,g);wall=any(a in near and b in near for a,b in knownwalls)
   bx,by,BX,BY=g.bounds;thin=min(BX-bx,BY-by)<rad*2.5 or g.area<area_med*.08
   if kind=='narrow' and len(near)>=2 and (frac>=.18 or wall or verified_narrow):
    style='wall_or_interface_display_underlay' if frac>=.18 or wall else 'unallocated_interface_display_underlay'
    why='original-image dark line coverage / explicit shared_wall evidence' if frac>=.18 or wall else 'representative source drawing visually reviewed: wall/interface strip; not newly allocated room'
   elif kind=='hole' and verified_holes:
    style='unallocated_interior_display_underlay'
    why='source drawing explicitly checked: enclosed omitted indoor interface/counter/room, not yard; leave as unlabeled display underlay'
   elif kind=='hole' and thin and len(near)>=2 and (frac>=.23 or wall):
    style='wall_or_interface_display_underlay';why='small enclosed seam with source dark-line or shared_wall evidence'
   else:
    filtered.append(dict(kind=kind,area_px2=g.area,bounds_px=list(g.bounds),near_space_ids=near,dark_fraction=frac,reason='unverified gap or possible true void; not filled',geometry=pjson(g)));continue
   result.append(dict(gap_id=f'D{len(result)+1:03d}',kind=kind,display_style=style,source_dark_fraction=frac,source_shared_wall=wall,near_space_ids=near,area_px2=g.area,evidence=why,geometry=pjson(g),not_room_or_access=True))
 if sid=='77':
  # Independently seen thick wall between tiled entrance and enclosed storage; display only.
  manual=Polygon([(422.4,359.1),(432.4,359.1),(432.4,418.9),(422.4,418.9)]).difference(u).difference(void)
  already=unary_union([fromjson(q) for e in result for q in e['geometry']]);manual=manual.difference(already)
  if manual.area>0.1:result.append(dict(gap_id=f'D{len(result)+1:03d}',kind='source_reviewed_wall_gap',display_style='wall_or_interface_display_underlay',source_dark_fraction=dark_fraction(img,manual) if manual.geom_type=='Polygon' else None,source_shared_wall=False,near_space_ids=['S014','S019'],area_px2=manual.area,evidence='original source image shows vertical dark wall between entrance and storage, 10px annotation gap',geometry=pjson(manual),not_room_or_access=True))
 assert all(Polygon(q['exterior'],q['interiors']).intersection(u).area<max(1e-3,u.area*1e-10) for e in result for q in e['geometry'])
 assert not any(Polygon(q['exterior'],q['interiors']).intersection(void).area>1e-5 for e in result for q in e['geometry'])
 return result,filtered,u
def arrow(q,pp,union,span,sample_id):
 sid=q['target'];src=tuple(q['position_px']);rec=dict(entrance_id=q['id'],name=q.get('name'),target=sid,source_position_px=list(src))
 if sid not in pp:return dict(rec,status='excluded_background_entrance_not_reassigned')
 if sample_id=='17' and q['id']=='E001':
  # Source point is on the actual horizontal double-door, 47px below approximate polygon top.
  assert pp[sid].contains(Point(src[0],src[1]+5))
  return dict(rec,status='direction_verified_source_boundary',edge_px=[[853,src[1]],[940,src[1]]],display_anchor_px=list(src),inward_normal_xy=[0,1],edge_tangent_xy=[1,0],orthogonality_dot_abs=0.0,source_to_display_offset_px=0.0,inside_probe_px=[src[0],src[1]+5],inward_probe_inside_target=True,source_visual_evidence='visible horizontal double-door at source y847; polygon top y800 is coarse',outward_probe_outside_indoor=False)
 p=pp[sid];probe=max(1.1,span*.0028);farprobe=max(probe*2,span*.008);tol=max(4.,span*.024);choices=[]
 for aa,bb in zip(p.exterior.coords,list(p.exterior.coords)[1:]):
  a=np.array(aa);b=np.array(bb);t=b-a;L=float(np.linalg.norm(t))
  if L<.5:continue
  u=t/L;v=np.array(src);lam=float(np.clip(np.dot(v-a,u),0,L));pr=a+u*lam;dist=float(np.linalg.norm(v-pr));n=np.array([-u[1],u[0]])
  # At corners use nearby interior point along segment for sidedness.
  qtest=a+u*min(max(lam,min(L*.25,probe)),max(L-min(L*.25,probe),0))
  short=min(probe,max(.25,L*.20))
  if p.contains(Point(*(qtest+n*short))):inn=n
  elif p.contains(Point(*(qtest-n*short))):inn=-n
  else:continue
  # Outer side of wall/interface must be outside the indoor graph coverage at a modest distance.
  if union.contains(Point(*(qtest-inn*farprobe))):continue
  inward_check=p.contains(Point(*(qtest+inn*short)))
  if not inward_check:continue
  choices.append((dist,pr,u,inn,a,b,short,qtest))
 if not choices:return dict(rec,status='direction_unresolved_no_exposed_target_edge',threshold_px=tol)
 choices.sort(key=lambda x:x[0]);dist,pr,u,n,a,b,short,qtest=choices[0]
 if dist>tol:return dict(rec,status='direction_unresolved_source_point_far_from_exposed_edge',closest_edge_distance_px=dist,threshold_px=tol)
 for cand in choices[1:]:
  if cand[0]-dist>max(.5,span*.0006):break
  if float(np.dot(cand[3],n))<.8:return dict(rec,status='direction_unresolved_multiple_nearby_edge_normals',closest_edge_distance_px=dist,threshold_px=tol)
 # Display anchor projects onto actual target border; original point retained unchanged.
 perp=abs(float(np.dot(u,n)));assert perp<1e-10
 return dict(rec,status='direction_verified_geometric_normal',edge_px=[list(a),list(b)],display_anchor_px=list(pr),inward_normal_xy=list(n),edge_tangent_xy=list(u),orthogonality_dot_abs=perp,source_to_display_offset_px=dist,threshold_px=tol,inside_probe_px=list(qtest+n*short),inward_probe_inside_target=True,outward_probe_outside_indoor=True)
def build(root,sid,d,sem):
 source=d['source'];assert all(sha(root/v['path'])==v['sha256'] for v in source.values())
 img=ImageOps.grayscale(Image.open(root/source['image']['path']));assert img.size==(d['image']['width'],d['image']['height'])
 spaces=d['spaces'];raw=d['raw_typed_relations'];base=[s for s in spaces if s['type'] not in {'landscape','courtyard'} and sem[s['id']]['functional_zone']!='not_applicable'];assert base
 iu=unary_union([Polygon(s['polygon_px']) for s in base]);x,y,X,Y=iu.bounds;span=max(X-x,Y-y);rooms=[];voids=[];outside=[];roles=[]
 for s in spaces:
  if sem[s['id']]['functional_zone']=='not_applicable' and s['type'] not in {'landscape','courtyard'}:
   role,ct,why='nonroom_context_preserved',0.,'existing taxonomy not_applicable; named functional/outdoor context kept as outline, not erased'
  else:role,ct,why=background_role(s,sid,iu,span*.008)
  roles.append(dict(space_id=s['id'],name=s['name'],role=role,source_type=s['type'],source_scope=s['scope'],boundary_contact_fraction=ct,reason=why,area_px2=s['polygon_area_px2']))
  if role=='indoor':rooms.append(s)
  elif role=='external_landscape_excluded':outside.append(s)
  else:voids.append(s)
 pp={s['id']:Polygon(s['polygon_px']) for s in rooms};visible=set(pp);orig_edges=d['frozen_reviewed_direct_access']['access'];edges=[e for e in orig_edges if e[0] in visible and e[1] in visible];removed=[e for e in orig_edges if e not in edges]
 # Protect ALL non-room original polygons from automatic infilling, including hidden exterior.
 gaps,unfilled,indoor=get_gaps(sid,rooms,voids,outside,img,raw)
 arrows=[arrow(q,pp,indoor,span,sid) for q in raw if q['type']=='entrance']
 opens=[dict(relation_id=q['id'],source=q['source'],target=q['target'],**o) for q in raw if q['type']=='access' and q['source'] in visible and q['target'] in visible for o in q.get('openings',[])]
 xmin,ymin,xmax,ymax=unary_union([Polygon(s['polygon_px']) for s in rooms+voids]).bounds;span2=max(xmax-xmin,ymax-ymin);m=span2*.042
 bounds=[max(0,xmin-m),max(0,ymin-m),min(img.width,xmax+m),min(img.height,ymax+m)]
 clean=dict(schema='mediplan.clean_display.v2',sample_id=sid,project=d['project'],sample_class=d['sample_class'],source=source,room_count=len(rooms),original_node_count=len(spaces),rooms=rooms,preserved_voids=voids,excluded_external_background=outside,display_roles=roles,display_gap_layer=gaps,unfilled_candidates=unfilled,entrance_directions=arrows,located_openings=opens,display_reviewed_access_edges=edges,excluded_reviewed_edges=removed,original_reviewed_edges=orig_edges,original_raw_typed_relations=raw,crop_px=bounds,source_read_only=True,training_geometry_changed=False,training_labels_changed=False,no_edges_added=True)
 assert len(rooms)+len(voids)+len(outside)==len(spaces) and len(edges)+len(removed)==len(orig_edges)
 assert all(a['orthogonality_dot_abs']<1e-10 and a['inward_probe_inside_target'] for a in arrows if a['status'] in {'direction_verified_geometric_normal','direction_verified_source_boundary'})
 return clean,img
def render(d,img,mode,out,figsize=(4.5,5.1),dpi=230,include_svg=True):
 x0,y0,x1,y1=d['crop_px'];span=max(x1-x0,y1-y0);fig=plt.figure(figsize=figsize,facecolor='white');ax=fig.add_axes([.02,.02,.96,.96]);ax.set_xlim(x0,x1);ax.set_ylim(y1,y0);ax.set_aspect('equal',adjustable='box');ax.axis('off')
 scale=figsize[0]/(4.45/2.54)
 if mode=='original':ax.imshow(img,cmap='gray',vmin=0,vmax=255,extent=(0,img.width,img.height,0),interpolation='none')
 else:
  for e in d['display_gap_layer']:
   for j,p in enumerate(e['geometry']):
    verified=e['display_style']=='wall_or_interface_display_underlay';fill='#c8cbca' if verified else '#dfe1df'
    draw_poly(ax,fromjson(p),fill,'none',0,gid='display-gap-'+e['gap_id']+'-'+str(j),hatch=None,zorder=.5)
  for s in d['preserved_voids']:
   draw_poly(ax,Polygon(s['polygon_px']),'white','#8e9693',.40*scale,gid='void-'+s['id'],zorder=.8)
   xx,yy=s['interior_point_px'];ax.text(xx,yy,'庭院/背景' if s['type'] in {'courtyard','landscape'} else '背景界面',ha='center',va='center',fontsize=2.4*scale,color='#7a807f')
  pts={s['id']:s['interior_point_px'] for s in d['rooms']}
  for s in d['rooms']:
   draw_poly(ax,Polygon(s['polygon_px']),'#eeeeed' if mode=='annotation' else '#f3f3f2','#717679' if mode=='annotation' else '#b1b5b6',(.28 if mode=='annotation' else .22)*scale,gid='space-'+s['id'],zorder=1)
  if mode=='annotation':
   for s in d['rooms']:
    xx,yy=pts[s['id']];ww,hh=s['bbox_width_px'],s['bbox_height_px'];fs=max(.85*scale,min(3.1*scale,ww/(x1-x0)*figsize[0]*72/3.1,hh/(y1-y0)*figsize[1]*72*.53))
    el=ax.text(xx,yy,s['id'],ha='center',va='center',fontsize=fs,color='#29343a',clip_on=True,zorder=3);el.set_gid('label-'+s['id'])
   for o in d['located_openings']:
    xx,yy=o['position_px'];el,=ax.plot(xx,yy,marker='o',markersize=1.3*scale,mfc='#a35959' if o['kind']=='door' else 'white',mec='#a35959',mew=.30*scale,linestyle='none',zorder=4);el.set_gid('opening-'+o['id'])
  else:
   for a,b in d['display_reviewed_access_edges']:
    xx,yy=pts[a];u,v=pts[b];el,=ax.plot([xx,u],[yy,v],color='#a35959',linewidth=.42*scale,alpha=.86,zorder=3);el.set_gid('edge-'+a+'-'+b)
   for k,(xx,yy) in pts.items():
    el,=ax.plot(xx,yy,'.',color='#354046',markersize=1.7*scale,linestyle='none',zorder=4);el.set_gid('node-'+k)
  for e in d['entrance_directions']:
   if e['status'] in {'direction_verified_geometric_normal','direction_verified_source_boundary'}:
    a=np.array(e['display_anchor_px']);n=np.array(e['inward_normal_xy']);length=span*.016;start=a-n*length*.77;end=a+n*length*.4
    el=FancyArrowPatch(start,end,arrowstyle='-|>',mutation_scale=4.2*scale,linewidth=.5*scale,color='#333b3d',shrinkA=0,shrinkB=0,zorder=5);el.set_gid('entrance-'+e['entrance_id']);ax.add_patch(el)
   elif not e['status'].startswith('excluded'):
    xx,yy=e['source_position_px'];el,=ax.plot(xx,yy,marker='D',markersize=1.65*scale,mfc='white',mec='#4a5154',mew=.5*scale,linestyle='none',zorder=5);el.set_gid('entrance-unresolved-'+e['entrance_id'])
 fig.savefig(out.with_suffix('.png'),dpi=dpi,facecolor='white')
 if include_svg and mode!='original':
  f=out.with_suffix('.svg');fig.savefig(f,format='svg',facecolor='white');r=ET.parse(f).getroot();ids={a.get('id') for a in r.iter() if a.get('id')}
  assert {a[6:] for a in ids if a.startswith('space-')}=={s['id'] for s in d['rooms']}
  if mode=='graph':assert {a[5:] for a in ids if a.startswith('edge-')}=={'-'.join(e) for e in d['display_reviewed_access_edges']}
  assert {a[9:] for a in ids if a.startswith('entrance-') and not a.startswith('entrance-unresolved-')}=={e['entrance_id'] for e in d['entrance_directions'] if e['status'] in {'direction_verified_geometric_normal','direction_verified_source_boundary'}}
 plt.close(fig)
def main():
 a=argparse.ArgumentParser();a.add_argument('--root',required=True,type=pathlib.Path);a.add_argument('--output',required=True,type=pathlib.Path);a.add_argument('--ids',nargs='*');a.add_argument('--paper',action='store_true');args=a.parse_args();root=args.root.resolve();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
 geom=root/'p-平面标注与数据处理/geometry-v1-20261225/full';gm=read(geom/'manifest.json');sem=collections.defaultdict(dict);ss=root/'m-MediGraph/datasets/space_semantics.jsonl'
 for x in map(json.loads,ss.read_text(encoding='utf-8').splitlines()):sem[x['sample_id']][x['space_id']]=x
 stats=[];freeze={}
 for rec in gm['samples']:
  sid=rec['id']
  if args.ids and sid not in args.ids:continue
  gf=geom/sid/'geometry.json';assert sha(gf)==rec['files']['geometry.json'];freeze[str(gf.relative_to(root))]=sha(gf);d=read(gf)
  for v in d['source'].values():freeze[v['path']]=v['sha256']
  clean,img=build(root,sid,d,sem[sid]);t=out/sid;t.mkdir();write(t/'display_geometry.json',clean)
  for mode in ['original','annotation','graph']:
   render(clean,img,mode,t/mode,figsize=(4.45/2.54,5.05/2.54) if args.paper else (4.5,5.1),dpi=600 if args.paper else 230)
  cnt=collections.Counter(n['status'] for n in clean['entrance_directions']);stats.append(dict(sample_id=sid,source_nodes=clean['original_node_count'],display_nodes=clean['room_count'],voids=len(clean['preserved_voids']),excluded_external=len(clean['excluded_external_background']),source_edges=len(clean['original_reviewed_edges']),display_edges=len(clean['display_reviewed_access_edges']),excluded_edges=len(clean['excluded_reviewed_edges']),openings=len(clean['located_openings']),arrow_status=dict(cnt),gap_count=len(clean['display_gap_layer']),gap_area_px2=sum(g['area_px2'] for g in clean['display_gap_layer']),unfilled_gap_count=len(clean['unfilled_candidates']),files={f.name:sha(f) for f in t.iterdir()}))
  print('ok',sid,stats[-1]['display_nodes'],stats[-1]['display_edges'],stats[-1]['arrow_status'],flush=True)
 totals=collections.Counter();ar=collections.Counter()
 for r in stats:
  for k,v in r.items():
   if isinstance(v,(int,float)):totals[k]+=v
  ar.update(r['arrow_status'])
 freeze[str(ss.relative_to(root))]=sha(ss);write(out/'source-freeze.json',freeze);write(out/'manifest.json',dict(schema='mediplan.clean_display.v2',samples=stats,totals=dict(totals),entrance_status_totals=dict(ar),sources_unchanged=all(sha(root/f)==h for f,h in freeze.items()),training_geometry_changed=False,training_labels_changed=False,visual_only=True))
 print('TOTAL',dict(totals),dict(ar),flush=True)
if __name__=='__main__':main()

