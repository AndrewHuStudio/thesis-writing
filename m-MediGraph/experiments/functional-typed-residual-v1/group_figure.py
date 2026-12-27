from pathlib import Path
import json
from collections import Counter
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent
g=json.loads((P/'run01/fold0/graphs/09.json').read_text(encoding='utf8'))
nodes={n['id']:n for n in g['functional_group_nodes']};links=g['functional_group_links'];role={'arrival':'入口','public_traffic':'公共交通','waiting':'候诊','intake':'导诊挂号','clinical':'诊疗','care_support':'医疗辅助','staff_support':'医护','logistics':'后勤','pharmacy':'药事','other_service':'其他公共服务'}
f=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
im=Image.new('RGB',(1500,1000),'white');d=ImageDraw.Draw(im);black='#333333';gray='#777';red='#B23A3F'
d.text((43,28),'09号案例｜设计语义代理图',font=f(42),fill=black)
nr=len(g['rooms']);grouped=sum(len(n['members']) for n in nodes.values());d.text((43,87),f'{nr}个真实空间 · {grouped}个可归入语义候选组团 · {len(nodes)}个虚拟功能组团 · {len(links)}条组团意图连接',font=f(24),fill=gray)
# Show every edge-connected group node; non-linked groups counted separately.
active={e[x] for e in links for x in ['source','target']}
coords={}
# Deterministic arrangement per actual semantic group namespace + role; named department linked nodes left-to-right.
shared=[n for n in sorted(active) if nodes[n]['kind']=='shared']
dept=[n for n in sorted(active) if nodes[n]['kind']=='department']
zone=[n for n in sorted(active) if nodes[n]['kind']=='zone']
def arrange(ids,x,y0,dy):
 for j,n in enumerate(ids):coords[n]=(x,y0+j*dy)
arrange(shared,245,244,150);arrange(dept,745,205,105);arrange(zone,1250,220,136)
d.text((245,144),'共享公共',font=f(28),fill=black,anchor='mt')
d.text((745,144),'已明确名称的科室',font=f(28),fill=black,anchor='mt')
d.text((1250,144),'功能分区',font=f(28),fill=black,anchor='mt')
# Use lines behind rectangles; same-column arcs are bent outside boxes.
for e in links:
 a,b=coords[e['source']],coords[e['target']];color=red if e['relation']=='public_interface' else '#888888'
 if a[0]==b[0]:
  xx=a[0]+205;d.line([(a[0]+142,a[1]),(xx,a[1]),(xx,b[1]),(b[0]+142,b[1])],fill=color,width=3)
 else:d.line((a[0]+142,a[1],b[0]-142,b[1]),fill=color,width=3)
for n,(x,y) in coords.items():
 z=nodes[n];r=role[z['role']];label=z['semantic_domain'] if z['kind']!='shared' else '共享公共';d.rounded_rectangle((x-142,y-35,x+142,y+35),radius=8,fill='#F6F6F6',outline='#888',width=2)
 d.text((x,y-22),label,anchor='mt',font=f(22),fill=black);d.text((x,y+5),f'{r} · {len(z["members"])}空间',anchor='mt',font=f(19),fill=black)
non=[n for k,n in nodes.items() if k not in active];c=Counter(n['kind'] for n in non)
d.line((45,770,1450,770),fill='#D0D0D0',width=2);d.text((45,794),f'未接入组团意图连接：{len(non)}个虚拟组团（科室{c["department"]}、分区{c["zone"]}、共享{c["shared"]}）',font=f(24),fill=black)
maxg=max(nodes.values(),key=lambda x:len(x['members']));d.text((45,842),f'最大语义组团：{maxg["semantic_domain"]} / {role[maxg["role"]]} / {len(maxg["members"])}空间；{nr-grouped}空间尚无语义候选组团归属。',font=f(24),fill=black)
d.text((45,900),'实线仅为语义协作意图：红 = 公共组织，灰 = 业务协作；不是实际房门或室内通行路径。',font=f(22),fill=gray)
d.text((45,945),'以归档名称模拟设计前输入；不使用目标坐标、真实边或事后组团；未分组房间保留。',font=f(22),fill=gray)
im.save(P/'09号实际功能组团语义图.png')
print(nr,grouped,len(nodes),len(links),len(non),maxg['semantic_domain'],len(maxg['members']))


