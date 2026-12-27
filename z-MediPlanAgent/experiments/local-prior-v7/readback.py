"""Independent audit and exact-cell proof of all actual accepted V7 designs."""
from pathlib import Path
import sys,json,ast,copy,math
from collections import defaultdict,deque,Counter
from itertools import combinations
from shapely import box,union_all
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure,fingerprint
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
from layout_engine.boundaries import enclosure
from layout_engine.openings import common
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
P5=P.parent/'local-prior-v5';P6=P.parent/'local-prior-v6'
source=ast.parse((P5/'readback.py').read_text(encoding='utf-8-sig'));ns=dict(globals());exec(compile(ast.Module(body=[z for z in source.body if isinstance(z,ast.FunctionDef) and z.name=='validate_complex'],type_ignores=[]),'<original-cell-proof>','exec'),ns)
def arch(p,o,pl,usage):
 e=enclosure(pl);q=measure(p,o,pl);paths,errs=journeys(p,o,pl);rel=link_report(o,pl);assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
 geom={k:box(*v) for k,v in pl['boxes'].items()};occ=union_all(list(geom.values()));groups=defaultdict(list)
 for k,g in pl['groups'].items():groups[g].append(geom[k])
 union={k:union_all(v) for k,v in groups.items()};interfaces=[]
 for a,b in combinations(sorted(union),2):
  x,y=union[a],union[b];interfaces.append(dict(a=a,b=b,shared_wall_m=round(x.boundary.intersection(y.boundary).length,4),envelope_overlap_m2=round(x.envelope.intersection(y.envelope).area,4),occupied_overlap_m2=round(x.intersection(y).area,6)))
 sides=defaultdict(Counter)
 for k,h in pl['access'].items():
  a,b=pl['boxes'][k],pl['boxes'][h];s=next(i for i in range(4) if abs(a[i]-b[(i+2)%4])<1e-5 and min(a[3-i%2],b[3-i%2])-max(a[1-i%2],b[1-i%2])>0);sides[h][s]+=1
 width={}
 for k in sorted(set(pl['access'].values())|{x['id'] for x in o['centres']}):
  z=pl['boxes']['$hall' if k=='FOY' else k];clear=box(z[0]+.1,z[1]+.1,z[2]-.1,z[3]-.1);posts=sum(clear.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in pl['columns']);seat=.6 if k in p['rooms'] and p['rooms'][k]['kind']=='hall' else 0
  width[k]=dict(net_short=round(min(z[2]-z[0],z[3]-z[1])-.2,3),seat_each=seat,continuous_core_no_posts=round(min(z[2]-z[0],z[3]-z[1])-.2-2*seat,3) if posts==0 else None,posts=posts)
 opens=[dict(a=x['a'],b=x['b'],width=x['width']) for x in pl['doors'] if x['kind']=='open']
 return dict(plan_id=q['plan_id'],net=q['net'],footprint=q['footprint'],traffic=q['traffic_ratio'],occupied=round(occ.area,3),bbox_occupancy=round(occ.area/occ.envelope.area,5),facade_m=e['facade_m'],short_steps=len(e['short_steps']),unassigned=e['unassigned_m2'],wall_cavities=e['wall_cavities_m2'],patient=usage['journeys']['patient']['mean'],staff=usage['journeys']['staff']['mean'],wait=usage['journeys']['from_wait']['mean'],paths=len(paths),room_aspect={k:round(max(b[2]-b[0],b[3]-b[1])/min(b[2]-b[0],b[3]-b[1]),3) for k,b in pl['boxes'].items()},actual_faces={k:dict(v) for k,v in sides.items()},width=width,public_openings=opens,actual_group_interface=interfaces,overlap=round(sum(z.area for z in geom.values())-occ.area,6))
def picture(path,items):
 im=Image.new('RGB',(1200,550*len(items)),'white');d=ImageDraw.Draw(im);f='C:/Windows/Fonts/msyh.ttc';title=ImageFont.truetype(f,24);small=ImageFont.truetype(f,17);color={'A':'#d9e9ef','B':'#f4e3bd','C':'#d9e8d3','P':'#e8d9ef'}
 for i,(label,pl,a) in enumerate(items):
  y0=i*550;d.text((22,y0+8),f"{label} | 占用率 {a['bbox_occupancy']*100:.1f}% | 凹隙 {a['unassigned']:.2f}㎡ | 患者 {a['patient']:.1f}m / 医护 {a['staff']:.1f}m",font=title,fill='#222')
  b=pl['boxes'];xs=[v for z in b.values() for v in z[::2]];ys=[v for z in b.values() for v in z[1::2]];s=min(1050/(max(xs)-min(xs)),450/(max(ys)-min(ys)));ox=(1200-(max(xs)-min(xs))*s)/2;tx=lambda x,y:(ox+(x-min(xs))*s,y0+520-(y-min(ys))*s)
  for k,z in b.items():
   x,y=tx(z[0],z[3]);u,v=tx(z[2],z[1]);kk='FOY' if k=='$hall' else k;w=a['width'].get(kk);d.rectangle((x,y,u,v),fill='#eee' if w else color.get(pl['groups'].get(k,''),'#ddd'),outline='#555',width=2)
   txt=k if not w or w['continuous_core_no_posts'] is None else kk+' '+str(w['continuous_core_no_posts'])+'m';d.text(((x+u)/2,(y+v)/2),txt,anchor='mm',font=small,fill='#222')
  for z in pl['doors']:
   x,y=z['point'];w=z['width']/2;pts=[tx(x,y-w),tx(x,y+w)] if z['axis']==0 else [tx(x-w,y),tx(x+w,y)]
   d.line(pts,fill='#fff',width=5);d.line(pts,fill='#286b85' if z['kind']=='open' else '#a85b49',width=3)
  for x,y in pl['columns']:
   a0,b0=tx(x-.18,y+.18);u,v=tx(x+.18,y-.18);d.rectangle((a0,b0,u,v),fill='#333')
 im.save(path)
