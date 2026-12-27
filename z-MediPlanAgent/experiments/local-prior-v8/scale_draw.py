from pathlib import Path
import json,sys
from PIL import Image,ImageDraw,ImageFont
from shapely import box,union_all
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from scale import net_width
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
out=[]
for name,n in [('medium',46),('large',88)]:
 r=read(P/'scale_corrected'/f'{name}.json');o=r['topology'];g=o['graph'];base=r['ref_plan'];q=r['reference_measure'];t=r['initial'] if name=='medium' else next(x for x in reversed(r['trials']) if x.get('plan') and not x.get('errors'))
 pl=t['plan'];audit=t['width_audit'];failure=t['width_failures'];m=t['actual_measure'];rooms=r['task']['rooms'];groups=sorted({v['group'] for v in g['nodes'].values()});palette=['#dbe7ee','#f1e4cb','#e0eacf','#e8ddee','#ddd5c8','#e2d9d6','#d6e4df','#e5e3c9','#d3dcef','#e7d1d9','#e4ded5','#d5dedc'];colors={g:palette[i%len(palette)] for i,g in enumerate(groups)}
 im=Image.new('RGB',(1800,2300),'white');d=ImageDraw.Draw(im);f='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(f,32);font=ImageFont.truetype(f,22);sm=ImageFont.truetype(f,13)
 for row,(label,pp,met,w) in enumerate([('原任务合法参考平面',base,q,net_width(base,g)),('实际重新生成' if name=='medium' else '全层逐轴求解真实结果',pl,m,audit)]):
  y0=row*1150;fails=[k for k,v in w.items() if not v['pass_width']];d.text((28,y0+16),f'{n}房｜{label}｜占地 {met["footprint"]:.2f}㎡',font=title,fill='#222');d.text((28,y0+65),f'当前公共/候诊净宽保守筛查 {len(fails)} 个未过；红边标记。',font=font,fill='#982f2a')
  bb=pp['boxes'];shape=union_all([box(*a) for a in bb.values()]);x0,y1,x1,y2=shape.bounds;sc=min(1680/(x1-x0),1010/(y2-y1));tx=lambda x,y:(60+(x-x0)*sc,y0+1110-(y-y1)*sc)
  for k,b in bb.items():
   a,c=tx(b[0],b[3]);u,v=tx(b[2],b[1]);node=g['nodes'][k];color='#e9e9e9' if node.get('transit') else colors[node['group']];d.rectangle((a,c,u,v),fill=color,outline='#b52c2c' if k in fails else '#555',width=4 if k in fails else 2)
   if u-a>20 and v-c>15:d.text(((a+u)/2,(c+v)/2),k,font=sm,anchor='mm',fill='#222')
  for z in pp['doors']:
   x,y=z['point'];w2=z['width']/2;pts=[tx(x,y-w2),tx(x,y+w2)] if z['axis']==0 else [tx(x-w2,y),tx(x+w2,y)];d.line(pts,fill='#fff',width=6);d.line(pts,fill='#36768d' if z['kind']=='open' else '#ad6854',width=3)
  for x,y in pp['columns']:
   a,c=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,c,u,v),fill='#333')
 im.save(P/f'{name}{n}_actual_comparison.png')
 row=dict(name=name,rooms=n,actual_boxes=len(pl['boxes']),original_gross=q['footprint'],actual_gross=m['footprint'],original_net=q['net'],actual_net=m['net'],actual_openings=t['public_openings'],width_failures=failure,net_width_details=audit,same_grid=t['same_grid'],same_graph_actual=t['same_graph_actual'],strict_errors=t['strict_errors'],actual_geometry_errors=m['errors'],trace=r['trace'],old_reference_grid=base['grid'],new_grid=pl['grid'])
 out.append(row);print(name,row['actual_boxes'],row['actual_gross'],len(failure),row['same_grid'],row['same_graph_actual'],[(k,audit[k]['continuous_strip'],audit[k]['required']) for k in failure])
(P/'scale_readback.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
