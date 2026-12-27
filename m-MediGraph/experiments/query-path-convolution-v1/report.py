from pathlib import Path
import json,zipfile,hashlib
from statistics import mean
from collections import Counter
import numpy as np
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;R=P/'run01';read=lambda p:json.loads(p.read_text(encoding='utf8'))
s=read(P/'summary.json');m=read(R/'manifest.json');seeds=m['seeds']
main=['Onehot62MLP','Onehot62GCN','NoPathMLP','PathMLP','QueryPath']
nm=dict(zip(main,['\u539f62\u7ef4MLP','\u539f62\u7ef4GCN','\u5339\u914d\u65e0\u8def\u5f84MLP','\u540c\u6837\u8def\u5f84\u7279\u5f81MLP','\u6e90\u6761\u4ef6\u8def\u5f84\u5377\u79ef']))
def v(a,k):return s['models'][a][k]['micro']['mean']
def vv(a,k):return s['models'][a]['known_threshold'][k]['mean']
def large(a,k,metric='micro'):return s['models'][a][k]['large_ge100'][metric]['mean']
pct=lambda x:f'{100*x:.2f}%'
def ci(a,b,k,st):
 q=s['comparisons'][f'{a}-{b}-{st}-{k}N'];return f'{100*q["micro_delta"]:+.3f} pp [{100*q["micro_ci95"][0]:+.3f}, {100*q["micro_ci95"][1]:+.3f}]'
stats=[];runs={};abla={k:[] for k in ['outer','same_weight_no_path','same_weight_no_query_gate']}
for k in range(5):
 d=read(R/f'fold{k}'/'results.json');assert len(d)==9
 for key,q in d.items():
  a=key.rsplit('_',1)[0];runs.setdefault(a,[]).append(q)
  if a=='QueryPath':
   for mode in abla:abla[mode].append((int(key.rsplit('_',1)[1]),q[mode]['overall']))
 q=read(R/f'fold{k}'/'data.json')['qa'];assert all(z['max_delta']==0 for z in q['baseline_62_readback'].values())
 stats+=q['path_coverage']['test']
assert len(stats)==110 and sum(x['rooms'] for x in stats)==10356
assert m['compactness_qa']['verified']==10356 and m['compactness_qa']['max_delta']==0
qa=read(R/'fold0/readback.json');assert all(x['delta']<=1e-6 and x['label_mutation_invariant'] for x in qa.values())
def reach(xs,ch,tag,strong=False):
 q=[b['paths'][ch][tag] for b in xs];return sum(z['strong' if strong else 'reachable'] for z in q)/sum(z['count'] for z in q)
def abl(a):
 return mean(sum(z['hits'] for sd,z in abla[a] if sd==seed)/sum(z['positive'] for sd,z in abla[a] if sd==seed) for seed in seeds)
