from pathlib import Path
import sys,json,math
from collections import Counter,deque
from itertools import product
from shapely.geometry import box,Polygon
from shapely.ops import unary_union
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.boundaries import enclosure
from layout_engine.validation import measure
from layout_engine.journeys import journeys
from layout_engine.relations import link_report
read=lambda p:json.loads(p.read_text(encoding='utf8-sig'.replace('utf8','utf-8')))
task=read(P.parent/'local-prior-v2/caseB_input.json')['problem']
def audit(pl,o,base):
 e=enclosure(pl);q=measure(task,o,pl);jour,err=journeys(task,o,pl);rel=link_report(o,pl)
 actual={}
 for k,h in pl['access'].items():
  a,b=pl['boxes'][k],pl['boxes'][h]
  s=next(i for i in range(4) if abs(a[i]-b[(i+2)%4])<1e-5 and min(a[3-i%2],b[3-i%2])-max(a[1-i%2],b[1-i%2])>0)
  actual.setdefault(h,Counter())[s]+=1
 widths={}
 for k in sorted({h for h in pl['access'].values()}|{c['id'] for c in o['centres']}):
  b=pl['boxes']['$hall' if k=='FOY' else k];clear=box(b[0]+.1,b[1]+.1,b[2]-.1,b[3]-.1);posts=sum(clear.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8 for x,y in pl['columns']);seat=.6 if k in task['rooms'] and task['rooms'][k]['kind']=='hall' else 0
  widths[k]=dict(clear_short=round(min(b[2]-b[0],b[3]-b[1])-.2,3),reserved_core=round(min(b[2]-b[0],b[3]-b[1])-.2-2*seat,3),posts=posts,seat_each=seat)
 dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
 occ=unary_union([box(*b) for b in pl['boxes'].values()])
 xs=sorted(set([v for b in pl['boxes'].values() for v in b[::2]]+[occ.bounds[0]-1,occ.bounds[2]+1]));ys=sorted(set([v for b in pl['boxes'].values() for v in b[1::2]]+[occ.bounds[1]-1,occ.bounds[3]+1]));owners={};outside=set();overlaps=0
 for i,j in product(range(len(xs)-1),range(len(ys)-1)):
  t=box(xs[i],ys[j],xs[i+1],ys[j+1]);point=t.representative_point();hit=[k for k,b in pl['boxes'].items() if box(*b).covers(point)]
  if not hit:outside.add((i,j))
  elif len(hit)==1:owners[i,j]=hit[0]
  else:overlaps+=1
 seen={z for z in outside if z[0] in (0,len(xs)-2) or z[1] in (0,len(ys)-2)};todo=deque(seen)
 while todo:
  i,j=todo.popleft()
  for z in [(i-1,j),(i+1,j),(i,j-1),(i,j+1)]:
   if z in outside and z not in seen:seen.add(z);todo.append(z)
 return dict(plan_id=q['plan_id'],faces={k:dict(v) for k,v in actual.items()},widths=widths,unassigned_m2=e['unassigned_m2'],wall_cavities_m2=e['wall_cavities_m2'],occupied_m2=round(occ.area,2),envelope_occupancy=round(occ.area/occ.envelope.area,4),public_openings=[dict(a=z['a'],b=z['b'],width=z['width']) for z in pl['doors'] if z['kind']=='open'],journeys=jour,errors=q['errors']+err,relation_errors={k:rel[k] for k in ('missing','additional','forbidden','unapproved')},same_access=base['access']==pl['access'],same_nonentry=dp(base)==dp(pl),actual_cells=dict(owned=len(owners),outside=len(outside),outside_reachable=len(seen),overlap_cells=overlaps))
colors={'A':'#d8e9f1','B':'#f5e5c4','C':'#dcebd4','P':'#e8dcee'}
def draw(name,ls):
 im=Image.new('RGB',(1500,480*len(ls)),'white');d=ImageDraw.Draw(im);font=ImageFont.truetype('arial.ttf',22);small=ImageFont.truetype('arial.ttf',16)
 for row,(label,pl,au) in enumerate(ls):
  y0=row*480
  if pl is None:d.text((20,y0+10),label,fill='#a62020',font=font);continue
  b=pl['boxes'];xs=[v for r in b.values() for v in r[::2]];ys=[v for r in b.values() for v in r[1::2]];offx=min(xs);offy=min(ys);scale=min(1350/(max(xs)-offx),390/(max(ys)-offy))
  tt=lambda x,y:(60+(x-offx)*scale,y0+440-(y-offy)*scale)
  d.text((20,y0+8),f'{label} | residual {au["unassigned_m2"]:.2f} m2 | wall cavities {sum(au["wall_cavities_m2"]):.2f} m2',fill='#222222',font=font)
  for k,r in b.items():
   x,y=tt(r[0],r[3]);u,v=tt(r[2],r[1]);c='#e9e9e9' if k in au['widths'] or k=='$hall' else colors.get(pl['groups'].get(k,''),'#eeeeee')
   d.rectangle((x,y,u,v),fill=c,outline='#565656',width=2);d.text(((x+u)/2-11,(y+v)/2-8),k,fill='#333333',font=small)
  for p0 in pl['columns']:
   x,y=tt(*p0);d.rectangle((x-2,y-2,x+2,y+2),fill='#333333')
  e=enclosure(pl)
  for z in e['voids']:
   coords=[tt(*a) for a in z['outline']];d.line(coords+[coords[0]],fill='#b13131',width=3)
 im.save(P/name)
results=[]
for f in sorted(list(P.glob('*face*.json'))+list((P/'compact').glob('*.json'))+list((P/'portal_safe').glob('*.json'))+list((P/'balanced').glob('*.json'))):
 r=read(f)
 if 'scenario' not in r:continue
 shape,form,seed=r['scenario'];base=r['reference_plan'];o=r['topology']['intent'];rec=dict(file=str(f.relative_to(P)),scenario=r['scenario'],error=r.get('errors'),baseline=audit(base,o,base));ls=[('V5 baseline',base,rec['baseline'])]
 for phase in ('initial','study'):
  t=r.get(phase,{}).get('trials',[{}])[0];pl=t.get('plan')
  rec[phase+'_errors']=t.get('errors')
  if pl:
   rec[phase]=audit(pl,o,base);ls.append((('V6 initial only; NOT final' if phase=='initial' else 'V6 jointly verified'),pl,rec[phase]))
 if len(ls)>1:draw(((f.parent.name+'_' if f.parent!=P else '')+f.stem+'.png'),ls)
 results.append(rec)
(P/'readback.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
for r in results:
 print(r['file'],r.get('error'),[(k, r[k]['unassigned_m2'],r[k]['wall_cavities_m2'],r[k]['faces'],r[k]['actual_cells']) for k in ('initial','study') if k in r])


