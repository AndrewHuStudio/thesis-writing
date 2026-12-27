import pathlib,json,sys,math,statistics,collections
from PIL import Image,ImageDraw,ImageFont
from shapely.geometry import Polygon,box
P=pathlib.Path(__file__).resolve().parent;Z=P.parents[1];V=P.parent/'local-prior-v11'
read=lambda f:json.loads(f.read_text(encoding='utf-8-sig'))
A=read(P/'audit46.json');L=read(P/'audit_local.json');d0=read(V/'phase1_seed43/contract.json')['compiled'];G=d0['graph']['nodes']
old=read(Z/'workspace/acceptance/06-1223/medium/input.json')['project'];site=Polygon(old['layout_site']['buildable_areas'][0]['polygon']['exterior']);bounds=site.bounds
font=lambda n:ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',n)
colors=['#d9e7eb','#e7e1cc','#dce9d3','#e9ddec','#decfc6','#d3e1dc','#d6ddf0','#e9d6d9','#e3dfd0','#d9e1d3'];pal={k:colors[i%len(colors)] for i,k in enumerate(sorted({z['group'] for z in G.values()}))}
def full(d,x0,y0,w,h,r,title):
 p=r['plan'];e=r['enclosure'];m=r['metrics'];d.text((x0+22,y0+6),title,font=font(30),fill='#333')
 d.text((x0+22,y0+49),f"46房/60空间 | 建面{e['shell_m2']:.2f}㎡ | 非设计凹隙{e['unassigned_m2']:.2f}㎡",font=font(22),fill='#444')
 d.text((x0+22,y0+81),f"研究级严格{'通过' if r['strict'] else '未通过'} | 长宽偏差{m['mean_aspect_log_error']:.3f} | 任务面积偏差{m['mean_programme_area_error_m2']:.2f}㎡",font=font(20),fill='#286749' if r['strict'] else '#a13030')
 s=min((w-60)/(bounds[2]-bounds[0]),(h-150)/(bounds[3]-bounds[1]));tx=lambda x,y:(x0+30+(x-bounds[0])*s,y0+h-22-(y-bounds[1])*s)
 d.line([tx(*v) for v in site.exterior.coords],fill='#777',width=2)
 for k,b in p['boxes'].items():
  a,z=tx(b[0],b[3]);u,v=tx(b[2],b[1]);n=G[k];color='#b9d8e3' if n['group']=='public' else '#dedede' if n.get('transit') else pal[n['group']];d.rectangle((a,z,u,v),fill=color,outline='#666',width=2)
  if u-a>24 and v-z>15:d.text(((a+u)/2,(z+v)/2),k,font=font(14),anchor='mm',fill='#222')
 for x,y in p['columns']:
  a,b=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a,b,u,v),fill='#333')
 for z in p['doors']:
  x,y=z['point'];ww=z['width']/2;pts=[tx(x,y-ww),tx(x,y+ww)] if z['axis']==0 else [tx(x-ww,y),tx(x+ww,y)];d.line(pts,fill='#fff',width=4);d.line(pts,fill='#407d95' if z['kind']=='open' else '#ad6354',width=2)
 for z in e['voids']:
  pt=[tx(*v) for v in z['outline']];d.line(pt+[pt[0]],fill='#c42f2f',width=3)
im=Image.new('RGB',(2400,1200),'white');d=ImageDraw.Draw(im);d.text((25,15),'同46房任务｜无几何先验与历史相对几何软先验',font=font(42),fill='#222')
for i,arm in enumerate(('baseline','history')):
 r=A[f'{arm}_50']['summary']['representative_data'];full(d,i*1200,75,1200,1050,r,'无历史几何（seed50）' if arm=='baseline' else '历史几何软偏好（seed50）')
