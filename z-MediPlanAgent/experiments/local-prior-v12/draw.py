"""Phone-readable graph decisions/actual floor geometry, separate from predictions."""
from pathlib import Path
import sys,json,math
from collections import Counter
from PIL import Image,ImageDraw,ImageFont
from shapely import box,Polygon
P=Path(__file__).resolve().parent;Z=P.parents[1];sys.path.insert(0,str(Z))
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
d=read(P/'decisions.json');i=read(P/'inference.json');arms=['baseline','Frequency','MLP','GCN']
font='C:/Windows/Fonts/msyh.ttc';f=lambda n:ImageFont.truetype(font,n)
names={'arrive':'中央厅','west':'西分流／内科','east':'东分流／外科药事','south':'南分流／医技检验','ped':'儿科支路','treat':'治疗支路'}
# Node locations only for an explicit schematic, not a generated floor plan.
pos={'arrive':(240,190),'west':(85,190),'east':(405,190),'south':(240,350),'ped':(110,465),'treat':(375,465)}
im=Image.new('RGB',(1200,1400),'white');dg=ImageDraw.Draw(im);dg.text((25,15),'v12｜同任务四组Topology实际组织决策',font=f(35),fill='#26344a');dg.text((25,65),'真实checkpoint候选仅作为软证据；下图为公共网络示意，非平面坐标',font=f(23),fill='#626c76')
for k,a in enumerate(arms):
 x0=25+(k%2)*590;y0=120+(k//2)*620;dd=d[a];dg.text((x0,y0),a,font=f(31),fill='#26344a')
 chosen=dd['chosen'];pos['ped']=(pos[chosen['ped_parent']][0],465);pos['treat']=(pos[chosen['treat_parent']][0],465);dg.text((x0,y0+44),f"儿科→{names[chosen['ped_parent']][:3]}　治疗→{names[chosen['treat_parent']][:3]}",font=f(22),fill='#325b75')
 for u,v in dd['public_edges']:
  pu=(x0+pos[u][0],y0+pos[u][1]);pv=(x0+pos[v][0],y0+pos[v][1]);dg.line((pu,pv),fill='#315e88' if set([u,v])&{'ped','treat'} else '#9db6c4',width=6)
 for u,(x,y) in pos.items():
  x+=x0;y+=y0;dg.rounded_rectangle((x-72,y-25,x+72,y+25),radius=8,fill='#dcebf0' if u=='arrive' else '#f0f2f3',outline='#8c9ba4',width=2);dg.text((x,y),names[u],font=f(18),fill='#202c36',anchor='mm')
 m=i['models'].get(a);label='无先验；任务书软近邻' if not m else f"184候选｜覆盖{m['coverage']}/46房｜软证据{sum(r['accepted_soft_support'] for r in dd['candidate_receipts'])}条"
 dg.text((x0,y0+520),label,font=f(20),fill='#4f626c');dg.text((x0,y0+554),'硬医疗关系、四入口、46房不变',font=f(19),fill='#626c76')
im.save(P/'topology_decisions.png')
if not (P/'audit.json').exists():sys.exit(0)
audit=read(P/'audit.json');project=read(Z/'workspace/acceptance/06-1223/medium/input.json')['project'];site=Polygon(project['layout_site']['buildable_areas'][0]['polygon']['exterior']);bounds=site.bounds;graph=d['baseline']['compiled']['graph'];pub=set(d['baseline']['compiled']['concept']['hierarchy']);groups=sorted({z['group'] for z in graph['nodes'].values()});colors=['#d9e7eb','#e7e1cc','#dce9d3','#e9ddec','#decfc6','#d3e1dc','#d6ddf0','#e9d6d9','#e3dfd0','#d9e1d3'];palette={g:colors[k%len(colors)] for k,g in enumerate(groups)}
from layout_engine.boundaries import enclosure
def draw(di,arm,entry,x0,y0,w,h,note):
 di.text((x0+15,y0+12),arm+'｜'+note,font=f(26),fill='#26344a')
 if entry is None:
  di.text((x0+w/2,y0+h/2),'无完整实际房间级几何\nCP不可行或未找到可行解',font=f(28),fill='#a23333',anchor='mm',align='center');return
 pl=entry['plan'];q=entry.get('quality',entry);strict=entry.get('strict',False);e=enclosure(pl|dict(courts=[],doors=[z|dict(kind='entry') for z in pl['doors'] if z['kind']=='interface']))
 di.text((x0+15,y0+51),f"46房/60空间｜建面{q['gross']:.2f}㎡｜厅{q['center_area']:.1f}㎡｜凹隙{q['residual']:.2f}㎡",font=f(19),fill='#555')
 reason='全部研究级独立检查通过' if strict else '未完整通过，非交付图'
 if 'core_failed' in entry and entry['core_failed']:reason+='；净宽失败'+str(len(entry['core_failed']))+'处'
 di.text((x0+15,y0+80),reason,font=f(19),fill='#285a43' if strict else '#a13030')
 s=min((w-55)/(bounds[2]-bounds[0]),(h-145)/(bounds[3]-bounds[1]));tx=lambda x,y:(x0+25+(x-bounds[0])*s,y0+h-27-(y-bounds[1])*s)
 di.line([tx(*v) for v in site.exterior.coords],fill='#888',width=2)
 for k,r in pl['boxes'].items():
  a,b=tx(r[0],r[3]);u,v=tx(r[2],r[1]);z=graph['nodes'][k];color='#bad8e3' if k in pub else '#ddd' if z.get('transit') else palette[z['group']]
  di.rectangle((a,b,u,v),fill=color,outline='#555',width=2)
  if u-a>20 and v-b>15:di.text(((a+u)/2,(b+v)/2),k,font=f(15),anchor='mm',fill='#282828')
 for g in e['voids']:
  pts=[tx(*x) for x in g['outline']];di.line(pts+[pts[0]],fill='#c72b2b',width=4)
 for z in pl['doors']:
  x,y=z['point'];ww=z['width']/2;pts=[tx(x,y-ww),tx(x,y+ww)] if z['axis']==0 else [tx(x-ww,y),tx(x+ww,y)];di.line(pts,fill='#fff',width=5);di.line(pts,fill='#286f94' if z['kind']=='open' else '#a45f4b',width=3)
 for x,y in pl.get('columns',[]):
  a,b=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);di.rectangle((a,b,u,v),fill='#222')
 di.text((x0+18,y0+h-20),'蓝=公共分流；黑=实际墙柱；红=非设计凹隙；未验收不代表施工图',font=f(15),fill='#555')
representatives={}
for a in arms:
 r=audit[a];initial=r.get('upstream');rr=[z for c in r['candidates'] for z in c['rows'] if 'quality' in z]
 strict=[z for z in rr if z['strict']];best=min(strict or rr,key=lambda z:(z['quality']['residual']+sum(z['quality']['wall_cavities']),z['quality']['axis_holes'],z['quality']['gross'])) if rr else None
 representatives[a]=dict(initial=initial,best=best)
 im=Image.new('RGB',(1350,1100),'white');draw(ImageDraw.Draw(im),a,best or initial,0,0,1350,1100,'同预算联立最佳' if best else '实际入口');im.save(P/f'actual_{a}.png')
im=Image.new('RGB',(2200,4*900),'white');di=ImageDraw.Draw(im)
for j,a in enumerate(arms):
 q=representatives[a];draw(di,a,q['initial'],0,j*900,1100,900,'入口几何');draw(di,a,q['best'],1100,j*900,1100,900,'联立最佳' if q['best'] else '联立未获方案')
im.save(P/'geometry_comparison.png')
(P/'representatives.json').write_text(json.dumps(representatives,ensure_ascii=False,indent=2),encoding='utf8')