out=['# \u6e90\u6761\u4ef6\u8def\u5f84\u4f20\u64ad\u5b9e\u9a8c\uff5cMediGraph','## \u539f\u56e0\u4e0e\u8bbe\u8ba1',
'\u5386\u53f2\u5148\u9a8c\u56fe\u771f\u5b9e\u623f\u95f4\u5c42\u8fde\u63a5\u8f83\u7a00\u758f\uff0c\u5148\u524d\u666e\u901a\u56fe\u805a\u5408\u53ca\u5173\u7cfb\u6b8b\u5dee\u672a\u8bc1\u660e\u72ec\u7acb\u589e\u76ca\u3002\u6b64\u6b21\u53ea\u505a\u4e00\u4e2a\u9884\u767b\u8bb0\u5b9a\u5411\u5b9e\u9a8c\uff0c\u4e0d\u6309\u7167\u5916\u6298\u7ed3\u679c\u53cd\u590d\u8c03\u53c2\u3002',
'\u5229\u7528\u539f\u6709\u56db\u7c7b\u52a0\u6743\u5173\u7cfb\u901a\u9053\uff08\u623f\u95f4\u5173\u7cfb\u3001\u623f\u95f4+\u5177\u540d\u79d1\u5ba4/\u89d2\u8272\u3001\u529f\u80fd\u533a/\u677f\u5757\u7b49\u3001\u5168\u90e8\u5173\u7cfb\uff09\uff0c\u4ece\u6bcf\u4e2a\u623f\u95f4\u6ce8\u5165\u5355\u4f4d\u6d88\u606f\u5206\u522b\u8fdb\u884c1\u20133\u8df3\u56fa\u5b9a\u8def\u5f84\u5377\u79ef\uff0c\u6309\u5173\u7cfb\u7f6e\u4fe1\u5ea6\u3001\u8282\u70b9\u5ea6\u53ca\u8bad\u7ec3\u5386\u53f2\u51e0\u4f55\u76f8\u4f3c\u5ea6\u8870\u51cf\u8def\u5f84\u8d28\u91cf\u3002\u6bcf\u4e2a\u5019\u9009\u5bf9\u7684\u4e24\u7aef\u8bed\u4e49\u548c\u5386\u53f2\u51e0\u4f55\u4ea7\u751f12\u7ef4\u67e5\u8be2\u95e8\u63a7\uff0c\u5728\u8be5\u6e90\u4e0e\u76ee\u6807\u7684\u4e13\u5c5e\u8def\u5f84\u4e0a\u8bfb\u53d6\u6d88\u606f\uff1b\u4e0d\u662f\u6240\u6709\u90bb\u5c45\u7684\u666e\u901a\u5e73\u5747\u3002\u5404\u8def\u5f84\u53ef\u5305\u542b\u91cd\u590d\u8282\u70b9\uff0c\u4e0d\u7b49\u4e8e\u76f4\u63a5\u901a\u884c\uff0c\u66f4\u4e0d\u7b49\u4e8e\u5b9e\u9645\u6d41\u7ebf\u3002',
'\u4e3a\u6392\u9664\u989d\u5916\u56fe\u7ed3\u6784\u7279\u5f81\u5e26\u6765\u7684\u975e\u4f20\u64ad\u6536\u76ca\uff1a\u4e09\u79cd\u65b0\u6a21\u578b\u53c2\u6570\u5b8c\u5168\u76f8\u540c28,669\uff0c\u8f93\u5165\u539f\u6709153\u7ef4\uff0862\u8bed\u4e49+91\u9644\u52a0\u7ec4\u7ec7/\u5386\u53f2\u4fe1\u606f\uff09\u53ca47\u5bf9\u5c40\u90e8\u7279\u5f81\uff0c\u5e76\u5747\u670912\u901a\u9053\u53ef\u5b66\u4e60\u67e5\u8be2\u5934\u3002\u5339\u914d\u65e0\u8def\u5f84MLP\u5c4f\u853d\u8def\u5f84\uff1b\u8def\u5f84\u7279\u5f81MLP\u53ef\u8bfb\u53d6\u76f8\u540c12\u4e2a\u8fde\u7eed\u8def\u5f84\u6458\u8981\u4f46\u65e0\u6e90\u6761\u4ef6\u8c03\u5236\uff1bQueryPath\u4fdd\u7559\u76f8\u540c\u6458\u8981\u5e76\u5b66\u4e60\u95e8\u63a7\u52a0\u6743\u3002\u539f\u59cb62MLP\u548cGCN\u4f5c\u5f52\u6863\u57fa\u51c6\u3002\u8be5\u65b9\u6cd5\u662f\u56fa\u5b9a\u591a\u5173\u7cfb\u8def\u5f84\u5377\u79ef+\u5b66\u4e60\u67e5\u8be2\u5934\u7684\u7b80\u5316\u56fe\u4f20\u64ad\uff0c\u65e2\u975e\u666e\u901aGCN\uff0c\u4e5f\u4e0d\u662f\u590d\u73b0NBFNet/SEAL\u3002',
'\u53ea\u6709\u8bad\u7ec3\u6e90\u62df\u5408\u5386\u53f2\u7edf\u8ba1\uff0c\u4e0d\u7528\u76ee\u6807\u6210\u54c1\u5750\u6807\u3001\u5b9e\u9645\u95e8\u3001\u540e\u9a8c\u5206\u533a\u3002110\u5f20\u56fe\u3001105\u6765\u6e90\u7ec4\u300110,356\u8282\u70b9\u300110,475\u786e\u8ba4\u76f4\u63a5\u8fb9\u300110,843\u590d\u6838\u65e0\u76f4\u63a5\u901a\u884c\u6807\u7b7e\u3001914,943\u5168\u5019\u9009\u3002\u4e94\u629866/22/22\u5f20\uff0c\u4e09\u79cd\u5b50\uff0c15\u8f6e\uff0c\u9a8c\u8bc11N\u9009\u62e9\uff0c45\u6b21\u65b0\u771f\u5b9e\u62df\u5408\u3002\u6240\u6709\u6765\u6e90\u8bad\u7ec3\u548c\u9884\u6d4b\u8f93\u5165\u4e00\u81f4\u3002',
'## \u7d27\u51d1\u5ea6\u4e13\u9879\u590d\u6838',
'\u65e7geometry-v1\u5bfc\u51fa\u5b57\u6bb5\u5b58\u5728\u6f0f\u5e73\u65b9\uff0c\u4f46\u5f53\u524d\u51bb\u7ed3\u8bad\u7ec3\u94fe\u81ea\u539f\u59cb\u591a\u8fb9\u5f62\u91cd\u65b0\u8ba1\u7b974\u03c0A/P\u00b2\uff0c\u5e76\u4e0d\u8bfb\u53d6\u8be5\u9519\u8bef\u5bfc\u51fa\u5217\u3002\u5bf910,356\u4e2a\u6709\u6548\u7a7a\u95f4\u72ec\u7acb\u91cd\u7b97\u5e76\u9010\u503c\u6838\u5bf9\u6700\u5927\u5dee0\uff0c\u6570\u503c\u5747\u57280\u20131\uff0c\u65e0\u9700\u4fee\u6b63\u672c\u8f6e\u65e2\u670962\u57fa\u51c6\u3002\u65e9\u671f\u76f4\u63a5\u8bfb\u53d6\u5bfc\u51fa\u5b57\u6bb5\u7684\u5b9e\u9a8c\u4e0d\u80fd\u4e0e\u672c\u8f6e\u6df7\u7528\u3002',
'## \u8def\u5f84\u8986\u76d6\u8bca\u65ad\uff08\u5168\u90e8\u5916\u6298\u4e00\u6b21\u6c47\u603b\uff09',
'| \u8def\u5f84\u901a\u9053 | \u786e\u8ba4\u76f4\u63a5\u8fb9\u53ef\u8fbe | \u590d\u6838\u65e0\u76f4\u63a5\u8fb9\u53ef\u8fbe | \u672a\u5224\u5b9a\u7a7a\u95f4\u5bf9\u53ef\u8fbe | \u786e\u8ba4\u76f4\u63a5\u8fb9\u8f83\u5f3a\u8def\u5f84 |','|---|---:|---:|---:|---:|']
for c in ['room','specific_dept_role','zone_board','all']:
 out.append('| '+c+' | '+' | '.join(pct(reach(stats,c,t)) for t in ['positive','reviewed_negative','unknown'])+' | '+pct(reach(stats,c,'positive',True))+' |')
