from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).parent/'pressure';font='C:/Windows/Fonts/msyh.ttc';f=lambda n:ImageFont.truetype(font,n)
doc=json.loads((P/'summary.json').read_text(encoding='utf8'));w=json.loads((P/'width_and_row_audit.json').read_text(encoding='utf8'))
rows=doc['rows'];names=['链 / seed43','链 / seed44新初值','链 / 冷启动','环 / seed43','环 / 冷启动','链 / F1+2㎡','24房新任务','柱修复 / 链43','柱修复 / 环冷44','柱修复 / 24房']
im=Image.new('RGB',(1650,1120),'white');d=ImageDraw.Draw(im)
d.text((40,20),'v5稳定性压力：冻结7项 + 独立柱体修复复测3项',font=f(38),fill='#25344b')
d.text((40,82),'每项CP上限30秒；未覆盖初稿失败，暖/冷启动条件一致',font=f(25),fill='#657386')
headers=[('场景',50),('实际验收',435),('占地㎡',700),('患者均路径m',900),('实际H1/H2柱截面m',1170)]
for t,x in headers:d.text((x,150),t,font=f(23),fill='#657386')
for j,r in enumerate(rows):
 y=200+j*75;ok=r['status']=='pass';q=r.get('quality',{});audit=w.get(r['id'],{}).get('centers',{})
 if j==7:d.line((40,y-19,1600,y-19),fill='#aeb8c3',width=2)
 d.text((50,y),names[j],font=f(27),fill='#25344b');d.text((435,y),'通过' if ok else '净面积拒绝',font=f(25),fill='#347861' if ok else '#b54a40')
 if ok:
  d.text((700,y),f'{q["footprint"]:.1f}',font=f(25),fill='#25344b');d.text((900,y),f'{q["patient"]:.2f}',font=f(25),fill='#25344b')
  d.text((1170,y),'/'.join(f'{audit[h]["minimum_largest_free_transverse_segment_m"]:.2f}' for h in ['H1','H2']),font=f(25),fill='#b54a40' if min(audit[h]['minimum_largest_free_transverse_segment_m'] for h in ['H1','H2'])<2.4 else '#25344b')
 else:d.text((700,y),'不发布失败布局',font=f(22),fill='#657386')
d.text((40,985),'原冻结4/7；面积修复复测3/3。零凹隙不等于空间质量、柱网通行或候诊净宽均合格。',font=f(25),fill='#25344b')
d.text((40,1030),'宽度为扣墙及柱的最大连续横截面诊断；未建模座位，非完整规范审查。',font=f(23),fill='#657386')
im.save(P/'pressure_summary.png')
# Three corrected actual geometries, same metric scale. Actual rooms and openings only.
rr=[json.loads((P/(id+'.json')).read_text(encoding='utf8')) for id in ['column_safe_chain_seed43','column_safe_ring_cold44','column_safe_new24_ring']]
pl=[r['study']['trials'][0]['plan'] for r in rr];spans=[(max(b[2] for b in p['boxes'].values())-min(b[0] for b in p['boxes'].values()),max(b[3] for b in p['boxes'].values())-min(b[1] for b in p['boxes'].values())) for p in pl];scale=min(620/max(v[0] for v in spans),710/max(v[1] for v in spans))
im=Image.new('RGB',(1980,1060),'white');d=ImageDraw.Draw(im);d.text((35,20),'柱体净面积修复：三个失败场景的真实复测方案',font=f(40),fill='#25344b')
d.text((35,80),'同30秒预算、真实面积与开口检查；仍有局部净宽风险',font=f(25),fill='#657386')
colors={'A':'#d9e7f3','B':'#f4dfc9','C':'#dcebd8','P':'#e7dfed'}
for j,(r,p) in enumerate(zip(rr,pl)):
 x=30+j*660;d.text((x,140),['链seed43','环冷启动seed44','24房不同任务'][j],font=f(29),fill='#25344b')
 x0=min(b[0] for b in p['boxes'].values());x1=max(b[2] for b in p['boxes'].values());y0=min(b[1] for b in p['boxes'].values());y1=max(b[3] for b in p['boxes'].values())
 left=x+(620-(x1-x0)*scale)/2;top=210+(680-(y1-y0)*scale)/2
 def xy(a,b):return left+(a-x0)*scale,top+(y1-b)*scale
 for k,b in p['boxes'].items():
  a,c=xy(b[0],b[3]),xy(b[2],b[1]);d.rectangle((a,c),fill=colors.get(p['groups'].get(k),'#b8d7d0'),outline='#344256',width=2);d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),k,font=f(15),fill='#25344b',anchor='mm')
 for e in p['doors']:
  xx,yy=xy(*e['point']);h=e['width']*scale/2;d.line([(xx,yy-h),(xx,yy+h)] if e['axis']==0 else [(xx-h,yy),(xx+h,yy)],fill='#ad6448',width=4)
 for a,b in p['columns']:
  xx,yy=xy(a,b);d.rectangle((xx-3,yy-3,xx+3,yy+3),fill='#25344b')
 q=r['readback']['check'];d.text((x,900),f'{len(r["task"]["rooms"])}房；占地{q["footprint"]:.1f}㎡；未分配凹隙0',font=f(21),fill='#25344b')
 aud=w[r['pressure']['id']]['centers'];d.text((x,940),f'H1/H2柱截面：{aud["H1"]["minimum_largest_free_transverse_segment_m"]:.2f}/{aud["H2"]["minimum_largest_free_transverse_segment_m"]:.2f}m',font=f(22),fill='#b54a40' if min(aud[h]['minimum_largest_free_transverse_segment_m'] for h in ['H1','H2'])<2.4 else '#25344b')
d.text((35,1010),'同尺度居中；橙线是实际开口，黑点是实际柱。图形连续性通过，不代表建筑流线或规范净宽均通过。',font=f(22),fill='#657386');im.save(P/'corrected_plans.png')

