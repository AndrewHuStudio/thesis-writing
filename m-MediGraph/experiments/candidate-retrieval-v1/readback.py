from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).parent; E=P.parent
doc=json.loads((P/'summary.json').read_text(encoding='utf8')); a=doc['summary'];rows=doc['rows']
assert len(rows)==15840 and len({(r['fold'],r['seed'],r['model'],r['strategy'],r['k'],r['sid']) for r in rows})==15840
assert len({r['source'] for r in rows})==105
# Readback, equal budgets and totals on every sample, label accounting and coverage.
ref={}
for r in rows:
 key=(r['fold'],r['seed'],r['sid'],r['k']);v=(r['budget'],r['rooms'],r['positive'])
 assert ref.setdefault(key,v)==v
 assert r['budget']==r['tp']+r['fp']+r['unknown'] and r['tp']<=r['positive'] and r['covered']<=r['rooms']
 assert sum(c['candidates'] for c in r['categories'])==r['budget']
 assert sum(c['positive'] for c in r['categories'])==r['positive']
 assert sum(c['tp'] for c in r['categories'])==r['tp']
 assert r['budget']==min(r['k']*r['rooms'],r['rooms']*(r['rooms']-1)//2)
# Source-level paired bootstrap for GCN typed vs global micro recall; seeds pooled before resampling.
boot={};rng=np.random.default_rng(20261225)
for k in [1,2,4,8]:
 ds={}
 for r in rows:
  if r['model']!='Residual GCN' or r['k']!=k or r['strategy'] not in ['global','typed_RRF']:continue
  z=ds.setdefault(r['source'],[0,0,0])
  if r['strategy']=='global':z[0]+=r['tp'];z[2]+=r['positive']
  else:z[1]+=r['tp']
 x=np.array(list(ds.values()));ii=rng.integers(len(x),size=(10000,len(x)));q=x[ii].sum(axis=1)
 delta=(q[:,1]-q[:,0])/q[:,2]
 boot[k]={'delta_micro':float((x[:,1].sum()-x[:,0].sum())/x[:,2].sum()),'95CI':np.quantile(delta,[.025,.975]).tolist()}
qa={'rows':len(rows),'same_budget_and_labels_all_rows':True,'source_groups':105,'independent_readback':'pass','paired_source_bootstrap_typed_minus_global':boot,'sha256':{name:hashlib.sha256((P/name).read_bytes()).hexdigest() for name in ['PROTOCOL.md','replay.py','summary.json']}}
(P/'readback.json').write_text(json.dumps(qa,indent=2),encoding='utf8');print(boot)
font='C:/Windows/Fonts/msyh.ttc';f=lambda n:ImageFont.truetype(font,n)
colors=['#8290a3','#3b927d','#4467aa','#bd7355'];sts=['global','balanced','RRF','typed_RRF']
im=Image.new('RGB',(1240,940),'white');d=ImageDraw.Draw(im)
d.text((40,20),'相同候选预算，比较召回和房间覆盖',font=f(38),fill='#25344b')
d.text((40,78),'固定残差GCN / 5外折 / 3种子；百分比',font=f(24),fill='#657386')
for j,k in enumerate(['1','4']):
 y=130+j*365
 d.text((40,y),k+'N 候选预算（N=房间数）',font=f(31),fill='#25344b')
 for l,(key,label) in enumerate([('micro','正边召回'),('node_coverage','房间覆盖'),('large_coverage','大图覆盖')]):
  x=300+l*300;d.text((x,y+48),label,font=f(25),fill='#25344b')
  for i,st in enumerate(sts):
   yy=y+100+i*51;v=a['Residual GCN'][st][k][key]*100
   if l==0:d.text((45,yy),st,font=f(25),fill=colors[i])
   width=int(v*2.0);d.rectangle((x,yy+4,x+width,yy+34),fill=colors[i]);d.text((x+width+6,yy),f'{v:.1f}',font=f(23),fill='#25344b')
d.text((40,870),'提高覆盖 ≠ 提高直接连通精度。候选不作为硬门洞。',font=f(26),fill='#657386');im.save(P/'coverage.png')
# Add room index legends to actual candidate drawings; retain no coordinates.
for sid in ['63','103']:
 graph=json.loads((E/'design-hierarchical-prior-v1/output-v2/fold0/test'/f'{sid}.json').read_text(encoding='utf8'))
 with np.load(E/'typed-propagation-v1/run01/fold0/typed_residual_fixed_20261207.npz',allow_pickle=False) as arr:ids=arr[sid+'_ids'].tolist()
 old=Image.open(P/f'example_{sid}.png');out=Image.new('RGB',(1500,1000),'white');out.paste(old,(0,0));d=ImageDraw.Draw(out)
 d.text((35,650),'房间编号与原任务名称（布局位置为圆周示意）',font=f(26),fill='#25344b')
 for i,id in enumerate(ids):
  name=graph['rooms'][id]['name'];x=35+(i//10)*365;y=700+(i%10)*27
  d.text((x,y),f'{i+1:02d} {id} {name[:16]}',font=f(17),fill='#25344b')
 out.save(P/f'example_{sid}_legend.png')

