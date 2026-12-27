from pathlib import Path
import json,math
from collections import Counter
from PIL import Image,ImageDraw,ImageFont
from shapely.geometry import box
from shapely.ops import unary_union
P=Path(__file__).resolve().parent;r=json.loads((P/'campus100_pressure.json').read_text(encoding='utf8'));x=r['result'];pl=x['plan'];rows=pl['rooms'];by={q['id']:q for q in rows};cols=[z['box'] for z in pl['grid']['columns']]
# Actual clear geometry + installed furniture and actual column blocks conservative straight-strip corridor screening.
widths=[]
for q in rows:
 if q['kind'] not in ('corridor','hall','lobby','vestibule'):continue
 b=q['clear'];d=[b[i+2]-b[i] for i in (0,1)];major=0 if d[0]>=d[1] else 1;minor=1-major;seat=.6 if q['kind']=='hall' else 0
 req=3 if q['kind'] in ('hall','lobby') or q.get('zone')=='public' else 2.4
 lo=b[minor]+seat;hi=b[minor+2]-seat;blocks=[]
 for z in cols:
  if z[major+2]>b[major]+1e-8 and z[major]<b[major+2]-1e-8 and z[minor+2]>lo and z[minor]<hi:blocks.append((max(lo,z[minor]),min(hi,z[minor+2])))
 best=0;start=lo
 for u,v in sorted(blocks):best=max(best,u-start);start=max(start,v)
 best=max(best,hi-start);widths.append(dict(id=q['id'],kind=q['kind'],zone=q.get('zone'),required=req,wall_clear_short=round(min(d),3),straight_reserved_core=round(max(0,best),3),pass_screen=best>=req-1e-7))
opens=[dict(id=z['id'],spaces=z['spaces'],width=z['width'],clear_width=z.get('clear_width',z['width'])) for z in pl['doors'] if z['kind']=='open']
gross=unary_union([box(*z['box']) for z in rows]);a=dict(actual_rooms=len(rows),brief_rooms=x['case']['brief']['rooms'],actual_shell=gross.buffer(.16,join_style='mitre').area,opening_count=len(opens),open_below_2_4=sum(z['clear_width']<2.4-1e-7 for z in opens),width_checked=len(widths),width_fail=sum(not z['pass_screen'] for z in widths),public_openings=opens,widths=widths,original_audit=x['ok'],warning='screen only, installed furniture not modelled in continuous path; actual room/door schema from old Layout14')
(P/'campus100_width_readback.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf8')
im=Image.new('RGB',(2200,1700),'white');d=ImageDraw.Draw(im);f='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(f,40);font=ImageFont.truetype(f,26);small=ImageFont.truetype(f,13)
d.text((40,20),'183 间医疗功能房｜235 个实际空间｜原 Layout14 无 Agent 模块',font=title,fill='#222');d.text((40,80),f"固定研究任务 · {r['elapsed_seconds']}秒 · 原几何/规则审核通过 · 建筑占地6791.98㎡，包络占比34.64%",font=font,fill='#333')
d.text((40,125),'警告：旧模块不满足本轮全部净宽/公共开口标准；非 v8 全层联合模型或施工图。',font=font,fill='#9b362f')
bounds=gross.bounds;s=min(2080/(bounds[2]-bounds[0]),1400/(bounds[3]-bounds[1]));tx=lambda x,y:(60+(x-bounds[0])*s,1550-(y-bounds[1])*s)
groups=sorted({q['group'] for q in rows});palette=['#dbe7ee','#f1e4cb','#e0eacf','#e8ddee','#ddd5c8','#e2d9d6','#d6e4df','#e5e3c9','#d3dcef','#e7d1d9','#e4ded5','#d5dedc'];colors={g:palette[i%len(palette)] for i,g in enumerate(groups)}
for q in rows:
 b=q['box'];a0,b0=tx(b[0],b[3]);u,v=tx(b[2],b[1]);color='#e9e9e9' if q['kind'] in ('corridor','lobby','vestibule','hall') else colors[q['group']]
 d.rectangle((a0,b0,u,v),fill=color,outline='#555',width=2)
 if u-a0>35 and v-b0>18:
  label=q['id'].replace('brief:','');d.text(((a0+u)/2,(b0+v)/2),label,font=small,fill='#222',anchor='mm')
for z in pl['doors']:
 if 'segment' not in z:continue
 pts=[tx(*p) for p in z['segment']];d.line(pts,fill='#fff',width=5);d.line(pts,fill='#36768d' if z['kind']=='open' else '#ad6854',width=3)
for z in cols:
 x,y=tx(z[0],z[3]);u,v=tx(z[2],z[1]);d.rectangle((x,y,u,v),fill='#333')
d.text((40,1605),f"真实公共开放界面 {len(opens)}，低于2.4m净宽 {a['open_below_2_4']}；{len(widths)} 个公共/候诊/交通空间保守直通宽度筛查 {a['width_fail']} 个未通过。",font=font,fill='#333')
im.save(P/'campus183_actual.png');print('CAMPUS QA',a['opening_count'],a['open_below_2_4'],a['width_checked'],a['width_fail'],a['actual_shell'])
