"""Summarize six actual large layouts and generate concise visual comparisons."""
from pathlib import Path
import json,hashlib,math
from PIL import Image,ImageDraw,ImageFont
from shapely import box,union_all
P=Path(__file__).resolve().parent;read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'));write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
h=lambda x:hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
data=read(P/'large_inference.json');models=['baseline','Frequency','MLP','ResidualGCN','LocalMLP','LocalGCN'];rows={}
for m in models:
 r=read(P/f'large_{m}.json');a=r['audit'];pl=r['result']['plan'];rooms=pl['rooms']
 centres={g:[sum((x['box'][0]+x['box'][2])/2 for x in rooms if x['group']==g)/sum(x['group']==g for x in rooms),sum((x['box'][1]+x['box'][3])/2 for x in rooms if x['group']==g)/sum(x['group']==g for x in rooms)] for g in {x['group'] for x in rooms}}
 rows[m]=dict(actual_spaces=a['actual_spaces'],estimated_shell=a['estimated_shell'],bbox_occupancy=a['bbox_occupancy'],original_audit=a['original_audit'],strict_screen=a['strict_screen'],open_below_2_4=a['open_below_2_4'],width_fail=a['width_fail'],failed_width=[z for z in a['widths'] if not z['pass_screen']],metrics=a['metrics'],geometry_unlabelled_sha=h(sorted(x['box'] for x in rooms)),geometry_labelled_sha=h(sorted([x['id'],x['box']] for x in rooms)),group_centroids=centres,centres=r['contract'],actual_seconds=r['seconds'],candidate_frames=len(r['result']['trials']))
for m in models:
 r=rows[m];b=rows['baseline'];delta=[math.dist(v,b['group_centroids'][g]) for g,v in r['group_centroids'].items() if g in b['group_centroids'] and g in {z for x in r['centres'] for z in x['groups']}];r['department_displacement_mean']=sum(delta)/len(delta);r['department_displacement_max']=max(delta)
assert len({r['geometry_unlabelled_sha'] for r in rows.values()})==1
write(P/'large_summary.json',rows)
# schematic actual center allocation; explicit distinct from generated floor plan.
f=lambda s:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',s)
im=Image.new('RGB',(1500,1500),'white');d=ImageDraw.Draw(im);d.text((25,12),'183房大型任务｜实际候选改变公共中心分配',font=f(37),fill='#26344a');d.text((25,65),'193 H空间｜772统一候选｜10科室、32/24/24诊量｜专属入口不变',font=f(24),fill='#626c76')
for i,m in enumerate(models):
 x=28;y=115+i*220;dec=data['decisions'][m];info=data['models'].get(m)
 d.text((x,y),m,font=f(28),fill='#26344a');lab='无先验' if not info else f"覆盖{info['covered']}/193，最大候选度{info['max_degree']}，软支撑{dec['soft_support']}"
 d.text((x+300,y+4),lab,font=f(23),fill='#626c76')
 for k,z in enumerate(dec['centres']):
  xx=x+k*480;d.rounded_rectangle((xx,y+45,xx+458,y+174),radius=12,fill=['#dcecf0','#e9e2d2','#dce8d8'][k],outline='#aaa')
  d.text((xx+12,y+52),f"{z['id']}｜{z['load']}诊量",font=f(22),fill='#33434b');d.text((xx+12,y+90),'、'.join(z['groups']),font=f(23),fill='#26344a')
 d.text((x,y+182),f"同旧模块真实建筑未标注几何一致；科室中心平均移动{rows[m]['department_displacement_mean']:.1f}m；严格净宽未通过",font=f(20),fill='#8f4138')
im.save(P/'large_centres.png')
a=Image.open(P/'large_baseline.png').convert('RGB');b=Image.open(P/'large_LocalGCN.png').convert('RGB');out=Image.new('RGB',(3800,1450),'white');out.paste(a,(0,0));out.paste(b,(1900,0));out.save(P/'large_geometry_comparison.png')
for m,r in rows.items():print(m,r['department_displacement_mean'],r['department_displacement_max'],r['geometry_unlabelled_sha'][:10],r['geometry_labelled_sha'][:10],flush=True)
