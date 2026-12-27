from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import json
P=Path(__file__).parent;x=json.loads((P/'run01'/'summary.json').read_text(encoding='utf8'))['results'];font='C:/Windows/Fonts/msyh.ttc'
def f(n):return ImageFont.truetype(font,n)
im=Image.new('RGB',(1320,1230),'white');d=ImageDraw.Draw(im)
d.text((55,35),'完整组织数据：三模型公平对照',font=f(43),fill='#203043')
d.text((55,102),'候选数=N，五来源外折 × 三固定种子；微平均召回率',font=f(25),fill='#637487')
colors=['#A6B8CA','#477AAB','#8FA9B6']
for j,(m,l) in enumerate([('baseline','原设计代理基线'),('hierarchical','新增层级设计代理'),('observed_condition','原SVG已知历史区域条件（回顾性）')]):
 y=180+j*325;d.text((55,y),l,font=f(32),fill='#27364A')
 for i,n in enumerate(('Frequency','MLP','GCN')):
  yy=y+72+i*76;v=x[m+'_'+n]['micro_recall']['mean']*100
  d.text((55,yy+5),n,font=f(25),fill='#27364A');d.rounded_rectangle((235,yy,1190,yy+43),radius=8,fill='#EEF2F5')
  d.rounded_rectangle((235,yy,235+955*min(v/20,1),yy+43),radius=8,fill=colors[i]);d.text((min(235+955*min(v/20,1)+10,1200),yy+1),f'{v:.2f}%',font=f(25),fill='#27364A')
d.text((55,1173),'注：已知历史区域为完成平面信息，不等同设计任务书或真实前置预测。',font=f(22),fill='#637487')
im.save(P/'organization_recall.png')

