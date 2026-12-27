"""Augment independent integrated layer with region geometry summaries and readable vector labels."""
import argparse,collections,csv,hashlib,json,pathlib,xml.etree.ElementTree as E
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid
import integrate_annotations as I
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def geom_summary(ps,origin,W):
 if not ps:return None
 valid=[p for p in ps if p.is_valid and p.area>0]
 if not valid:return None
 u=unary_union(valid);a,b,A,B=u.bounds;cx,cy=u.centroid.coords[0];s=sum(p.area for p in valid);x,y=origin
 return dict(polygon_area_sum_px2=s,polygon_union_area_px2=u.area,coverage_bounds_px=[a,b,A,B],coverage_bbox_width_px=A-a,coverage_bbox_height_px=B-b,coverage_centroid_px=[cx,cy],bbox_width_normalized=(A-a)/W,bbox_height_normalized=(B-b)/W,centroid_width_normalized=[(cx-x)/W,(cy-y)/W],union_area_width2_normalized=u.area/(W*W),sum_area_width2_normalized=s/(W*W),metric_area_m2=None,coverage_not_surveyed_envelope=True,valid_polygons=len(valid),excluded_invalid_polygons=len(ps)-len(valid))
def layer_svg(path,d,mode):
 x,y,X,Y=d['floor']['annotation_bounds_px'];span=max(X-x,Y-y);m=span*.035;sw=span/1600
 r=E.Element('svg',{'xmlns':'http://www.w3.org/2000/svg','viewBox':f'{x-m} {y-m} {X-x+2*m} {Y-y+2*m}'})
 I.tag(r,'title',{},mode+' | 源房间轮廓')
 I.tag(r,'rect',dict(x=x-m,y=y-m,width=X-x+2*m,height=Y-y+2*m,fill='white'));g=I.tag(r,'g',{'id':'rooms'});lab=I.tag(r,'g',{'id':'labels','font-family':'Microsoft YaHei,Arial','fill':'#26343a','text-anchor':'middle','dominant-baseline':'middle'})
 macrocolors={'B01':'#e8c8c4','B02':'#c4d4e0','B03':'#cfd8ce',None:'#f4f4f4'}
 screen={'include':'#d7e4dc','uncertain':'#ede1c5','exclude':'#e8e8e8'}
 for n in d['rooms']:
  a=n['geometry'];s=n['suggested'];f=n['training_screen'];k=n['space_id'];bx,by=a['interior_point_px']
  val=s['board'] if mode=='macro' else f['status'];fill=macrocolors[val] if mode=='macro' else screen[val]
  z=I.tag(g,'polygon',{'id':'room-'+k,'points':I.poly_points(a['polygon_px']),'fill':fill,'stroke':'#686d70','stroke-width':sw,'data-board':str(s['board']),'data-filter':f['status'],'stroke-dasharray':f'{sw*3} {sw*2}' if (mode=='screening' and f['status']!='include') or (mode=='macro' and s['zone_status'].startswith('provisional')) else 'none'})
  I.tag(z,'title',{},f'{k} {s["name"]} | {s["board_label"]} | {f["status"]} {f["reason"]}')
  text=str(val or '背景')
  fs=max(.1,min(span/180,a['bbox_height_px']*.28,a['bbox_width_px']/(max(2,len(text))*.8)))
  I.tag(lab,'text',{'id':'label-'+k,'x':bx,'y':by,'font-size':fs},text)
 E.ElementTree(r).write(path,encoding='utf-8',xml_declaration=True)
def add_region_labels(path,d):
 tree=E.parse(path);r=tree.getroot();ns='{http://www.w3.org/2000/svg}';E.register_namespace('',ns[1:-1])
 x,y,X,Y=d['floor']['annotation_bounds_px'];span=max(X-x,Y-y)
 for mode,rs,col in [('observed-labels',d['observed_regions'],'#8f4d4d'),('candidate-labels',d['candidate_groups'],'#536b7b')]:
  g=E.SubElement(r,ns+'g',{'id':mode,'font-family':'Microsoft YaHei,Arial','fill':col,'text-anchor':'middle','dominant-baseline':'middle'})
  for q in rs:
   label=q['label'] if mode=='observed-labels' else q['group_id'].split(':')[-2]+'/'+q['group_id'].split(':')[-1]
   geom=q.get('outline_geometry' if mode=='observed-labels' else 'member_geometry')
   if not geom:continue
   xx,yy=geom['coverage_centroid_px'];w=geom['coverage_bbox_width_px'];h=geom['coverage_bbox_height_px'];fs=max(.2,min(span/155,w/(max(2,len(label))*.7),h*.16))
   el=E.SubElement(g,ns+'text',{'x':str(xx),'y':str(yy),'font-size':str(fs),'id':'region-label-'+(q['region_id'] if mode=='observed-labels' else q['group_id']).replace(':','-')});el.text=label
 tree.write(path,encoding='utf-8',xml_declaration=True)
