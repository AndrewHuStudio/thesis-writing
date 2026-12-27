"""Direct render of actual generated plans and column coordinates, no synthetic geometry."""
from pathlib import Path
import sys,json,math
from PIL import Image,ImageDraw,ImageFont
from shapely import box,Polygon,union_all
P=Path(__file__).resolve().parent;sys.path[:0]=[str(P.parents[1]),str(P.parent/'local-prior-v10')]
import unified as U
from layout_engine.boundaries import enclosure
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
g=U.G;site=Polygon(U.OLD['layout_site']['buildable_areas'][0]['polygon']['exterior']);bounds=site.bounds
font='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(font,26);sm=ImageFont.truetype(font,17);txt=ImageFont.truetype(font,20)
colors=['#d9e7eb','#e7e1cc','#dce9d3','#e9ddec','#decfc6','#d3e1dc','#d6ddf0','#e9d6d9','#e3dfd0','#d9e1d3'];groups=sorted({z['group'] for z in g['nodes'].values()});palette={k:colors[i%len(colors)] for i,k in enumerate(groups)}
base=read(P.parent/'local-prior-v9'/'objective_corrected'/'central'/'result.json')['assessment']['plan'];pool=read(P.parent/'local-prior-v10'/'continuation_full_pool.json');r=pool[0];old=read(P.parent/'local-prior-v10'/(r['name']+'.json'))['solutions_geometry'][r['zero'][0]['index']];old=dict(boxes=old['boxes'],doors=old['doors'],courts=[],pitch=7.8)
def en(pl):return enclosure(pl|dict(doors=[z|dict(kind='entry') for z in pl['doors'] if z['kind']=='interface']))
def metrics(pl):
 e=en(pl);b=pl['boxes']['arrive'];return e,round(box(*b).area,2),round(max(b[2]-b[0],b[3]-b[1])/min(b[2]-b[0],b[3]-b[1]),2)
rows=read(P/'zero_final_audit.json') if (P/'zero_final_audit.json').exists() else read(P/'selected_audit.json');best=min(rows,key=lambda r:(r['enclosure']['unassigned_m2'],r['enclosure']['shell_m2']))
if (P/'independent_audit.json').exists():
 allrows=read(P/'independent_audit.json');strict=[r for v in allrows.values() for r in v['rows'] if r.get('strict')]
 if strict:best=min(strict,key=lambda r:r['enclosure']['shell_m2'])
items=[('V9｜中心厅初次全层构思',base,'未通过结构与围合；无柱示意'),('V10｜实际零非设计凹隙',old,'结构支承未通过；无柱示意')]
for phase,seed in [(0,42),(1,43)]:
 x=read(P/f'phase{phase}_seed{seed}'/'result.json');pl=x['assessment']['plan'];pl=pl|dict(grid=x['protocol']['grid']);items.append((f'V11｜相位{phase} 上游新构思',pl,'预设参考网格；未通过实际支承与围合'))
items.append(('V11｜结构参与全层联立',best['plan'],'全部独立验收通过' if best.get('strict') else '实际墙柱/净宽复核通过；围合未通过'))
def draw(d,entry,x0,y0,w,h):
 label,pl,note=entry;e,area,ratio=metrics(pl)
 d.text((x0+20,y0+8),label,font=title,fill='#242424');d.text((x0+20,y0+48),f"46房 / 60空间｜建面 {e['shell_m2']:.2f}㎡｜厅 {area:.1f}㎡",font=txt,fill='#555')
 d.text((x0+20,y0+77),f"非设计凹隙 {e['unassigned_m2']:.2f}㎡｜{note}",font=sm,fill='#a13030' if '未通过' in note else '#285a43')
 s=min((w-60)/(bounds[2]-bounds[0]),(h-150)/(bounds[3]-bounds[1]));tx=lambda x,y:(x0+30+(x-bounds[0])*s,y0+h-32-(y-bounds[1])*s)
 d.line([tx(*v) for v in site.exterior.coords],fill='#777',width=2)
 for k,r in pl['boxes'].items():
  a,b=tx(r[0],r[3]);u,v=tx(r[2],r[1]);z=g['nodes'][k];color='#b9d8e3' if k in U.C['hierarchy'] else '#dedede' if z.get('transit') else palette[z['group']];d.rectangle((a,b,u,v),fill=color,outline='#555',width=2)
  if u-a>24 and v-b>14:d.text(((a+u)/2,(b+v)/2),k,font=sm,anchor='mm',fill='#222')
 for j,axis in enumerate(pl.get('grid',[])):
  for v in axis:
   a,b=(tx(v,bounds[1]),tx(v,bounds[3])) if j==0 else (tx(bounds[0],v),tx(bounds[2],v))
   dx,dy=b[0]-a[0],b[1]-a[1];length=math.hypot(dx,dy)
   for off in range(0,int(length),15):
    d.line([(a[0]+dx*off/length,a[1]+dy*off/length),(a[0]+dx*min(length,off+6)/length,a[1]+dy*min(length,off+6)/length)],fill='#9caab1',width=1)
 for z in e['voids']:
  pts=[tx(*x) for x in z['outline']];d.line(pts+[pts[0]],fill='#c72b2b',width=4)
  if z['axis_m2']<5:
   x,y=tx((z['bounds'][0]+z['bounds'][2])/2,(z['bounds'][1]+z['bounds'][3])/2);d.ellipse((x-11,y-11,x+11,y+11),outline='#c72b2b',width=3)
 for z in pl['doors']:
  x,y=z['point'];ww=z['width']/2;points=[tx(x,y-ww),tx(x,y+ww)] if z['axis']==0 else [tx(x-ww,y),tx(x+ww,y)];d.line(points,fill='#fff',width=5);d.line(points,fill='#286f94' if z['kind']=='open' else '#a45f4b',width=3)
 for x,y in pl.get('columns',[]):
  a,b=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,b,u,v),fill='#222',outline='#222')
 d.text((x0+25,y0+h-22),'蓝=公共分流；黑点=实际墙柱；灰虚线=参考网格；红=真实未分配凹隙',font=sm,fill='#555')
for i,z in enumerate(items):
 im=Image.new('RGB',(1350,1100),'white');draw(ImageDraw.Draw(im),z,0,0,1350,1100);im.save(P/f'actual_{i}.png')
im=Image.new('RGB',(2400,2850),'white');d=ImageDraw.Draw(im)
for i,z in enumerate(items):draw(d,z,i%2*1200,i//2*950,1200,950)
im.save(P/'v11_comparison.png')
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
write(P/'representative.json',best)
print('representative',best['index'],best.get('strict'),best['enclosure']['unassigned_m2'],best['enclosure']['shell_m2'],best['concept']['arrival_area'],best['original']['posts'],len(best['plan']['columns']))