out+=['','\u8f83\u5f3a\u8def\u5f84\u5b9a\u4e49\u4e3a\u56fa\u5b9a\u9884\u767b\u8bb0 log(1+8\u00d7\u4f20\u64ad\u6743\u91cd)>0.1\uff1b\u8be5\u8bca\u65ad\u5b8c\u5168\u4e0d\u7528\u4e8e\u8c03\u53c2\u3002\u672a\u5224\u5b9a\u4e0d\u4f5c\u4e3a\u8d1f\u4f8b\u3002\u623f\u95f4\u5c42\u5230\u79d1\u5ba4\u7684\u660e\u786e\u5173\u7cfb\u6bd4\u5e7f\u6cdb\u677f\u5757\u540c\u5c5e\u66f4\u5177\u6709\u8bbe\u8ba1\u542b\u4e49\uff0c\u800c\u6574\u4f53\u8def\u5f84\u8986\u76d6\u4ecd\u53d7\u73b0\u6709\u5148\u9a8c\u7a00\u758f\u7a0b\u5ea6\u9650\u5236\u3002',
'## \u5b8c\u6574\u5019\u9009\u57df\u5b9e\u9645\u8bad\u7ec3\u7ed3\u679c','| \u6a21\u578b | 1N | 4N | 8N | 4N-RRF | \u5df2\u77e5\u57dfAP | \u5df2\u77e5\u57dfF1 |','|---|---:|---:|---:|---:|---:|---:|']
for a in main:out.append('| '+nm[a]+' | '+' | '.join([pct(v(a,'global_'+str(k)+'N')) for k in [1,4,8]]+[pct(v(a,'typed_RRF_4N')),pct(vv(a,'average_precision')),pct(vv(a,'threshold_f1'))])+' |')
out+=['','N\u4e3a\u623f\u95f4\u8282\u70b9\u6570\u3002\u5019\u9009\u9884\u7b97\u7684\u53ec\u56de\u4e0e\u5df2\u5224\u5b9a\u4e8c\u5206\u7c7b\u57df\u7684AP/F1\u4e0d\u53ef\u6df7\u540c\u3002','## \u914d\u5bf9\u6765\u6e90Bootstrap\u533a\u95f4','| A\u51cfB | 1N | 4N | 8N | 4N-RRF |','|---|---|---|---|---|']
for a,b in [('QueryPath','PathMLP'),('QueryPath','NoPathMLP'),('QueryPath','Onehot62GCN'),('QueryPath','Onehot62MLP'),('PathMLP','NoPathMLP')]:
 out.append('| '+nm[a]+' \u2212 '+nm[b]+' | '+' | '.join([ci(a,b,k,'global') for k in [1,4,8]]+[ci(a,b,4,'typed_RRF')])+' |')