d.text((30,1140),'固定任务/拓扑/柱网/面积边界/安全净宽；已生成研究方案继续联合求解，非实际成品坐标输入；此图不是施工图。',font=font(24),fill='#555');im.save(P/'layout46_comparison.png')
# local actual shapes for 3 paired domains with fixed seed, no generated image approximation.
im=Image.new('RGB',(1800,1900),'white');d=ImageDraw.Draw(im);d.text((30,15),'3种真实局部空间任务｜同结构与同尺寸域，历史几何改变实际房间宽深',font=font(36),fill='#333')
nm={'hall':'候诊','consultation':'诊室','triage':'分诊','examination':'检查','p1':'分配廊','treatment':'治疗','toilet':'卫生间','staff':'后勤廊','waste_handling':'污物','staff_support':'医护','sterile_supply':'消毒','office':'办公','storage':'库房'}
for row,kind in enumerate(('A','B','S')):
 for col,arm in enumerate(('baseline','history')):
  x=col*900+25;y=75+row*595;r=L[f'local_{arm}_{kind}_71'];b=r['geometry'];h,w=r['domain'][1],r['domain'][0];s=min(800/w,450/h)
  d.text((x,y),f"{kind}｜{'无历史' if arm=='baseline' else '历史几何'}　{'通过' if r['strict_local'] else '未过'}",font=font(27),fill='#333')
  d.text((x,y+35),f"长宽偏差{r['metrics']['mean_aspect_log_error']:.3f} | 净带{r['net_width']:.2f}m | 域面积{w*h:.2f}㎡",font=font(22),fill='#555')
  o=(x+5,y+535);tx=lambda a,b:(o[0]+a*s,o[1]-b*s)
  for k,z in b.items():
   a,t=tx(z[0],z[3]);u,v=tx(z[2],z[1]);d.rectangle((a,t,u,v),fill='#d4e2e5' if k in ('hall:1','p1','staff') else '#e6e3db',outline='#666',width=2);n=k.split(':');label=nm.get(n[0],n[0])+(n[1] if len(n)>1 and n[0]=='consultation' else '')
   d.text(((a+u)/2,(t+v)/2),label,font=font(22),fill='#333',anchor='mm')
  for c in r['columns']:
   a,t=tx(c[0]-.18,c[1]+.18);u,v=tx(c[0]+.18,c[1]-.18);d.rectangle((a,t,u,v),fill='#333')
  for c in r['physical_doors']:
   a,b=c['point'];ww=.55;pts=[tx(a,b-ww),tx(a,b+ww)] if c['axis']==0 else [tx(a-ww,b),tx(a+ww,b)];d.line(pts,fill='#fff',width=5);d.line(pts,fill='#ad6354',width=3)
d.text((25,1850),'实际子域求解图；黑方为参考柱点，灰蓝为内部共享空间。并非全建筑或规范施工验收。',font=font(23),fill='#555');im.save(P/'local_geometry_comparison.png')
# Summary independent of visualization.
out={}
for arm in ('baseline','history'):
 rows=[r for key,x in A.items() if key.startswith(arm) for r in x['rows'] if 'metrics' in r]
 rr=[r for r in rows if r['strict']]
 opts=[v for k,v in L.items() if k.startswith('local_'+arm)]
 dct=dict(main_raw=len(rows),main_strict=len(rr),main_unique_bare=len(set(r['geometry_key'] for r in rows)),main_strict_unique=len(set(r['geometry_key'] for r in rr)),mean_gap=statistics.mean(r['enclosure']['unassigned_m2'] for r in rows),mean_shell=statistics.mean(r['enclosure']['shell_m2'] for r in rows),main_wall_seconds=sum(x['summary']['seconds'] for k,x in A.items() if k.startswith(arm)),local_trials=len(opts),local_pass=sum(r['strict_local'] for r in opts),local_unique_bare=len(set(r['bare_geometry'] for r in opts)),local_seconds=sum(r['seconds'] for r in opts))
 for k in ('mean_aspect_log_error','mean_relative_area_log_error','mean_programme_area_error_m2','occupied_bbox_ratio'):
  dct[k+'_all']=statistics.mean(r['metrics'][k] for r in rows);dct[k+'_strict']=statistics.mean(r['metrics'][k] for r in rr);dct[k+'_local']=statistics.mean(r['metrics'][k] for r in opts)
 out[arm]=dct
out['pairs']=[dict(kind=k,seed=s,same_unlabeled_geometry=L[f'local_baseline_{k}_{s}']['bare_geometry']==L[f'local_history_{k}_{s}']['bare_geometry']) for k in ('A','B','S') for s in (71,72)]
(P/'summary.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(out,ensure_ascii=False),flush=True)
