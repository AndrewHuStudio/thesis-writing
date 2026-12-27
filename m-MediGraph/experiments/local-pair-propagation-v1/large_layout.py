"""Same actual legacy Layout14 module/budget on each large center contract; not v11 full joint proof."""
from pathlib import Path
import sys,json,copy,time,importlib,math
from collections import Counter
from unittest.mock import patch
from shapely import box,union_all
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;Z=P.parents[2]/'z-MediPlanAgent';sys.path.insert(0,str(Z))
from tools.layout14.framework import prepare
from tools.layout_geometry.audit import fingerprint
G=importlib.import_module('tools.layout14.generate')
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def audit(r,cap):
 pl=r['plan'];rows=pl['rooms'];cols=[z['box'] for z in pl['grid']['columns']];widths=[]
 for q in rows:
  if q['kind'] not in ('corridor','hall','lobby','vestibule'):continue
  b=q['clear'];d=[b[i+2]-b[i] for i in (0,1)];major=0 if d[0]>=d[1] else 1;minor=1-major;seat=.6 if q['kind']=='hall' else 0
  req=3 if q['kind'] in ('hall','lobby') or q.get('zone')=='public' else 2.4;lo=b[minor]+seat;hi=b[minor+2]-seat;blocks=[]
  for z in cols:
   if z[major+2]>b[major]+1e-8 and z[major]<b[major+2]-1e-8 and z[minor+2]>lo and z[minor]<hi:blocks.append((max(lo,z[minor]),min(hi,z[minor+2])))
  best=0;start=lo
  for u,v in sorted(blocks):best=max(best,u-start);start=max(start,v)
  best=max(best,hi-start);widths.append(dict(id=q['id'],kind=q['kind'],zone=q.get('zone'),required=req,wall_clear_short=round(min(d),3),straight_reserved_core=round(max(0,best),3),pass_screen=best>=req-1e-7))
 opens=[dict(id=z['id'],spaces=z['spaces'],width=z['width'],clear_width=z.get('clear_width',z['width'])) for z in pl['doors'] if z['kind']=='open'];gross=union_all([box(*z['box']) for z in rows]);shell=gross.buffer(.16,join_style='mitre').area
 metrics=r['report']['metrics'];q=r['check']['metrics'];actual_centres=pl.get('centres',[])
 return dict(actual_spaces=len(rows),brief_rooms=r['case']['brief']['rooms'],estimated_shell=shell,gross_union=gross.area,bbox_occupancy=gross.area/gross.envelope.area,area_cap=cap,within_cap=shell<=cap,opening_count=len(opens),open_below_2_4=sum(z['clear_width']<2.4-1e-7 for z in opens),width_checked=len(widths),width_fail=sum(not z['pass_screen'] for z in widths),public_openings=opens,widths=widths,original_audit=r['ok'],original_issues=r['issues'],actual_centres=actual_centres,metrics=metrics,check_metrics=q,columns=len(cols),doors=len(pl['doors']),strict_screen=bool(r['ok'] and shell<=cap and all(z['clear_width']>=2.4-1e-7 for z in opens) and all(z['pass_screen'] for z in widths)),warning='Legacy 183 module original audit and independent 2.4/3.0m straight-strip screen, not v11 whole-floor strict structure/partition or construction compliance.')