out+=['','\u533a\u95f4\u6309105\u6765\u6e90\u7ec4\uff0c\u914d\u5bf9\u91cd\u91c7\u68372000\u6b21\u3002\u91cd\u590d\u63a2\u7d22\u65e2\u6709\u5916\u6298\u4e0d\u7b49\u4e8e\u72ec\u7acb\u672a\u89c1\u9a8c\u8bc1\u3002','## \u6d88\u878d\u6838\u67e5\uff081N\uff09',
 f'\u540c\u4e00\u7ec4QueryPath\u6700\u7ec8\u6743\u91cd\uff1a\u5b8c\u6574 {pct(abl("outer"))}\uff1b\u5173\u95ed\u6761\u4ef6\u5316\u95e8 {pct(abl("same_weight_no_query_gate"))}\uff1b\u5173\u95ed\u6574\u4e2a\u8def\u5f84 {pct(abl("same_weight_no_path"))}\u3002\u91cd\u65b0\u8bad\u7ec3\u7684PathMLP\u548cNoPathMLP\u89c1\u4e3b\u8868\u3002\u5173\u95ed\u540c\u6743\u95e8\u6216\u8def\u5f84\u65f6\u4e0d\u91cd\u65b0\u8c03\u6574\u53c2\u6570\uff0c\u56e0\u6b64\u4ec5\u7528\u6765\u8bca\u65ad\u6a21\u578b\u5b9e\u9645\u4f7f\u7528\u7a0b\u5ea6\u3002',
 '## 100+\u623f\u95f4\u6848\u4f8b\uff0839\u5f20\uff09','| \u6a21\u578b | 1N\u53ec\u56de | 4N\u53ec\u56de | 8N\u53ec\u56de | 4N-RRF\u53ec\u56de | 4N-RRF\u8282\u70b9\u8986\u76d6 |','|---|---:|---:|---:|---:|---:|']