def main():
 a=argparse.ArgumentParser();a.add_argument('--integrated',required=True,type=pathlib.Path);a.add_argument('--root',required=True,type=pathlib.Path);a.add_argument('--rerender',action='store_true');args=a.parse_args();out=args.integrated.resolve();mp=out/'manifest.json';m=read(mp);tax=read(args.root/'m-MediGraph/datasets/taxonomy.json');Z={k:v['label'] for k,v in tax['functional_zones'].items() if k.startswith('Z')};ct=collections.Counter()
 for s in m['samples']:
  t=out/s['sample_id'];f=t/'integrated.json';assert sha(f)==s['files']['integrated.json'];d=read(f);x,y,X,Y=d['floor']['annotation_bounds_px'];W=X-x;origin=(x,y);by={n['space_id']:n for n in d['rooms']};p={k:Polygon(n['geometry']['polygon_px']) for k,n in by.items()}
  def members(ids):return geom_summary([p[k] for k in ids],origin,W)
  for b in d['boards'].values():b['member_geometry']=members(b['member_space_ids'])
  for z in d['functional_zones'].values():z['member_geometry']=members(z['member_space_ids'])
  reg={q['region_id']:q for q in d['observed_regions']}
  for q in d['observed_regions']:
   q['member_geometry']=members(q['member_space_ids'])
   ps=[Polygon(v) for v in q.get('outline_px') or []];q['outline_geometry']=geom_summary(ps,origin,W)
   if q['outline_geometry'] is None:ct['invalid_or_missing_observed_outline']+=1
  for q in d['candidate_groups']:
   q['member_geometry']=members(q['member_space_ids'])
   rid=q['observed_region_ids'];label=Z[q['zone']]+' · 候选组团 '+q['group_id'].split(':')[-1]
   if len(rid)==1 and len(set(q['member_space_ids']) & set(reg[rid[0]]['member_space_ids']))>=.8*len(q['member_space_ids']):
    label=reg[rid[0]]['label']+' · '+q['zone']+'候选组团 '+q['group_id'].split(':')[-1]
   q['suggested_group_name']=label;q['name_status']='provisional_component_not_verified_department'
  write(f,d)
  with (t/'region-groups.tsv').open('w',encoding='utf-8-sig',newline='') as ff:
   w=csv.writer(ff,delimiter='\t');w.writerow(['层级','ID','名称','成员数','面积和px²','覆盖并集px²','范围宽px','范围高px','归一面积/W²','影像尺度'])
   for kind,items in [('功能板块',list(d['boards'].values())),('功能分区',list(d['functional_zones'].values())),('原SVG观察区域',d['observed_regions']),('候选组团',d['candidate_groups'])]:
    for q in items:
     g=q.get('member_geometry');w.writerow([kind,q.get('board') if kind=='功能板块' else q.get('zone') if kind=='功能分区' else q.get('region_id') or q.get('group_id'),q.get('label') or q.get('suggested_group_name'),len(q['member_space_ids']),*[g.get(k) if g else None for k in ['polygon_area_sum_px2','polygon_union_area_px2','coverage_bbox_width_px','coverage_bbox_height_px','union_area_width2_normalized']],'像素覆盖，米制未知'])
  add_region_labels(t/'regions.svg',d)
  layer_svg(t/'macro.svg',d,'macro');layer_svg(t/'screening.svg',d,'screening')
  if args.rerender:I.render_png(t/'overview.png',d,Z)
  for f in t.iterdir():s['files'][f.name]=sha(f)
  print('enriched',s['sample_id'],flush=True)
 m['aggregate_geometry']='boards/zones/regions/candidate components: member pixel coverage union/sum/centroid/bbox plus W normalized area; not physical envelopes';m['visual_layers']=['macro.svg','zones.svg','names.svg','regions.svg','access.svg','screening.svg','overview.png'];m['observed_outline_qa']=dict(ct);write(mp,m)
 print('TOTAL',dict(ct))
if __name__=='__main__':main()

