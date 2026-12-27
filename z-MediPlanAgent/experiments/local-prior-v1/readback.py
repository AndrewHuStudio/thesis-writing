import json,sys,statistics
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure,fingerprint
from layout_engine.journeys import journeys
from layout_engine.boundaries import enclosure
from tools.medigraph import score_instances,TAXONOMY_PATH
from shapely import box,union_all
read=lambda p:json.loads(p.read_text(encoding='utf8'))
font='C:/Windows/Fonts/msyh.ttc';f=lambda n:ImageFont.truetype(font,n)
def draw(name,rows):
 im=Image.new('RGB',(1550,1050),'white');d=ImageDraw.Draw(im)
 title={'consultation':'门诊诊察组团','diagnostic':'医技检查检验','nursing':'护理治疗组团'}[name]
 d.text((40,20),title+'：同任务书局部生成对照',font=f(38),fill='#24344b')
 d.text((40,80),'真实Layout输出 / 纯离线规则应答 / 先验仅更改组内排序',font=f(24),fill='#657386')
 allboxes=[v for r in rows.values() for v in r['study']['trials'][0]['plan']['boxes'].values()]
 x0=min(v[0] for v in allboxes);x1=max(v[2] for v in allboxes);y0=min(v[1] for v in allboxes);y1=max(v[3] for v in allboxes)
 scale=min(690/(x1-x0),595/(y1-y0))
 for j,(mode,r) in enumerate(rows.items()):
  pl=r['study']['trials'][0]['plan'];offset=40+j*760
  def xy(x,y):return(offset+(x-x0)*scale,820-(y-y0)*scale)
  d.text((offset,150),'基线：原清单顺序' if mode=='baseline' else '历史先验 + 分层Top-K',font=f(30),fill='#24344b')
  for k,b in pl['boxes'].items():
   a,c=xy(b[0],b[3]),xy(b[2],b[1]);room=r['problem']['rooms'].get(k,{})
   fill='#d8e7e5' if pl['kinds'][k]=='public' else '#edf0f4'
   d.rectangle((a,c),fill=fill,outline='#334155',width=3)
   txt=room.get('name',pl['names'].get(k,k));d.text(((a[0]+c[0])/2,(a[1]+c[1])/2),txt,font=f(19),fill='#24344b',anchor='mm')
  for door in pl['doors']:
   x,y=door['point'];a=xy(x,y);axis=door['axis'];h=door['width']*scale/2
   d.line([(a[0],a[1]-h),(a[0],a[1]+h)] if axis==0 else [(a[0]-h,a[1]),(a[0]+h,a[1])],fill='#bd7355',width=6)
  for x,y in pl['columns']:
   a=xy(x,y);d.rectangle((a[0]-4,a[1]-4,a[0]+4,a[1]+4),fill='#34445b')
  v=r['readback'];d.text((offset,850),f"净面积 {v['net']:.1f}㎡  交通比例 {v['traffic_ratio']*100:.1f}%  路径 {v['reachable']}/{len(r['problem']['trips'])}",font=f(22),fill='#24344b')
  d.text((offset,890),f"实际开口 {len(pl['doors'])}  几何检查：{'通过' if not v['errors'] else '失败'}",font=f(22),fill='#24344b')
 d.text((40,980),'橙色为实际生成开口，绿色为通行/候诊；先验候选不自动生成门洞。',font=f(24),fill='#657386')
 im.save(P/(name+'_comparison.png'))
report={}
for name in ['consultation','diagnostic','nursing']:
 rows={m:read(P/f'{name}_{m}.json') for m in ['baseline','prior']}
 a,b=rows.values();assert a['problem']==b['problem'] and a['controls']==b['controls']
 assert a['organization']['direct']==b['organization']['direct']==[]
 assert [set(x['rooms']) for x in a['organization']['groups'][0]['hubs']]==[set(x['rooms']) for x in b['organization']['groups'][0]['hubs']]
 r={}
 for m,v in rows.items():
  p=v['study']['trials'][0]['plan'];q=measure(v['problem'],v['organization'],p);assert q==v['readback'] and not q['errors']
  paths,errs=journeys(v['problem'],v['organization'],p)
  e=enclosure(p);r[m]=dict(plan_id=q['plan_id'],net=q['net'],traffic_ratio=q['traffic_ratio'],footprint=q['footprint'],door_count=len(p['doors']),routes=paths,route_errors=errs,mean_indoor=statistics.mean([x['indoor'] for x in paths]) if paths else None,unassigned_m2=e['unassigned_m2'],axis_holes=e['axis_holes'],pitch=p['pitch'],columns=len(p['columns']))
 x=a['study']['trials'][0]['plan'];y=b['study']['trials'][0]['plan']
 shape=lambda z:union_all([box(*v) for v in z['boxes'].values()])
 r['difference']=dict(moved_rooms=[k for k in a['problem']['rooms'] if x['boxes'][k]!=y['boxes'][k]],footprint_symdiff=shape(x).symmetric_difference(shape(y)).area,same_access=x['access']==y['access'],same_door_pairs={tuple(sorted((d['a'],d['b']))) for d in x['doors']}=={tuple(sorted((d['a'],d['b']))) for d in y['doors']})
 report[name]=r;draw(name,rows)
print({n:{m: {k:v for k,v in q.items() if k not in ['routes']} for m,q in r.items()} for n,r in report.items()},flush=True)
(P/'readback.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
# Explicit old frozen model compatibility only, not involved in new prior generation.
rooms=read(P/'consultation_baseline.json')['problem']['rooms']
tax=read(TAXONOMY_PATH)
payload=dict(taxonomy_version=tax['version'],instances=[dict(id=k,semantics=dict(type=r['kind'],level='open_space' if r['kind']=='hall' else 'room',known='confirmed',scope='unknown',functional_zone='unknown')) for k,r in rooms.items()])
probe={}
for model in ['Frequency','MLP','GCN']:
 try:
  p=score_instances(payload,model=model,budget=28);probe[model]=dict(ok=True,checkpoint=p['checkpoint_sha256'],pairs=p['scored_pairs'],budget=p['budget'])
 except Exception as e:probe[model]=dict(ok=False,error=str(e))
print(probe,flush=True);(P/'legacy_compatibility.json').write_text(json.dumps(probe,indent=2),encoding='utf8')


