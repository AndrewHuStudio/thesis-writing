from pathlib import Path
import json,math
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).parent;BASE=P.parent/'local-prior-v2'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
metrics=read(P/'readback.json');p=read(BASE/'caseB_input.json')['problem']
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
colors={'A':'#d9e7f3','B':'#f4dfc9','C':'#dcebd8','P':'#e7dfed'}
def draw_panel(d,pl,me,rect,scale):
 x,y,w,h=rect;bs=pl['boxes'];x0=min(v[0] for v in bs.values());x1=max(v[2] for v in bs.values());y0=min(v[1] for v in bs.values());y1=max(v[3] for v in bs.values())
 left=x+(w-(x1-x0)*scale)/2;top=y+(h-(y1-y0)*scale)/2
 def xy(px,py):return (left+(px-x0)*scale,top+(y1-py)*scale)
 for k,b in bs.items():
  a,c=xy(b[0],b[3]),xy(b[2],b[1]);fill=colors.get(pl['groups'].get(k),'#b8d7d0')
  d.rectangle((a,c),fill=fill,outline='#344256',width=3)
  title=p['rooms'].get(k,{}).get('name',pl['names'].get(k,k))
  sz=20 if k in ('A0','B0','C0','$hall','H1','H2','PUB') else 18
  if len(title)*sz>c[0]-a[0]-6:title=k
  d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),title,font=f(sz),fill='#25344b',anchor='mm')
 # Actual grid lines, clipping to displayed building bounding span, no new geometry.
 for px in pl['grid'][0]:
  if x0<=px<=x1:
   xx=xy(px,y0)[0];a=xy(px,y1)[1];b=xy(px,y0)[1]
   for yy in range(int(a),int(b),12):d.line((xx,yy,xx,min(yy+5,b)),fill='#9caaab',width=1)
 for py in pl['grid'][1]:
  if y0<=py<=y1:
   yy=xy(x0,py)[1];a=xy(x0,py)[0];b=xy(x1,py)[0]
   for xx in range(int(a),int(b),12):d.line((xx,yy,min(xx+5,b),yy),fill='#9caaab',width=1)
 for door in pl['doors']:
  xx,yy=xy(*door['point']);axis=door['axis'];half=door['width']*scale/2
  d.line([(xx,yy-half),(xx,yy+half)] if axis==0 else [(xx-half,yy),(xx+half,yy)],fill='#ad6448',width=5)
 for px,py in pl['columns']:
  xx,yy=xy(px,py);d.rectangle((xx-4,yy-4,xx+4,yy+4),fill='#25344b')
 # Only measured unassigned recess polygons in red; not guessed.
 for v in me['voids']:
  pts=[xy(*pt) for pt in v['outline']];d.polygon(pts,fill='#f0b7af',outline='#b52f26');d.line(pts+[pts[0]],fill='#b52f26',width=3)
  cx=sum(x for x,y in pts)/len(pts);cy=sum(y for x,y in pts)/len(pts)
  d.text((cx,cy),f'{v["axis_m2"]:.1f}㎡',font=f(19),fill='#991e1c',anchor='mm')
for n in ['chain','ring']:
 title={'chain':'链形公共骨架','ring':'环形公共骨架'}[n]
 a=read(BASE/f'caseB_{n}_prior.json');b=read(P/f'{n}_lns.json')
 rows=[a,b];ms=[metrics[n]['archive'],metrics[n]['lns']]
 plans=[r['study']['trials'][0]['plan'] for r in rows]
 spans=[(max(v[2] for v in z['boxes'].values())-min(v[0] for v in z['boxes'].values()),max(v[3] for v in z['boxes'].values())-min(v[1] for v in z['boxes'].values())) for z in plans]
 scale=min(820/max(v[0] for v in spans),690/max(v[1] for v in spans))
 im=Image.new('RGB',(1800,1150),'white');d=ImageDraw.Draw(im)
 d.text((40,20),title+'：同27房／同Topology 固定对照',font=f(42),fill='#25344b')
 d.text((40,85),'真实求解几何，红色=实测未分配凹隙；无手工填色改图',font=f(26),fill='#657386')
 for j,(pl,m) in enumerate(zip(plans,ms)):
  x=40+j*890;d.text((x,145),'原归档Layout（变间距网格）' if j==0 else '联合求解 + 局部LNS（固定7.5m）',font=f(29),fill='#25344b')
  draw_panel(d,pl,m,(x,205,835,690),scale)
  d.text((x,915),f'未分配凹隙 {m["unassigned_recess"]:.2f}㎡；占地 {m["footprint"]:.1f}㎡',font=f(26),fill='#25344b')
  d.text((x,958),f'室内路径 {m["requested_paths"]}/5；患者均 {m["patient"]:.2f}m；柱 {m["columns"]}个',font=f(23),fill='#25344b')
  d.text((x,998),f'房间通行/公共图保持；实际网格：{"等间距" if m["uniform_grid"] else "变间距"}',font=f(21),fill='#63748a')
 d.text((40,1080),'说明：两方案按同尺度居中，虚线为真实柱网，橙色开口，蓝门诊/橙医技/绿护理/紫公共服务。',font=f(24),fill='#63748a')
 im.save(P/f'{n}_comparison.png')

