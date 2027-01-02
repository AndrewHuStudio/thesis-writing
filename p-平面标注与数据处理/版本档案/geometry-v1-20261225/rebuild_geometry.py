import argparse,json,pathlib,hashlib,math,collections,sys,xml.etree.ElementTree as E
from shapely.geometry import Polygon
from shapely.ops import unary_union
from PIL import Image,ImageOps
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def rows(p):return {o['sample_id']:o for o in map(json.loads,p.read_text(encoding='utf-8').splitlines())}
def draw(p,sp,rs,box,mode):
 x,y,X,Y=box;w,h=X-x,Y-y;m=max(w,h)*.025; sw=max(w,h)/1600
 r=E.Element('svg',{'xmlns':'http://www.w3.org/2000/svg','viewBox':f'{x-m} {y-m} {w+2*m} {h+2*m}'})
 E.SubElement(r,'title').text='Observed annotated polygons; not a surveyed building envelope'
 E.SubElement(r,'rect',{'x':str(x-m),'y':str(y-m),'width':str(w+2*m),'height':str(h+2*m),'fill':'white'})
 g=E.SubElement(r,'g',id='spaces')
 points={s['id']:s['interior_point_px'] for s in sp}
 for s in sp:
  a=E.SubElement(g,'polygon',{'id':'space-'+s['id'],'points':' '.join(f'{a},{b}' for a,b in s['polygon_px']),'fill':'#efefed','stroke':'#62686c','stroke-width':str(sw),'data-type':s['type']})
  E.SubElement(a,'title').text=s['id']+' '+s['name']
 if mode=='relations':
  for typ,col,dash in [('shared_wall','#a0a0a0','3 3'),('service','#666','8 4'),('access','#a35959',''),('entrance','#333','')]:
   g=E.SubElement(r,'g',id=typ)
   for q in rs:
    if q['type']!=typ:continue
    a,b=points[q['source']] if q['source'] is not None else q['position_px'];c,d=points[q['target']]
    at={'id':'relation-'+q['id'],'data-type':typ,'data-source':str(q['source']),'data-target':q['target'],'x1':str(a),'y1':str(b),'x2':str(c),'y2':str(d),'stroke':col,'stroke-width':str(sw*1.4)}
    if dash:at['stroke-dasharray']=dash
    E.SubElement(g,'line',at)
 if mode=='annotation':
  g=E.SubElement(r,'g',id='openings')
  for q in rs:
   for o in q.get('openings',[]):
    a,b=o['position_px'];E.SubElement(g,'circle',{'id':'opening-'+o['id'],'cx':str(a),'cy':str(b),'r':str(sw*3),'fill':'#a35959' if o['kind']=='door' else 'white','stroke':'#a35959','stroke-width':str(sw),'data-kind':o['kind'],'data-relation':q['id']})
   if q['type']=='entrance':
    a,b=q['position_px'];t=sw*5;E.SubElement(g,'polygon',{'id':'entrance-'+q['id'],'points':f'{a},{b-t} {a-t},{b+t} {a+t},{b+t}','fill':'#444','data-target':q['target']})
 if mode!='geometry':
  g=E.SubElement(r,'g',{'id':'labels','font-family':'Arial,sans-serif','text-anchor':'middle','font-size':str(max(w,h)/230),'fill':'#29343a'})
  for s in sp:
   a,b=points[s['id']];E.SubElement(g,'text',{'id':'label-'+s['id'],'x':str(a),'y':str(b)}).text=s['id']
 E.ElementTree(r).write(p,encoding='utf-8',xml_declaration=True)
 # Independent XML round trip of exact polygons, relation endpoints and opening IDs.
 ids={z.get('id'):z for z in E.parse(p).getroot().iter() if z.get('id')}
 assert {k[6:] for k in ids if k.startswith('space-')}==set(points)
 for s in sp:assert [[float(v) for v in z.split(',')] for z in ids['space-'+s['id']].get('points').split()]==s['polygon_px']
 if mode=='relations':
  assert {k[9:] for k in ids if k.startswith('relation-')}=={q['id'] for q in rs}
  for q in rs:
   z=ids['relation-'+q['id']];assert (z.get('data-type'),z.get('data-source'),z.get('data-target'))==(q['type'],str(q['source']),q['target'])
 if mode=='annotation':
  assert {k[8:] for k in ids if k.startswith('opening-')}=={o['id'] for q in rs for o in q.get('openings',[])}
  assert {k[9:] for k in ids if k.startswith('entrance-')}=={q['id'] for q in rs if q['type']=='entrance'}
