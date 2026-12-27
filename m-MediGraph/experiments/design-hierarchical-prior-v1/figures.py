from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from collections import Counter
import json
P=Path(__file__).resolve().parent
V1=json.load(open(P/'output-v1-final'/'summary.json',encoding='utf8'))
V2=json.load(open(P/'output-v2'/'summary.json',encoding='utf8'))
DATA=P.parents[1]/'datasets'/'manifest.json'
projects={r['sample_id']:r['project'] for r in json.load(open(DATA,encoding='utf8'))['samples']}
font='C:/Windows/Fonts/msyh.ttc'
def f(n):return ImageFont.truetype(font,n)
def trunc(s,n):return s if len(s)<=n else s[:n-1]+'…'
colors={'legacy_local':'#8D97A8','legacy_business':'#8992B1','legacy_circulation':'#7896B2','clinical_workflow':'#B86353','circulation':'#4684AD','staff_support':'#8A77B3','logistics':'#5B8D77','public_service':'#D3A04F'}
tags={'legacy_local':'原局部规则','legacy_business':'业务规则','legacy_circulation':'交通规则','clinical_workflow':'诊疗协作','circulation':'交通意图','staff_support':'医护服务','logistics':'后勤支持','public_service':'公共服务'}
zone_labels={'Z01':'公共服务与候诊','Z02':'门诊诊察','Z03':'检查检验医技','Z04':'治疗处置康复','Z05':'药事服务','Z06':'急诊急救','Z07':'感染门诊','Z08':'健康管理','Z09':'住院服务','Z10':'手术介入','Z11':'医护办公教学','Z12':'医疗后勤','Z13':'设备运行','Z14':'交通与出入'}
def make(sid):
 k=next(k for k,x in V2['folds'].items() if sid in x['test'])
 g=json.load(open(P/'output-v2'/f'fold{k}'/'test'/f'{sid}.json',encoding='utf8')); r=V2['folds'][k]['test'][sid]
 a=V1['all_plans'][sid];old=a['old']['edges'];v1=a['new']['edges']
 im=Image.new('RGB',(1700,1300),'white');d=ImageDraw.Draw(im)
 d.text((64,35),f'{sid}  {trunc(projects[sid],33)}',font=f(40),fill='#26374D')
 d.text((64,100),'设计时分层先验 v2（外折产物；候选语义，未确认真实科室或通行）',font=f(25),fill='#687587')
 # Top row metrics
 for j,(label,value) in enumerate([('真实室内节点',str(r['nodes'])),('房间语义边 原→v1→v2',f'{old} → {v1} → {r["edges"]}'),('实际房间有边',f'{r["active"]}/{r["nodes"]}'),('参与虚拟层级',f'{r["virtual_room_covered"]}/{r["nodes"]}')]):
  x=65+j*405;d.rounded_rectangle((x,158,x+390,279),radius=16,fill='#EEF3F8');d.text((x+16,173),label,font=f(22),fill='#617286');d.text((x+16,211),value,font=f(37),fill='#26374D')
 # Hierarchy: three boards and occupied zones, count actual nodes
 board_groups=[list(range(1,6)),list(range(6,11)),list(range(11,15))]
 counts=Counter(r['functional_zone'] for r in g['rooms'].values())
 for j,ns in enumerate(board_groups):
  x=66+j*540;y=323
  d.rounded_rectangle((x,y,x+520,y+50),radius=10,fill='#DCE5EF');d.text((x+14,y+8),['B01 普通门诊核心','B02 独立医疗业务','B03 共享与运行保障'][j],font=f(26),fill='#26374D')
  for i,num in enumerate(ns):
   z=f'Z{num:02}';yy=y+65+i*42
   d.text((x+15,yy),f'{z}  {zone_labels[z]}',font=f(23),fill='#32465D')
   d.text((x+430,yy),str(counts.get(z,0)),font=f(23),fill='#32465D')
 d.text((64,617),f'功能分区仍未知：{r["zone_unknown"]}    未验证新增候选边：{r["withheld"]}    （所有数量均为此例实产统计）',font=f(24),fill='#6D7883')
 d.line((64,674,1635,674),fill='#D9E1E9',width=2)
 dep=Counter(x['department_literal'] for x in g['rooms'].values() if x['department_literal'])
 d.text((64,694),'显式名称业务意图（不等于真实空间组团）',font=f(26),fill='#26374D')
 d.text((64,737),'、'.join(f'{k}×{n}' for k,n in dep.most_common(6)) if dep else '无明确专科名称证据；保留未知',font=f(23),fill='#59697B')
 d.text((64,790),'房间层候选语义边示例（真实房间ID；非门洞）',font=f(27),fill='#26374D')
 es=sorted(g['room_edges'],key=lambda e:(not any('legacy' not in x['type'] for x in e['relations']),e['source'],e['target']))[:8]
 if not es:d.text((75,890),'本例无足够证据生成可信房间关系边，保持空图。',font=f(31),fill='#B86353')
 for i,e in enumerate(es):
  y=840+i*48;a1=g['rooms'][e['source']];b=g['rooms'][e['target']];rel=next((r for r in e['relations'] if not r['type'].startswith('legacy')),e['relations'][0]);col=colors.get(rel['type'],'#8894A1')
  d.rounded_rectangle((65,y,590,y+40),radius=8,fill='#F0F3F6');d.rounded_rectangle((1107,y,1630,y+40),radius=8,fill='#F0F3F6')
  d.text((78,y+5),f'{e["source"]}  {trunc(a1["name"],18)}',font=f(22),fill='#26374D');d.text((1118,y+5),f'{e["target"]}  {trunc(b["name"],18)}',font=f(22),fill='#26374D')
  d.line((590,y+20,1107,y+20),fill=col,width=4);d.rounded_rectangle((730,y-1,967,y+41),radius=9,fill='white',outline=col,width=2)
  d.text((743,y+4),tags.get(rel['type'],rel['type'])+' / '+('中' if rel.get('confidence')=='medium' else '低' if rel.get('confidence')=='low' else '原'),font=f(22),fill=col)
 d.text((64,1240),'注：示例只展示最多8条房间语义边；虚拟层级/业务意图不计为房间直接关系。',font=f(22),fill='#67768A')
 im.save(P/'figures'/f'{sid}_hierarchical_prior.png')
(P/'figures').mkdir(exist_ok=True)
for i in ('09','07','103','60'):make(i)


