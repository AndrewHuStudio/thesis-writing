from pathlib import Path
import json,math
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;s=json.loads((P/'summary.json').read_text(encoding='utf8'))
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
models=['Frequency','MLP','ResidualGCN','LocalMLP','LocalGCN'];labels=['Frequency','原MLP','旧残差GCN','局部结构MLP','新局部GCN'];colors=['#8492a5','#51877c','#7f6fa1','#bf8359','#345b9b']
im=Image.new('RGB',(1450,1080),'white');d=ImageDraw.Draw(im);d.text((35,18),'五类模型｜相同完整候选预算的真实召回',font=f(40),fill='#26344a');d.text((35,75),'110图 · 10,355房 · 5来源分组外折 · 3固定种子 · 已见外折探索',font=f(25),fill='#67768b')
x0=110;y0=795;w=1210;h=620
for y in range(0,61,10):
 yy=y0-y/60*h;d.line((x0,yy,x0+w,yy),fill='#e3e8ed',width=1);d.text((x0-15,yy),str(y)+'%',font=f(23),anchor='rm',fill='#67768b')
for j,k in enumerate([1,2,4,8]):
 xx=x0+60+j*(w-120)/3;d.text((xx,y0+30),f'{k}N',font=f(25),anchor='mt',fill='#26344a')
for m,l,c in zip(models,labels,colors):
 vals=[s['models'][m][f'global_{k}N']['micro']['mean']*100 for k in (1,2,4,8)];pts=[(x0+60+j*(w-120)/3,y0-v/60*h) for j,v in enumerate(vals)];d.line(pts,fill=c,width=5)
 for xx,yy in pts:d.ellipse((xx-6,yy-6,xx+6,yy+6),fill=c)
for j,(m,l,c) in enumerate(zip(models,labels,colors)):
 yy=875+(j%3)*47;xx=45+(j//3)*700
 d.line((xx,yy+12,xx+45,yy+12),fill=c,width=6);v=s['models'][m];d.text((xx+58,yy),f"{l}：1N {v['global_1N']['micro']['mean']*100:.2f}%｜4N-RRF {v['typed_RRF_4N']['micro']['mean']*100:.2f}%",font=f(23),fill='#26344a')
d.text((35,1030),'N=房间数；未知对不当负例；扩大预算不是同预算能力提升。',font=f(23),fill='#67768b');im.save(P/'recall_curve.png')
im=Image.new('RGB',(1450,950),'white');d=ImageDraw.Draw(im);d.text((35,18),'局部结构与传播：配对来源组效应',font=f(40),fill='#26344a');d.text((35,75),'105来源组 · 2000重采样 · 探索性，不等同独立验证',font=f(24),fill='#67768b')
keys=[('LocalGCN-ResidualGCN-global-1N','新GCN − 旧残差GCN（1N）'),('LocalGCN-LocalMLP-global-1N','新GCN − 局部结构MLP（1N）'),('LocalGCN-ResidualGCN-typed_RRF-4N','新GCN − 旧残差GCN（4N RRF）'),('LocalGCN-LocalMLP-typed_RRF-4N','新GCN − 局部结构MLP（4N RRF）')]
x0=730;scale=330;d.line((x0,140,x0,690),fill='#333',width=3)
for x in (-1,-.5,0,.5,1):
 xx=x0+x*scale;d.line((xx,690,xx,700),fill='#888',width=2);d.text((xx,715),f'{x:+.1f}',font=f(21),anchor='mt',fill='#566')
for j,(k,label) in enumerate(keys):
 r=s['comparisons'][k];delta=r['micro_delta']*100;lo,hi=[a*100 for a in r['micro_ci95']];y=180+j*130;c='#345b9b' if j%2==0 else '#ae7452'
 d.text((30,y-32),label,font=f(25),fill='#26344a');d.line((x0+lo*scale,y+4,x0+hi*scale,y+4),fill=c,width=6);d.ellipse((x0+delta*scale-9,y-5,x0+delta*scale+9,y+13),fill=c);d.text((1010,y-10),f'{delta:+.3f}pp',font=f(25),fill=c);d.text((1010,y+25),f'[{lo:+.3f}, {hi:+.3f}]',font=f(21),fill='#67768b')
d.text((35,805),'1N完整传播均值11.459%；同权重切断消息约11.458%。',font=f(30),fill='#26344a');d.text((35,855),'小幅旧模型提升不代表传播独立优势；匹配MLP仍不低于新GCN。',font=f(24),fill='#67768b');im.save(P/'propagation_ablation.png')