def run(root,entry,out,review,scope):
 sid=entry['sample_id'];d=read(root/entry['files']['annotation']['path']);raw=d['spaces'];rs=d['relations'];im=d['image']
 pp=[Polygon(s['polygon_px']) for s in raw];index={s['id'] for s in raw}
 assert len(index)==len(raw) and all(p.is_valid and p.area>0 for p in pp)
 assert len(rs)==len({q['id'] for q in rs})
 assert all(q['target'] in index and (q['source'] in index or (q['source'] is None and q['type']=='entrance')) for q in rs)
 assert set(review['space_ids'])==index
 u=unary_union(pp);x,y,X,Y=u.bounds;w=X-x;h=Y-y;total=sum(p.area for p in pp);sp=[]
 for s,p in zip(raw,pp):
  q=p.minimum_rotated_rectangle;v=list(q.exterior.coords);ll=[math.dist(v[i],v[i+1]) for i in range(4)];a,b,A,B=p.bounds;cx,cy=p.centroid.coords[0];rx,ry=p.representative_point().coords[0]
  sp.append(dict(s,centroid_px=[cx,cy],interior_point_px=[rx,ry],centroid_relative_annotation_bounds=[(cx-x)/w,(cy-y)/h],centroid_relative_image=[cx/im['width'],cy/im['height']],bbox_px=[a,b,A,B],bbox_width_px=A-a,bbox_height_px=B-b,minimum_rotated_rectangle_px=v,oriented_long_px=max(ll),oriented_short_px=min(ll),oriented_aspect_ratio=max(ll)/min(ll),polygon_area_px2=p.area,polygon_area_share_of_sum=p.area/total,compactness_4pi_area_perimeter2=4*math.pi*p.area/p.length,rectangularity=p.area/q.area,metric_dimensions=None,metric_valid=False))
 t=out/sid;t.mkdir()
 side=dict(schema='mediplan.geometry.v1',sample_id=sid,project=entry['project'],sample_class=entry['sample_class'],floor=entry.get('floor'),source=entry['files'],image=im,geometry_status='observed concept-level room polygons, not building envelope or survey',annotation_bounds_px=[x,y,X,Y],annotation_bounds_not_building_envelope=True,annotated_polygon_area_sum_px2=total,annotated_union_area_px2=u.area,annotation_overlap_area_px2=max(0,total-u.area),geometry_masks=dict(room_polygon=True,real_building_envelope=False,wall_geometry=False,courtyard_void_classification=False,column_grid=False,metric_scale=False,department_outline=False),real_building_envelope=None,metric_scale=None,spaces=sp,raw_typed_relations=rs,frozen_reviewed_direct_access=review,frozen_supervision_scope=scope)
 write(t/'geometry.json',side);chk=read(t/'geometry.json')
 assert [{k:s[k] for k in orig} for s,orig in zip(chk['spaces'],raw)]==raw and chk['raw_typed_relations']==rs and chk['frozen_reviewed_direct_access']==review and chk['frozen_supervision_scope']==scope
 for mode in ['geometry','annotation','relations']:draw(t/(mode+'.svg'),sp,rs,[x,y,X,Y],mode)
 return dict(id=sid,spaces=len(sp),relations=dict(collections.Counter(q['type'] for q in rs)),openings=sum(len(q.get('openings',[])) for q in rs),overlap_px2=side['annotation_overlap_area_px2'],area_ratio_sum=sum(s.get('area_ratio',0) or 0 for s in raw),missing_area_ratio_count=sum(s.get('area_ratio') is None for s in raw),files={f.name:sha(f) for f in t.iterdir()})
