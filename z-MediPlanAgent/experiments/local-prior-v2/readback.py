from run import *
from PIL import Image,ImageDraw,ImageFont
from shapely import box,union_all
import subprocess,statistics
FNT='C:/Windows/Fonts/msyh.ttc'
f=lambda n:ImageFont.truetype(FNT,n)
colors={'A':'#d8e7f1','B':'#f4dfc9','C':'#dcebd8','P':'#e7dfed'}
def plot(im,d,plan,p,org,rect,extent):
 x0,y0,x1,y1=extent;left,top,w,plot_h=rect;sc=min(w/(x1-x0),plot_h/(y1-y0)); bb=list(plan["boxes"].values()); x0=min(v[0] for v in bb);y0=min(v[1] for v in bb);pw=max(v[2] for v in bb)-x0;ph=max(v[3] for v in bb)-y0;left+=(w-pw*sc)/2;top-=(plot_h-ph*sc)/2
 def xy(x,y):return left+(x-x0)*sc,top+plot_h-(y-y0)*sc
 own={k:g['name'] for g in org['groups'] for hub in g['hubs'] for k in [hub['name'],*hub['rooms']]}
 for k,b in plan['boxes'].items():
  a,c=xy(b[0],b[3]),xy(b[2],b[1]);fill=colors.get(own.get(k),'#b8d7d0')
  d.rectangle((a,c),fill=fill,outline='#334155',width=2)
  sz=max(10,min(20,int((c[0]-a[0])/6)))
  label=p['rooms'].get(k,{}).get('name',plan['names'].get(k,k))
  if len(label)*sz>c[0]-a[0]-6:label=k
  d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),label,font=f(sz),fill='#25344b',anchor='mm')
 for door in plan['doors']:
  x,y=xy(*door['point']);a=door['axis'];h=door['width']*sc/2
  d.line([(x,y-h),(x,y+h)] if a==0 else [(x-h,y),(x+h,y)],fill='#b55e41',width=5)
 for px,py in plan['columns']:
  x,y=xy(px,py);d.rectangle((x-3,y-3,x+3,y+3),fill='#25344b')
def graph_panel(d,r,x,y):
 s=r['proposal']['structure'];g=r['readback']['public_graph'];nodes={'$hall':(x+150,y+30),'H1':(x+360,y+30),'H2':(x+550,y+30),'PUB':(x+40,y+115),'A0':(x+200,y+115),'B0':(x+355,y+115),'C0':(x+510,y+115)}
 for a,b in g['edges']:d.line((nodes[a],nodes[b]),fill='#687a90',width=4)
 for k in g['nodes']:
  px,py=nodes[k];d.ellipse((px-24,py-17,px+24,py+17),fill=colors.get(k[0],'#b8d7d0'),outline='#2b3d51',width=2);d.text((px,py),'FOY' if k=='$hall' else k,font=f(15),fill='#25344b',anchor='mm')
def summary_row(p,r):
 org=r['topology']['intent'];pl=r['study']['trials'][0]['plan'];q=measure(p,org,pl);paths,errs=journeys(p,org,pl);rep=link_report(org,pl);g=network(pl);e=enclosure(pl)
 assert q==r['readback']['check'] and not q['errors'] and not errs and rep==r['readback']['link_report']
 assert not any(rep[k] for k in ['missing','additional','forbidden','unapproved'])
 assert sorted([sorted(x) for x in g.edges])==r['readback']['public_graph']['edges']
 u=r['study']['trials'][0]['usage'];assert set(pl['boxes'])>=set(p['rooms'])
 return dict(geometry=q['plan_id'],net=q['net'],footprint=q['footprint'],traffic_ratio=q['traffic_ratio'],patient=u['journeys']['patient']['mean'],staff=u['journeys']['staff']['mean'],wait=u['journeys']['from_wait']['mean'],wait_max=u['journeys']['from_wait']['max'],routes=len(paths),entry_mismatches=[k for k,v in pl['entries'].items() if v.get('space')!=v.get('target')],warnings=u['warnings'],through_wait=r['readback']['movements']['through_wait'],roof_void=e['unassigned_m2'],axis_holes=e['axis_holes'],pitch=pl['pitch'],columns=len(pl['columns']),public_nodes=len(g),public_edges=len(g.edges),max_degree=max(dict(g.degree).values()),root_degree=g.degree('$hall'),cycles=len(nx.cycle_basis(g)),direct_wait=u['direct_wait'],door_count=len(pl['doors']))
