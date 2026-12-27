from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import json
p=Path(__file__).parent;x=json.loads((p/'run01'/'summary.json').read_text(encoding='utf8'))
font='C:/Windows/Fonts/msyh.ttc'
def f(n):return ImageFont.truetype(font,n)
im=Image.new('RGB',(1420,1190),'white');d=ImageDraw.Draw(im)
d.text((65,40),'关系感知传播与残差门控消融',font=f(43),fill='#24344A')
d.text((65,110),'同一分层设计代理输入 · 固定 N 候选 · 五外折、三种子',font=f(26),fill='#657386')
r=x['results'];pr=x['prior_comparators']
rows=[('原 Frequency',pr['hierarchical_Frequency']['micro_recall']['mean']*100,'#A6B8CA'),('Self-only（MLP复现）',r['self_only']['micro_recall']['mean']*100,'#477AAB'),('原单一邻接 GCN',pr['hierarchical_GCN']['micro_recall']['mean']*100,'#A6B8CA'),('分关系传播，无残差',r['typed']['micro_recall']['mean']*100,'#A68C8C'),('分关系＋固定残差',r['typed_residual_fixed']['micro_recall']['mean']*100,'#50917F'),('分关系＋学习门控',r['typed_residual_gate']['micro_recall']['mean']*100,'#547EAA')]
for j,(name,v,col) in enumerate(rows):
 y=204+j*131;d.text((65,y),name,font=f(28),fill='#27364A')
 d.rounded_rectangle((65,y+48,1310,y+98),radius=9,fill='#F0F3F7');d.rounded_rectangle((65,y+48,65+1245*min(v/16,1),y+98),radius=9,fill=col)
 d.text((min(65+1245*min(v/16,1)+11,1312),y+51),f'{v:.2f}%',font=f(31),fill='#27364A')
d.line((65,1015,1355,1015),fill='#D9E1E9',width=2)
d.text((65,1040),'条长指标：已标注通行关系候选微平均召回率',font=f(25),fill='#53677C')
d.text((65,1085),'外折已在前期研究中查看，本次为定向探索性复用，非新独立验证。',font=f(24),fill='#657386')
im.save(p/'typed_recall_comparison.png')