def preview(root,entry,out):
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 from matplotlib.patches import Polygon as Patch
 plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei','DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
 sid=entry['sample_id'];d=read(out/sid/'geometry.json');x,y,X,Y=d['annotation_bounds_px'];m=max(X-x,Y-y)*.035
 img=ImageOps.grayscale(Image.open(root/entry['files']['image']['path']))
 fig,axes=plt.subplots(1,3,figsize=(15,5.8));fig.suptitle(sid+'  '+entry['project']+' | 真实标注几何与关系',fontsize=16,x=.03,ha='left')
 axes[0].imshow(img,cmap='gray',vmin=0,vmax=255)
 for ax,title in zip(axes,['原始图纸','空间轮廓 / 编号','通行关系 / 非实际线路']):
  ax.set_title(title,fontsize=12,loc='left');ax.set_xlim(x-m,X+m);ax.set_ylim(Y+m,y-m);ax.set_aspect('equal');ax.axis('off')
 points={}
 for s in d['spaces']:
  a,b=s['interior_point_px'];points[s['id']]=(a,b)
  for ax in axes[1:]:ax.add_patch(Patch(s['polygon_px'],facecolor='#efefed',edgecolor='#74787a',lw=.45))
  axes[1].text(a,b,s['id'],ha='center',va='center',fontsize=3.4 if len(d['spaces'])>100 else 5,color='#29343a')
 for q in d['raw_typed_relations']:
  if q['type']=='access':
   a,b=points[q['source']];c,e=points[q['target']];axes[2].plot([a,c],[b,e],lw=.65,color='#a35959',alpha=.8)
   for o in q.get('openings',[]):
    a,b=o['position_px'];axes[1].plot(a,b,marker='o',ms=2.2,mfc='#a35959' if o['kind']=='door' else 'white',mec='#a35959',mew=.45)
  elif q['type']=='entrance':
   a,b=q['position_px'];axes[1].plot(a,b,marker='^',ms=3,color='#474c4f')
 for a,b in points.values():axes[2].plot(a,b,marker='o',ms=1.8,color='#444')
 fig.text(.03,.025,'图中留缝为原始概念标注保留；红线表示原始人员通行关系，不代表实体走廊。',fontsize=10,color='#575c5f')
 fig.subplots_adjust(left=.025,right=.985,bottom=.08,top=.87,wspace=.035);fig.savefig(out/('preview-'+sid+'.png'),dpi=150);plt.close(fig)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=pathlib.Path,required=True);ap.add_argument('--output',type=pathlib.Path,required=True);ap.add_argument('--ids',nargs='*');ap.add_argument('--previews',nargs='*',default=[]);a=ap.parse_args()
 root=a.root.resolve();out=a.output.resolve();out.mkdir(exist_ok=False,parents=True)
 mp=root/'m-MediGraph/datasets/manifest.json';m=read(mp);rp=root/'m-MediGraph/datasets/access_review/direct_access.jsonl';sp=root/'m-MediGraph/datasets/access_review/supervision_scope.jsonl';rv=rows(rp);sc=rows(sp)
 freeze={}
 for s in m['samples']:
  for v in s['files'].values():assert sha(root/v['path'])==v['sha256'];freeze[v['path']]=v['sha256']
 for p in [mp,rp,sp]:freeze[str(p.relative_to(root))]=sha(p)
 write(out/'source-freeze.json',freeze);results=[];errors=[];ss=[s for s in m['samples'] if not a.ids or s['sample_id'] in a.ids]
 for s in ss:
  try:results.append(run(root,s,out,rv[s['sample_id']],sc[s['sample_id']]))
  except Exception as e:errors.append(dict(sample=s['sample_id'],error=repr(e)));print('ERROR',s['sample_id'],repr(e),flush=True)
 for s in ss:
  if s['sample_id'] in a.previews and s['sample_id'] in {r['id'] for r in results}:preview(root,s,out)
 c=collections.Counter()
 for r in results:c.update(r['relations'])
 report=dict(schema='mediplan.geometry.v1',requested=len(ss),succeeded=len(results),errors=errors,source_files_verified=len(freeze),sources_unchanged=all(sha(root/f)==h for f,h in freeze.items()),spaces=sum(r['spaces'] for r in results),raw_typed_relation_counts=dict(c),opening_count=sum(r['openings'] for r in results),samples_with_polygon_overlap=sum(r['overlap_px2']>1e-5 for r in results),metric_scale_valid_count=0,real_building_envelope_valid_count=0,samples=results,preview_files={f.name:sha(f) for f in out.glob('preview-*.png')})
 write(out/'manifest.json',report);print(json.dumps({k:v for k,v in report.items() if k!='samples'},ensure_ascii=False),flush=True)
 if errors or not report['sources_unchanged']:sys.exit(1)
if __name__=='__main__':main()