def draw(r,a,name,path):
 pl=r['plan'];rows=pl['rooms'];cols=[z['box'] for z in pl['grid']['columns']];gross=union_all([box(*z['box']) for z in rows]);bounds=gross.bounds
 im=Image.new('RGB',(1900,1450),'white');d=ImageDraw.Draw(im);f=lambda s:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',s)
 d.text((30,20),name+'｜183非候诊房＋10候诊空间的大任务',font=f(34),fill='#26344b')
 d.text((30,65),f"实际{a['actual_spaces']}总空间，建面包络{a['estimated_shell']:.1f}㎡，原审查 {'通过' if a['original_audit'] else '未通过'}",font=f(24),fill='#414b55')
 d.text((30,103),f"严格额外筛查：{a['open_below_2_4']}处开口<2.4m；{a['width_fail']}处净通道不足；非正式交付",font=f(23),fill='#a13030')
 s=min(1780/(bounds[2]-bounds[0]),1170/(bounds[3]-bounds[1]));tx=lambda x,y:(60+(x-bounds[0])*s,1370-(y-bounds[1])*s)
 groups=sorted({q['group'] for q in rows});palette=['#dbe7ee','#f1e4cb','#e0eacf','#e8ddee','#ddd5c8','#e2d9d6','#d6e4df','#e5e3c9','#d3dcef','#e7d1d9','#e4ded5','#d5dedc'];colors={g:palette[i%len(palette)] for i,g in enumerate(groups)}
 for q in rows:
  b=q['box'];x,y=tx(b[0],b[3]);u,v=tx(b[2],b[1]);color='#e9e9e9' if q['kind'] in ('corridor','lobby','vestibule','hall') else colors[q['group']];d.rectangle((x,y,u,v),fill=color,outline='#555',width=2)
  if u-x>35 and v-y>18:d.text(((x+u)/2,(y+v)/2),q['id'].replace('brief:',''),font=f(13),fill='#222',anchor='mm')
 for z in pl['doors']:
  if 'segment' in z:
   pts=[tx(*v) for v in z['segment']];d.line(pts,fill='#fff',width=5);d.line(pts,fill='#36768d' if z['kind']=='open' else '#ad6854',width=3)
 for z in cols:
  x,y=tx(z[0],z[3]);u,v=tx(z[2],z[1]);d.rectangle((x,y,u,v),fill='#333')
 d.text((35,1400),'实际生成坐标/开口/结构柱；各组同旧模块，未调用LLM，不冒称v11全层联立。',font=f(22),fill='#555');im.save(path)
def run(name):
 data=read(P/'large_task.json');pred=read(P/'large_inference.json');raw=data['request'];contract=pred['decisions'][name];orig=G.prepare;oldcert=G.certify
 cap=round(data['brief']['target_gross']*1.15,2);attempts=[]
 def adapted(req,*,central=False):
  case=orig(req,central=central);assert case['brief']['rooms']==183 and case['required']==data['required'] and case['departments']==data['departments']
  assert [{k:r[k] for k in ('key','group','kind','name','count','minimum_seats')} for r in case['schedule']]==data['schedule']
  case['centres']=copy.deepcopy(contract['centres']);return case
 def certify(c,rows):
  geom=union_all([box(*r['box']) for r in rows]);shell=geom.buffer(.16,join_style='mitre').area;attempts.append(dict(actual_rows=len(rows),shell=shell,within_cap=shell<=cap))
  if shell>cap:raise ValueError('research area budget exceeded during candidate generation')
  return oldcert(c,rows)
 start=time.monotonic()
 with patch.object(G,'prepare',adapted),patch.object(G,'certify',certify):r=G.generate(raw,'forum','joint',True,False)
 out=dict(name=name,scope='same actual legacy Layout14 module on same Campus program, only centre allocation differs; no external LLM, no claim of strict v11 solved',contract=contract['centres'],cap=cap,attempts=attempts,result=r,seconds=round(time.monotonic()-start,2))
 if r.get('plan'):
  out['audit']=audit(r,cap);assert out['audit']['actual_centres']==contract['centres'];draw(r,out['audit'],name,P/f'large_{name}.png')
 write(P/f'large_{name}.json',out);print('LAYOUT',name,out['seconds'],r.get('ok'),out.get('audit',{}).get('actual_spaces'),out.get('audit',{}).get('open_below_2_4'),out.get('audit',{}).get('width_fail'),flush=True)
if __name__=='__main__':run(sys.argv[1])
