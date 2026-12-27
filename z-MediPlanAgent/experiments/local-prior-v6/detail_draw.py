from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent
r=json.loads((P/'compact/ring_three_face_43.json').read_text(encoding='utf8'))
pl=r['study']['trials'][0]['plan'];ws=r['readback']['width']['widths']
im=Image.new('RGB',(1400,1150),'white');d=ImageDraw.Draw(im);ff='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(ff,32);font=ImageFont.truetype(ff,23);sm=ImageFont.truetype(ff,17)
d.text((40,22),'V6 环形公共骨架｜实际联立求解结果',fill='#222222',font=title)
d.text((40,70),'同27间任务；原拓扑、入口、柱网与硬通行关系不变',fill='#555555',font=font)
b=pl['boxes'];X=[v for z in b.values() for v in z[::2]];Y=[v for z in b.values() for v in z[1::2]];x0=min(X);y0=min(Y);sc=min(1260/(max(X)-x0),840/(max(Y)-y0));tx=lambda x,y:(70+(x-x0)*sc,990-(y-y0)*sc)
# Actual 7.5m grid
for x in pl['grid'][0]:
 if x0-1<x<max(X)+1:
  a,c=tx(x,y0-1);_,z=tx(x,max(Y)+1);d.line((a,c,a,z),fill='#ddd',width=1)
for y in pl['grid'][1]:
 if y0-1<y<max(Y)+1:
  a,c=tx(x0-1,y);z,_=tx(max(X)+1,y);d.line((a,c,z,c),fill='#ddd',width=1)
cs={'A':'#d8e9f1','B':'#f5e5c4','C':'#dcebd4','P':'#e8dcee'}
for k,z in b.items():
 x,y=tx(z[0],z[3]);u,v=tx(z[2],z[1]);kk='FOY' if k=='$hall' else k;w=ws.get(kk);color='#eee' if w else cs.get(pl['groups'].get(k,''),'#eee')
 d.rectangle((x,y,u,v),fill=color,outline='#555555',width=3)
 if w:
  text=kk+' '+str(w['continuous_clear_core_m'])+'m'
  d.text(((x+u)/2,(y+v)/2),text,fill='#162b36',font=sm,anchor='mm')
  if w['seat_bands_m_each']:
   # two 0.6m reserved strips along long axis, not installed seating
   if z[2]-z[0]>z[3]-z[1]:
    d.rectangle((x+2,y+3,u-2,y+3+.6*sc),outline='#b69562',width=2)
    d.rectangle((x+2,v-3-.6*sc,u-2,v-3),outline='#b69562',width=2)
   else:
    d.rectangle((x+3,y+2,x+3+.6*sc,v-2),outline='#b69562',width=2)
    d.rectangle((u-3-.6*sc,y+2,u-3,v-2),outline='#b69562',width=2)
 else:d.text(((x+u)/2,(y+v)/2),k,fill='#222222',font=font,anchor='mm')
for z in pl['doors']:
 x,y=z['point'];w=z['width']/2
 if z['axis']==0:pts=[tx(x,y-w),tx(x,y+w)]
 else:pts=[tx(x-w,y),tx(x+w,y)]
 d.line(pts,fill='#fdfdfd',width=7);d.line(pts,fill='#286b85' if z['kind']=='open' else '#b35945',width=4)
for x,y in pl['columns']:
 a,c=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,c,u,v),fill='#333333')
d.text((40,1040),'蓝线：实际2.4m公共开口｜棕线：其他实际开口｜黑方：0.36m柱',fill='#333333',font=font)
d.text((40,1083),'候诊标示净核心宽度含0.6m/侧座带预留；非家具布置及规范审图。',fill='#555555',font=font)
im.save(P/'ring_verified_detail.png')