results=[]
for f in sorted([*P.glob('*joint*.json'),*(P/'replay').glob('*.json'),*(P/'profile').glob('*profile*.json')]):
 r=read(f)
 if 'scenario' not in r:continue
 sc=r['scenario'];ref=read(P.parent/r['reference_file']);p=ref.get('task',read(P.parent/'local-prior-v2/caseB_input.json')['problem']);o=r['topology']['intent'];base=ref['study']['trials'][0]['plan'];usage=ref['study']['trials'][0]['usage'];assert o==ref['topology']['intent'];row=dict(file=str(f.relative_to(P)),scenario=sc,errors=r.get('errors'),base=arch(p,o,base,usage))
 t=r.get('study',{}).get('trials',[{}])[0];trace=t.get('trace',[]);row['solver']=[{k:v for k,v in z.items() if k not in ('tested',)} for z in trace]
 if 'readback' not in r:
  reasons=Counter(str(reason) for z in trace for q in z.get('tested',[]) for reason in q.get('rejected',[]));row['rejections']=dict(reasons);results.append(row);continue
 pl=t['plan'];proof=r['readback']['cell_complex'];ns['REF']=ref;cert=ns['validate_complex'](proof,pl)
 assert pl['access']==base['access'] and pl['grid']==base['grid']
 dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
 assert dp(pl)==dp(base)
 q=arch(p,o,pl,t['usage']);assert q['unassigned']==0 and not q['wall_cavities'] and q['overlap']==0
 assert all(v['posts']==0 and v['continuous_core_no_posts']>=3-1e-6 for v in q['width'].values());assert all(z['width']>=2.4-1e-6 for z in q['public_openings'])
 bad=copy.deepcopy(proof)
 for c in bad['categories']:
  i,j,k=c
  if k=='inside' and proof['lines'][0][i]!=proof['lines'][0][i+1] and proof['lines'][1][j]!=proof['lines'][1][j+1]:c[2]='outside';break
 try:ns['validate_complex'](bad,pl)
 except AssertionError:pass
 else:raise AssertionError('corrupted proof accepted')
 # Verify actual changed categories from the original geometry, not merely new coordinates.
 ax=proof['original_axis'];origin=proof['origin'];old=[box(*z) for z in base['boxes'].values()];changed=Counter()
 for i,j,kind in proof['categories']:
  if proof['lines'][0][i]==proof['lines'][0][i+1] or proof['lines'][1][j]==proof['lines'][1][j+1]:continue
  z=box((ax[0][i]+origin[0])/10,(ax[1][j]+origin[1])/10,(ax[0][i+1]+origin[0])/10,(ax[1][j+1]+origin[1])/10)
  previous='inside' if any(a.covers(z.representative_point()) for a in old) else 'outside'
  if previous!=kind:changed[previous+'→'+kind]+=1
 q['certificate']=cert;q['actual_cell_class_changes']=dict(changed);q['changed_room_dimensions']=sum(any(abs((b[i+2]-b[i])-(base['boxes'][k][i+2]-base['boxes'][k][i]))>.001 for i in (0,1)) for k,b in pl['boxes'].items() if k in p['rooms']);q['same_topology_grid_and_door_types']=True;q['corrupted_certificate_rejected']=True
 row['result']=q;results.append(row)
 items=[]
 if sc['shape'] in ('ring','chain') and sc['ref']!='new24':
  v5=read(P5/f"{sc['shape']}_complex_adaptive.json");z=v5['study']['trials'][0];items.append(('V5 基准',z['plan'],arch(p,o,z['plan'],z['usage'])))
 items.extend([('V6/原合法构形',base,row['base']),('V7 联立实际通过',pl,q)])
 picture(P/(f.stem+'_'+f.parent.name+'_comparison.png'),items)
(P/'readback.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
for r in results:
 q=r.get('result');print(r['file'],r['errors'] if not q else {k:q[k] for k in ['bbox_occupancy','net','footprint','patient','staff','actual_cell_class_changes','actual_faces','changed_room_dimensions']})
