from pathlib import Path
import json
from collections import defaultdict
from itertools import combinations
from PIL import Image,ImageDraw,ImageFont
from shapely import box,union_all
P=Path(__file__).resolve().parent;V4=P.parent/'local-prior-v4';V2=P.parent/'local-prior-v2'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
task=read(V2/'caseB_input.json')['problem'];metrics=read(P/'readback.json');f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
colors={'A':'#d9e7f3','B':'#f4dfc9','C':'#dcebd8','P':'#e7dfed'}
def plan_panel(d,pl,m,rect,scale):
 x,y,w,h=rect;bs=pl['boxes'];x0=min(v[0] for v in bs.values());x1=max(v[2] for v in bs.values());y0=min(v[1] for v in bs.values());y1=max(v[3] for v in bs.values())
 left=x+(w-(x1-x0)*scale)/2;top=y+(h-(y1-y0)*scale)/2
 def xy(px,py):return left+(px-x0)*scale,top+(y1-py)*scale
 for k,b in bs.items():
  a,c=xy(b[0],b[3]),xy(b[2],b[1]);d.rectangle((a,c),fill=colors.get(pl['groups'].get(k),'#b8d7d0'),outline='#344256',width=2)
  title=task['rooms'].get(k,{}).get('name',pl['names'].get(k,k));sz=18
  if len(title)*sz>c[0]-a[0]-6:title=k
  d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),title,font=f(sz),fill='#25344b',anchor='mm')
 for x in pl['grid'][0]:
  if x0<=x<=x1:
   xx=xy(x,y0)[0];a=xy(x,y1)[1];b=xy(x,y0)[1]
   for yy in range(int(a),int(b),12):d.line((xx,yy,xx,min(yy+5,b)),fill='#a4b0b0')
 for y in pl['grid'][1]:
  if y0<=y<=y1:
   yy=xy(x0,y)[1];a=xy(x0,y)[0];b=xy(x1,y)[0]
   for xx in range(int(a),int(b),12):d.line((xx,yy,min(xx+5,b),yy),fill='#a4b0b0')
 for door in pl['doors']:
  xx,yy=xy(*door['point']);half=door['width']*scale/2
  d.line([(xx,yy-half),(xx,yy+half)] if door['axis']==0 else [(xx-half,yy),(xx+half,yy)],fill='#ad6448',width=5)
 for px,py in pl['columns']:
  xx,yy=xy(px,py);d.rectangle((xx-3,yy-3,xx+3,yy+3),fill='#25344b')
 for v in m['voids'] if 'voids' in m else []:
  pts=[xy(*pt) for pt in v['outline']];d.polygon(pts,fill='#efbdb7',outline='#b52f26');d.line(pts+[pts[0]],fill='#b52f26',width=3)
 group=defaultdict(list)
 for k,g in pl['groups'].items():group[g].append(box(*pl['boxes'][k]))
 unions={g:union_all(v) for g,v in group.items()}
 for a,b in combinations(unions,2):
  z=unions[a].envelope.intersection(unions[b].envelope)
  if z.area<=.001:continue
  for g,col in [(a,'#246ca2'),(b,'#986324')]:
   x0_,y0_,x1_,y1_=unions[g].bounds;d.rectangle((xy(x0_,y1_),xy(x1_,y0_)),outline=col,width=3)
  b=z.bounds;aa,cc=xy(b[0],b[3]),xy(b[2],b[1]);d.rectangle((aa,cc),outline='#b52f26',width=4);d.text(((aa[0]+cc[0])/2,aa[1]-17),f'互嵌 {z.area:.1f}㎡',font=f(20),fill='#b52f26',anchor='mm')