for a in main:out.append('| '+nm[a]+' | '+' | '.join([pct(large(a,f'global_{k}N')) for k in [1,4,8]]+[pct(large(a,'typed_RRF_4N')),pct(large(a,'typed_RRF_4N','node_coverage'))])+' |')
out+=['','\u6240\u670945\u7ec4\u65b0\u6743\u91cd/NPZ\u901a\u8fc7\u6587\u4ef6\u6458\u8981\u4e0e\u539f\u5019\u9009\u6807\u7b7e\u987a\u5e8f\u6bd4\u5bf9\u3002\u539f62MLP/GCN\u5728\u4e94\u6298\u771f\u5b9e\u6848\u4f8b\u8bfb\u56de\u8bef\u5dee0\u3002\u9996\u6298\u7b2c30\u771f\u5b9e\u56fe\u65b0\u4e09\u6743\u91cd\u72ec\u7acb\u8bfb\u53d6\uff0c\u9884\u6d4b\u5b8c\u5168\u590d\u73b0\uff0c\u5220\u9664\u76ee\u6807\u771f\u5b9e\u6807\u7b7e\u4e0d\u5f71\u54cd\u8f93\u51fa\uff1b\u7aef\u70b9\u7f6e\u6362\u3001\u96f6\u8def\u5f84\u4e0e\u5339\u914d\u6a21\u578b\u521d\u59cb\u6743\u91cd\u7b49\u4ef7\u901a\u8fc7\u3002\u672a\u4fee\u6539\u539f\u6570\u636e\u3001\u8bba\u6587\u3001\u6b63\u5f0f\u540e\u7aef\uff0c\u672a\u8c03\u7528\u5916\u90e8\u4ed8\u8d39\u6a21\u578b\u3002']
q=s['comparisons']['QueryPath-PathMLP-global-1N'];b=s['comparisons']['QueryPath-Onehot62MLP-global-1N']
if q['micro_ci95'][0]>0 and b['micro_ci95'][0]>0: conclusion='\u672c\u6b21\u63a2\u7d22\u76841N\u4e2d\uff0c\u6e90\u6761\u4ef6\u8c03\u5236\u76f8\u5bf9\u4e8e\u540c\u8def\u5f84MLP\u4ee5\u53ca\u4e0a\u4e0062MLP\u5747\u53d6\u5f97\u914d\u5bf9\u533a\u95f4\u4e0d\u8de8\u96f6\u7684\u63d0\u5347\uff1b\u4f46\u9700\u72ec\u7acb\u672a\u89c1\u6765\u6e90\u9a8c\u8bc1\u624d\u80fd\u786e\u5b9a\u6cdb\u5316\uff0c\u4e0d\u80fd\u6cdb\u5316\u4e3a\u6240\u6709\u9884\u7b97\u6216\u5efa\u7b51\u8d28\u91cf\u63d0\u5347\u3002'
else:conclusion='\u672c\u6b21\u63a2\u7d22\u672a\u80fd\u8bc1\u660e\u6e90\u6761\u4ef6\u4f20\u64ad\u76f8\u5bf9\u76f8\u540c\u8def\u5f84\u7279\u5f81MLP\u548c\u539f62MLP\u5747\u6709\u7a33\u5b9a\u72ec\u7acb\u63d0\u5347\uff0c\u4e0d\u5b9c\u7528\u66f4\u590d\u6742\u6a21\u578b\u66ff\u6362\u73b0\u6709\u6a21\u578b\uff0c\u4e5f\u4e0d\u5e94\u518d\u6839\u636e\u73b0\u6709\u5916\u6298\u53cd\u590d\u8c03\u8d85\u53c2\u3002\u4e0b\u4e00\u6b65\u6700\u6709\u4ef7\u503c\u7684\u4fe1\u606f\u662f\u8bbe\u8ba1\u524d\u771f\u5b9e\u79d1\u5ba4/\u5171\u4eab\u670d\u52a1\u63a5\u53e3\u53ca\u7ec4\u7ec7\u610f\u56fe\uff0c\u800c\u975e\u4ece\u76ee\u6807\u6210\u54c1\u53cd\u5411\u8865\u5173\u7cfb\u3002'
out+=['','## \u7ed3\u8bba',conclusion]
(P/'Query-path-report.md').write_text('\n'.join(out),encoding='utf8')
im=Image.new('RGB',(1600,1120),'white');d=ImageDraw.Draw(im);f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n);black='#222222';gray='#777777';red='#AD4048';pale='#E6E6E6'
d.text((45,30),'\u6e90\u6761\u4ef6\u8def\u5f84\u4f20\u64ad\uff5c\u5b9e\u6d4b\u5bf9\u7167',font=f(45),fill=black);d.text((45,98),'110\u5f20\u5e73\u9762 \u00b7 5\u6765\u6e90\u6298 \u00d7 3\u79cd\u5b50 \u00b7 \u76f8\u540c\u5019\u9009\u6c60\u53ca\u65b0\u6a21\u578b\u5bb9\u91cf',font=f(25),fill=gray)
x=75;y=700;w=720;h=480
d.text((x,155),'\u5b8c\u6574\u5019\u9009\u53ec\u56de\u7387',font=f(31),fill=black)
for val in range(0,61,10):
 yy=y-val*h/60;d.line((x,yy,x+w,yy),fill=pale,width=2);d.text((x-9,yy),f'{val}%',font=f(18),anchor='rm',fill=gray)