allout={}
for name in ['caseA','caseB']:
 doc=read(P/(name+'_input.json'));p=doc['problem'];out={}
 files=[x for x in P.glob(name+'_*.json') if x.name!=name+'_input.json']
 for path in files:
  r=read(path)
  assert r['problem_sha']==fingerprint(p)
  out[path.stem]=summary_row(p,r) if 'readback' in r else {'errors':r.get('errors')}
 allout[name]=out
 rs=[read(P/f'{name}_{m}_1.json') for m in ['baseline','prior']]
 plans=[r['study']['trials'][0]['plan'] for r in rs]
 shapes=[union_all([box(*v) for v in pl['boxes'].values()]) for pl in plans]
 out['main_delta']=dict(footprint_symdiff=shapes[0].symmetric_difference(shapes[1]).area,rooms_moved=sum(plans[0]['boxes'][k]!=plans[1]['boxes'][k] for k in p['rooms']),same_access=plans[0]['access']==plans[1]['access'])
 im=Image.new('RGB',(1800,1220),'white');d=ImageDraw.Draw(im)
 d.text((35,20),f'{name}：{len(p["rooms"])}房医疗局部组团构思对照',font=f(40),fill='#25344b')
 d.text((35,75),'实际联合Layout输出；图谱改变了公共接入，非真实模型自主智能体',font=f(25),fill='#63748a')
 bs=[b for pl in plans for b in pl['boxes'].values()];extent=[0,0,max(max(b[2] for b in pl["boxes"].values())-min(b[0] for b in pl["boxes"].values()) for pl in plans),max(max(b[3] for b in pl["boxes"].values())-min(b[1] for b in pl["boxes"].values()) for pl in plans)]
 for j,(r,pl) in enumerate(zip(rs,plans)):
  m=['baseline','prior'][j];x=40+j*890;t=out[f'{name}_{m}_1']
  d.text((x,125),'无历史先验' if j==0 else '历史统计 + 分层Top-K',font=f(31),fill='#25344b')
  plot(im,d,pl,p,r['topology']['intent'],(x,185,850,680),extent)
  graph_panel(d,r,x+80,890)
  d.text((x,1035),f'患者均路径 {t["patient"]:.2f}m；占地 {t["footprint"]:.1f}㎡；公共图最大度 {t["max_degree"]}',font=f(24),fill='#25344b')
  d.text((x,1080),f'真实路径 {t["routes"]}/5；未分配空隙 {t["roof_void"]:.1f}㎡；开口 {t["door_count"]}',font=f(22),fill='#25344b')
 d.text((40,1165),'蓝=门诊；橙浅=医技；绿浅=护理治疗；紫=公共服务；深绿=共享骨架。橙线为实际开口。',font=f(24),fill='#63748a');im.save(P/f'{name}_comparison.png')
 # Pressure geometry: three distinct forms selected for baseline in fixed structural strata.
 if all('readback' in read(P/f'{name}_{s}_baseline.json') for s in ['star','chain','ring']):
  im=Image.new('RGB',(1800,760),'white');d=ImageDraw.Draw(im);d.text((35,15),f'{name}：独立公共骨架压力试验（无历史先验）',font=f(36),fill='#25344b')
  sr=[read(P/f'{name}_{s}_baseline.json') for s in ['star','chain','ring']];ps=[r['study']['trials'][0]['plan'] for r in sr];bs=[b for pl in ps for b in pl['boxes'].values()]
  extent=[0,0,max(max(b[2] for b in pl["boxes"].values())-min(b[0] for b in pl["boxes"].values()) for pl in ps),max(max(b[3] for b in pl["boxes"].values())-min(b[1] for b in pl["boxes"].values()) for pl in ps)]
  for j,(r,pl,s) in enumerate(zip(sr,ps,['根星形','根链形','环形'])):
   x=20+j*600;d.text((x,70),s,font=f(28),fill='#25344b');plot(im,d,pl,p,r['topology']['intent'],(x,135,560,530),extent);d.text((x,690),f'实际公共环路 {r["readback"]["public_graph"]["cycles"]}；图谱完整',font=f(22),fill='#25344b')
  im.save(P/f'{name}_stress.png')
write('readback_summary.json',allout)
print({n:{k:v for k,v in r.items() if k in [n+'_baseline_1',n+'_prior_1','main_delta']} for n,r in allout.items()},flush=True)



