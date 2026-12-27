from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
from shapely import box,union_all
from collections import defaultdict
from itertools import combinations
P=Path(__file__).parent;V3=P.parent/'local-prior-v3';V2=P.parent/'local-prior-v2'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
metric=read(P/'readback.json');task=read(V2/'caseB_input.json')['problem']
font=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
colors={'A':'#d9e7f3','B':'#f4dfc9','C':'#dcebd8','P':'#e7dfed'}
def panel(d,pl,m,rect,scale,inter=False):
 x,y,w,h=rect;bs=pl['boxes'];x0=min(v[0] for v in bs.values());x1=max(v[2] for v in bs.values());y0=min(v[1] for v in bs.values());y1=max(v[3] for v in bs.values())
 left=x+(w-(x1-x0)*scale)/2;top=y+(h-(y1-y0)*scale)/2
 def xy(px,py):return left+(px-x0)*scale,top+(y1-py)*scale
 for k,b in bs.items():
  a,c=xy(b[0],b[3]),xy(b[2],b[1]);d.rectangle((a,c),fill=colors.get(pl['groups'].get(k),'#b8d7d0'),outline='#344256',width=2)
  title=task['rooms'].get(k,{}).get('name',pl['names'].get(k,k));sz=19
  if len(title)*sz>c[0]-a[0]-6:title=k
  d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),title,font=font(sz),fill='#25344b',anchor='mm')
 for px in pl['grid'][0]:
  if x0<=px<=x1:
   xx=xy(px,y0)[0];a=xy(px,y1)[1];b=xy(px,y0)[1]
   for yy in range(int(a),int(b),10):d.line((xx,yy,xx,min(yy+4,b)),fill='#a5b1b2')
 for py in pl['grid'][1]:
  if y0<=py<=y1:
   yy=xy(x0,py)[1];a=xy(x0,py)[0];b=xy(x1,py)[0]
   for xx in range(int(a),int(b),10):d.line((xx,yy,min(xx+4,b),yy),fill='#a5b1b2')
 for door in pl['doors']:
  xx,yy=xy(*door['point']);h=door['width']*scale/2
  d.line([(xx,yy-h),(xx,yy+h)] if door['axis']==0 else [(xx-h,yy),(xx+h,yy)],fill='#ad6448',width=4)
 for px,py in pl['columns']:
  xx,yy=xy(px,py);d.rectangle((xx-3,yy-3,xx+3,yy+3),fill='#25344b')
 for v in m['voids']:
  pts=[xy(*pt) for pt in v['outline']];d.polygon(pts,fill='#f1c3bb',outline='#b52f26');d.line(pts+[pts[0]],fill='#b52f26',width=3)
 if inter:
  groups=defaultdict(list)
  for k,g in pl['groups'].items():groups[g].append(box(*pl['boxes'][k]))
  u={g:union_all(v) for g,v in groups.items()}
  for a,b in combinations(u,2):
   z=u[a].envelope.intersection(u[b].envelope)
   if z.area<=.001:continue
   for g,col in [(a,'#246ca2'),(b,'#986324')]:
    x0_,y0_,x1_,y1_=u[g].bounds;aa,cc=xy(x0_,y1_),xy(x1_,y0_);d.rectangle((aa,cc),outline=col,width=4)
   v=z.bounds;aa,cc=xy(v[0],v[3]),xy(v[2],v[1]);d.rectangle((aa,cc),outline='#b52f26',width=4)
   d.text(((aa[0]+cc[0])/2,aa[1]-21),f'组团包络相交 {z.area:.1f}㎡',font=font(19),fill='#b52f26',anchor='mm')
def make(name,styles,labels,outfile,title):
 rows=[];ms=[]
 for s in styles:
  if s=='v3_reference':r=read(V3/f'{name}_lns.json')
  else:r=read(P/f'{name}_{s}.json')
  if 'readback' not in r:return
  rows.append(r);ms.append(metric[name][s])
 plans=[r['study']['trials'][0]['plan'] for r in rows];spans=[(max(v[2] for v in pl['boxes'].values())-min(v[0] for v in pl['boxes'].values()),max(v[3] for v in pl['boxes'].values())-min(v[1] for v in pl['boxes'].values())) for pl in plans]
 scale=min(825/max(v[0] for v in spans),665/max(v[1] for v in spans))
 im=Image.new('RGB',(1800,1150),'white');d=ImageDraw.Draw(im);d.text((40,20),title,font=font(40),fill='#25344b')
 d.text((40,80),'同27房、同硬通行、真实等间距7.5m格网；真实CP生成几何',font=font(25),fill='#63748a')
 for j,(pl,m,label) in enumerate(zip(plans,ms,labels)):
  x=40+j*890;d.text((x,140),label,font=font(28),fill='#25344b');panel(d,pl,m,(x,200,835,665),scale,inter=True)
  d.text((x,900),f'未分配凹隙 {m["unassigned"]:.2f}㎡；占地 {m["footprint"]:.1f}㎡',font=font(24),fill='#25344b')
  d.text((x,945),f'房间尺度变化 {len(m["dimension_changed_rooms"])} / 27；真实路径 {m["paths"]}/5',font=font(24),fill='#25344b')
  d.text((x,990),f'组团包络交叉 {sum(z["overlap_m2"] for z in m["actual_group_envelope_overlap"]):.2f}㎡；实际占用重叠 {m["actual_overlap"]:.2f}㎡',font=font(22),fill='#25344b')
 d.text((40,1080),'红色填充为测得凹隙；红框为组团包络相交，不代表实体房间重叠。橙线是真实开口。图同尺度居中。',font=font(23),fill='#63748a');im.save(P/outfile)
make('chain',['v3_reference','line_case_guided'],['v3预成组团','v4案例启发共享线划分'],'chain_partition.png','链形：从组团放置到整体空间划分')
make('ring',['v3_reference','line_case_guided'],['v3预成组团','v4公共接口引导共享线划分'],'ring_partition.png','环形：从组团放置到整体空间划分')
make('chain',['v3_reference','local_interlock'],['v3合法参考','v4互嵌构思诊断'],'chain_interlock.png','链形：真实组团包络相交示范')
if 'combined_interlock_zero' in metric['chain'] and 'readback' in read(P/'chain_combined_interlock_zero.json'):
 make('chain',['local_interlock','combined_interlock_zero'],['互嵌合法初始解','联合共享线与凹隙优化'],'chain_combined.png','链形：互嵌与连续边界联合试验')
if 'combined_hard_targets' in metric['chain'] and 'readback' in read(P/'chain_combined_hard_targets.json'):
 make('chain',['local_interlock','combined_hard_targets'],['互嵌合法初始解','互嵌+目标缝闭合'],'chain_hard_combined.png','链形：互嵌与目标凹隙闭合联合试验')
# Evidence overview, use individual full-size images for source verification.
out=Image.new('RGB',(2100,1440),'white');d=ImageDraw.Draw(out);d.text((30,20),'五个训练历史案例：只观察空间组织，不复制坐标',font=font(42),fill='#25344b')
for i,sid in enumerate(['101','58','20','109','93']):
 im=Image.open(P/f'case_{sid}_evidence.png');im.thumbnail((690,620));out.paste(im,(i%3*700,85+i//3*650))
out.save(P/'history_overview.png')