for j,k in enumerate((1,4,8)):d.text((x+25+j*(w-50)/2,y+20),f'{k}N',font=f(24),anchor='mt',fill=black)
for a,c in zip(['Onehot62MLP','Onehot62GCN','NoPathMLP','PathMLP','QueryPath'],['#AAAAAA','#C8C8C8','#484848','#858585',red]):
 pts=[(x+25+j*(w-50)/2,y-v(a,f'global_{k}N')*100*h/60) for j,k in enumerate((1,4,8))]
 d.line(pts,fill=c,width=5)
 for xx,yy in pts:d.ellipse((xx-5,yy-5,xx+5,yy+5),fill=c)
for j,(a,c) in enumerate(zip(main,['#AAAAAA','#C8C8C8','#484848','#858585',red])):
 yy=780+j*50;d.line((x,yy+13,x+40,yy+13),fill=c,width=6);d.text((x+50,yy),nm[a]+' '+pct(v(a,'global_1N'))+' / '+pct(v(a,'global_8N')),font=f(24),fill=black)
x=900;d.text((x,155),'\u5148\u9a8c\u5173\u7cfb\u8def\u5f84\u8986\u76d6',font=f(31),fill=black)
for i,(a,label) in enumerate(zip(['room','specific_dept_role','zone_board','all'],['\u623f\u95f4','\u79d1\u5ba4/\u89d2\u8272','\u529f\u80fd\u533a/\u677f\u5757','\u5168\u90e8\u5173\u7cfb'])):
 yy=220+155*i;d.text((x,yy),label,font=f(24),fill=black)
 for j,(tag,c) in enumerate([('positive',red),('reviewed_negative',gray)]):
  r=reach(stats,a,tag);y0=yy+42+j*42;d.rectangle((x,y0,x+min(1,r)*530,y0+20),fill=c);d.text((x+min(1,r)*530+10,y0-3),pct(r),font=f(20),fill=black)
d.rectangle((x,866,x+28,887),fill=red);d.text((x+40,861),'\u786e\u8ba4\u76f4\u63a5\u901a\u884c',font=f(22),fill=black)
d.rectangle((x,910,x+28,931),fill=gray);d.text((x+40,905),'\u590d\u6838\u65e0\u76f4\u63a5\u901a\u884c',font=f(22),fill=black)
d.text((x,980),'\u6e90\u6761\u4ef6\u2212\u540c\u8def\u5f84MLP 1N',font=f(22),fill=gray);d.text((x,1017),ci('QueryPath','PathMLP',1,'global'),font=f(20),fill=black)
d.text((45,1080),'\u5b8c\u6574\u5019\u9009\u53ec\u56de\u4e0e\u5df2\u5224\u5b9a\u57df\u5206\u7c7b\u6307\u6807\u4e0d\u540c\uff1b\u533a\u95f4\u4e3a95%\u914d\u5bf9\u6765\u6e90\u7ec4\u91cd\u91c7\u6837\u3002',font=f(21),fill=gray)
im.save(P/'Query-path-results.png')
with zipfile.ZipFile(P/'Query-path-evidence.zip','w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for q in sorted(P.rglob('*')):
  if q.is_file() and q.suffix!='.zip' and '__pycache__' not in q.parts:z.write(q,str(q.relative_to(P)).replace('\\','/'))
print('\n'.join(out))