def make(n,style,filename):
 ref=read(V4/('chain_local_interlock.json' if n=='chain' else 'ring_line_generic.json'));new=read(P/f'{n}_{style}.json');rows=[ref,new];plans=[r['study']['trials'][0]['plan'] for r in rows];m=[metrics[n]['v4_reference'].copy(),metrics[n][style].copy()]
 for x,r in zip(m,rows):x['voids']=r['readback']['enclosure']['voids']
 ext=[(max(b[2] for b in z['boxes'].values())-min(b[0] for b in z['boxes'].values()),max(b[3] for b in z['boxes'].values())-min(b[1] for b in z['boxes'].values())) for z in plans];sc=min(815/max(x[0] for x in ext),660/max(x[1] for x in ext))
 im=Image.new('RGB',(1800,1180),'white');d=ImageDraw.Draw(im)
 title='链形：互嵌与零非设计凹隙同时实现' if n=='chain' else '环形：真实细胞复形连续划分'
 d.text((40,20),title,font=f(41),fill='#25344b');d.text((40,82),'同27房、同Topology、共享7.5m柱网；求解器真实输出',font=f(26),fill='#657386')
 for i,(pl,me) in enumerate(zip(plans,m)):
  x=40+i*890;d.text((x,140),'v4合法参考' if i==0 else 'v5全层细胞复形联合求解',font=f(30),fill='#25344b')
  plan_panel(d,pl,me,(x,200,835,660),sc)
  d.text((x,890),f'未分配凹隙 {me["unassigned"]:.2f}㎡；组团包络相交 {sum(z["envelope_overlap_m2"] for z in me["actual_group_interlock"]):.2f}㎡',font=f(24),fill='#25344b')
  d.text((x,935),f'实占重叠 {me["actual_overlap"]:.2f}㎡；实际面积 {me["footprint"]:.1f}㎡；患者均路径 {me["patient"]:.2f}m',font=f(22),fill='#25344b')
  if i:
   z=me['cell_certificate'];d.text((x,980),f'室内 {z["positive_indoor"]} 格恰一属；室外 {z["reachable_outdoor"]}/{z["positive_outdoor"]} 格连通',font=f(22),fill='#25344b')
  else:d.text((x,980),'红色填充为原实测凹隙；红框为组团包络交叉',font=f(22),fill='#657386')
 d.text((40,1100),'同尺度居中；橙色=实际门洞；互嵌红框并非实体重叠。建筑流线及结构承载仍需专项验证。',font=f(23),fill='#657386')
 im.save(P/filename)
make('chain','complex_shared','chain_shared_comparison.png')
make('chain','complex_adaptive','chain_adaptive_comparison.png')
make('ring','complex_shared','ring_comparison.png')
# Independent cell certificate picture: whole bounded domain, tiles coloured by actual owner or outside.
r=read(P/'chain_complex_adaptive.json');proof=r['readback']['cell_complex'];pl=r['study']['trials'][0]['plan'];lines=proof['lines'];origin=proof['origin'];m=metrics['chain']['complex_adaptive']['cell_certificate'];im=Image.new('RGB',(1700,1100),'white');d=ImageDraw.Draw(im)
d.text((35,15),'正交细胞复形：室内唯一归属，室外连通证书',font=f(41),fill='#25344b')
d.text((35,80),f'链形27房及4规划公共空间｜{m["positive_indoor"]}正面积室内格｜{m["positive_outdoor"]}外部格均实际连外界',font=f(26),fill='#657386')
scale=min(1570/(lines[0][-1]-lines[0][0]),860/(lines[1][-1]-lines[1][0]));ox=(1700-scale*(lines[0][-1]-lines[0][0]))/2;oy=125
def xy(x,y):return ox+(x-lines[0][0])*scale,oy+(lines[1][-1]-y)*scale
rooms={k:box(*v) for k,v in pl['boxes'].items()}
for i,j,c in proof['categories']:
 a,b=lines[0][i:i+2];x,y=lines[1][j:j+2]
 if a==b or x==y:continue
 aa,cc=xy(a,y),xy(b,x);fill='#edf5f8' if c=='outside' else '#fff0c8'
 if c=='inside':
  p=box((a+origin[0])/10,(x+origin[1])/10,(b+origin[0])/10,(y+origin[1])/10).representative_point()
  k=next(k for k,z in rooms.items() if z.covers(p));fill=colors.get(pl['groups'].get(k),'#b8d7d0')
 d.rectangle((aa,cc),fill=fill,outline='#b3c0c8',width=1)
for k,b in pl['boxes'].items():
 coords=[round(b[i]*10)-origin[i%2] for i in range(4)];aa,cc=xy(coords[0],coords[3]),xy(coords[2],coords[1]);d.rectangle((aa,cc),outline='#344256',width=2)
 d.text(((aa[0]+cc[0])/2,(aa[1]+cc[1])/2),k,font=f(18),fill='#25344b',anchor='mm')
d.text((35,1015),'浅蓝白=真实室外格（不强制全场地填满）；彩色=实际室内占用；所有正面积室内格独立复核恰一属。',font=f(24),fill='#657386')
im.save(P/'cell_certificate.png')

