from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
p=Path(__file__).parent
font='C:/Windows/Fonts/msyh.ttc'
def f(n): return ImageFont.truetype(font,n)
im=Image.new('RGB',(1500,750),'white');d=ImageDraw.Draw(im)
d.text((75,42),'空间连通关系预测：两种输入条件',font=f(39),fill='#203043')
d.text((75,106),'固定 N 候选微平均召回率（五外折、三随机种子）',font=f(24),fill='#5B6774')
for j,(label,vals) in enumerate([('设计任务代理',[7.11,11.28,11.20]),('已有平面条件',[47.95,58.31,52.44])]):
    x=80+j*730;d.text((x,190),label,font=f(28),fill='#27364A')
    for i,(n,v,col) in enumerate(zip(['Frequency','MLP','GCN'],vals,['#B7C4D3','#477AAB','#8FA9B6'])):
        y=258+i*116;d.text((x,y-35),n,font=f(24),fill='#27364A'); d.rounded_rectangle((x,y,x+620,y+42),radius=7,fill='#EFF2F5');d.rounded_rectangle((x,y,x+620*v/70,y+42),radius=7,fill=col);d.text((x+620*v/70+8,y+1),f'{v:.2f}%',font=f(25),fill='#27364A')
d.line((75,653,1425,653),fill='#DCE2E8',width=2)
d.text((75,676),'注：已知布局条件使用目标真实几何，不代表尚未生成平面时的预测能力。',font=f(23),fill='#5B6774')
im.save(p/'recall_comparison.png')

