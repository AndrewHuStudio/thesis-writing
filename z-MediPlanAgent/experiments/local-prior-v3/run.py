"""Isolated Layout research adapter. No production source write."""
import sys,inspect,math,hashlib,json,time
from pathlib import Path
from unittest.mock import patch
from collections import defaultdict
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
import layout_engine.skeleton as sk
from layout_engine.fronts import banks,distinct
from layout_engine.packing import chains,distribute,Conflict
from layout_engine.assembly import turn,move
from layout_engine.openings import detail as original_detail
from layout_engine.site import domain
from layout_engine.validation import fingerprint,measure
from layout_engine.boundaries import enclosure
from layout_engine.relations import link_report
from layout_engine.journeys import journeys
from tools.group_brief import PROJECT,BRIEF,ORG,STUDY,FLOOR,make
from tools.group_design import generate
from tools.spatial_design import organize
from shapely import box,union_all
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
BASE=P.parent/'local-prior-v2'
ORIGINAL_OPTIONS=sk.options;ORIGINAL_MODEL=sk.model
def variant_options(p,hub,direct,depth):
 """Asym third family: independent bank depths, partial frontage, true void in bounding box.
 Keep original variants in search. No room or link insertion."""
 baseline=ORIGINAL_OPTIONS(p,hub,direct,depth);R=p['rooms'];name=hub['name'];waiting=R.get(name)
 parts=chains(hub['rooms'],direct);ranked=sorted(parts,key=lambda xs:sum(R[k]['area'] for k in xs),reverse=True); area=lambda xs:sum(R[k]['area'] for k in xs)
 rows=[[],[]]
 for chunk in ranked:min(rows,key=area).extend(chunk)
 if not all(rows):return baseline
 new={}
 for d1 in [36,44,52,60,70]:
  for d2 in [36,44,52,60,70]:
   if d1==d2:continue
   specs=[banks(R,row,d) for row,d in zip(rows,[d1,d2])]
   if not all(specs):continue
   lo=max(32,*[s[0] for s in specs])
   for gap in [35,47,59,71,83,95]:
    if waiting:
     clear=(gap-2)/10
     if clear<waiting['short']:continue
     lw=math.ceil(10*max(waiting['short'],(waiting['area']+.35)/clear))+2
     hw=int(10*min(waiting['cap']/clear,clear*4.5))+2
    else:lw,hw=30,500
    w=max(lo,lw)
    if w>hw:continue
    for alignment in [0,1]:
     boxes={name:[0,d1,w,d1+gap]}
     used=[]
     for i,row in enumerate(rows):
      # Banks need not span full waiting frontage. Their actual occupied width is
      # independently bounded by room programme; leave free cells for solver, not filled.
      sw=min(w,specs[i][1],max(specs[i][0],math.ceil(specs[i][0]*1.08)))
      if sw<specs[i][0]:break
      x=0 if (alignment+i)%2==0 else w-sw
      y=0 if i==0 else d1+gap
      for k,dx in zip(row,distribute(sw,specs[i][2])):
       boxes[k]=[x,y,x+dx,y+[d1,d2][i]];x+=dx
      used.append(sw)
     if len(used)!=2:continue
     h=d1+d2+gap
     occupied=sum((v[2]-v[0])*(v[3]-v[1]) for v in boxes.values());missing=w*h-occupied
     # Select by predeclared geometry candidate family only, not final results.
     # At least two shape/size alternatives; reject pathological unoccupied envelope > 30%.
     if missing>0.30*w*h:continue
     key=(alignment,d1>d2,round(w/40),missing>0)
     cost=occupied+0.35*missing+8*abs(d1-d2)
     if key not in new or cost<new[key][0]:new[key]=(cost,w,h,boxes)
 result=list(baseline)
 for _,w,h,boxes in sorted(new.values(),key=lambda z:z[0])[:6]:
  for i in range(4):
   a,b,c,d=turn((0,0,w,h),i);result.append((c-a,d-b,{k:move(turn(r,i),-a,-b) for k,r in boxes.items()}))
 return distinct(result)
def clone_model(cell=True,grid=True,contour=True):
 """Use the same actual skeleton model; modify only experiment-scoped occupancy/objective."""
 s=inspect.getsource(ORIGINAL_MODEL)
 def rep(old,new):
  nonlocal s
  assert s.count(old)==1,old
  s=s.replace(old,new)
 rep('    costs = []','    costs = []\n    occupied_area = []\n    physical = {}\n    grid_cost = []')
 rep('def region(key, span):','def region(key, span, occupied=True):')
 rep('            intervals[i].append(m.new_interval_var(start[i], span[i], end[i], key))','            if occupied:\n                intervals[i].append(m.new_interval_var(start[i], span[i], end[i], key))\n            else:\n                m.add(end[i] == start[i] + span[i])')
 rep('        return rects[key]','        if occupied:\n            physical[key] = rects[key]\n        return rects[key]')
 if cell:
  rep('        r = region(k, values[:2])','''        r = region(k, values[:2], occupied=False)
        area_k = var(0, size[0] * size[1])
        m.add_allowed_assignments([index, area_k], [(j, sum((z[2]-z[0])*(z[3]-z[1]) for z in b.values())) for j,(_,_,b) in enumerate(opts)])
        occupied_area.append(area_k)
        for room in opts[0][2]:
            offsets = [var() for _ in range(4)]
            m.add_allowed_assignments([index, *offsets], [(j,*b[room]) for j,(_,_,b) in enumerate(opts)])
            bounds = [var(0, size[i%2]) for i in range(4)]
            for i in range(4): m.add(bounds[i] == r[i%2] + offsets[i])
            for i in range(2):
                width = var(1, size[i])
                m.add(width == bounds[i+2]-bounds[i])
                intervals[i].append(m.new_interval_var(bounds[i],width,bounds[i+2],room))
            physical[room] = bounds''')
 else:
  rep('        r = region(k, values[:2])','''        r = region(k, values[:2])
        area_k = var(0, size[0] * size[1])
        m.add_allowed_assignments([index, area_k], [(j, sum((z[2]-z[0])*(z[3]-z[1]) for z in b.values())) for j,(_,_,b) in enumerate(opts)])
        occupied_area.append(area_k)''')
 rep('        m.add_multiplication_equality(area, [t - 2 for t in dims])','        m.add_multiplication_equality(area, [t - 2 for t in dims])\n        occupied_area.append(area + 2*dims[0] + 2*dims[1] - 4)')
 if contour:
  rep('    costs.extend(6 * (ext[i + 2] - ext[i]) for i in range(2))','''    costs.extend(6 * (ext[i + 2] - ext[i]) for i in range(2))
    widths = [var(1, size[i]) for i in range(2)]
    for i in range(2): m.add(widths[i] == ext[i+2]-ext[i])
    envelope = var(0,size[0]*size[1])
    m.add_multiplication_equality(envelope,widths)
    # Soft compactness; no forced rectangle or hard envelope fill.
    gap = var(0,size[0]*size[1])
    m.add(gap == envelope - sum(occupied_area))
    gap_m2 = var(0,size[0]*size[1])
    m.add(100*gap_m2 >= gap)
    costs.append(3*gap_m2)''')
 if grid:
  rep('    m.add_no_overlap_2d(*intervals)','''    # Common fixed 7.5 m grid anchored at the buildable parcel inset.
    # Only soft wall alignment. A medical room need not span a whole bay.
    pitch = round(control["pitch"]*10)
    for k,b in physical.items():
        for t in b:
            rem = var(0,pitch-1)
            m.add_modulo_equality(rem,t,pitch)
            off = var(0,pitch//2)
            m.add_min_equality(off,[rem,pitch-rem])
            costs.append(off)
    m.add_no_overlap_2d(*intervals)''')
 env=dict(ORIGINAL_MODEL.__globals__)
 exec(compile(s,'<isolated-cell-model>','exec'),env)
 return env['model'],s
def fixed_grid_detail(project,org,plan,pitch,previous):
 # Same fixed pitch; no fallback to ±0.35. Grid covers entire available parcel.
 x0,y0,x1,y1=domain(project).bounds;pitch=7.5
 grid=[[round(lo+.4+i*pitch,4) for i in range(math.ceil((hi-lo)/pitch)+1) if lo+.4+i*pitch<=hi] for lo,hi in [(x0,x1),(y0,y1)]]
 return original_detail(project,org,plan,pitch,dict(grid=grid,doors=[]))
def result(name,mode):
 a=read(BASE/f'caseB_{name}_prior.json');p=read(BASE/'caseB_input.json')['problem'];o=a['proposal']['intent'];control=a['controls']
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 def get(keys):return {k:data[k] for k in keys}
 out=dict(mode=mode,problem_sha=fingerprint(p),proposal=a['proposal'],control=control,historical_plan_sha=a['readback']['check']['plan_id'])
 start=time.monotonic()
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='exact fixed topology replay'),get)
  assert org['intent']==a['topology']['intent']; data[ORG]=(1,org);out['topology']=org
  model,src=clone_model(cell=mode=='joint',grid=mode in ('joint','grid_only'),contour=mode in ('joint','envelope'))
  if mode=='base_replay':
   model=ORIGINAL_MODEL;options=ORIGINAL_OPTIONS;detail=original_detail
  else:
   options=variant_options if mode=='joint' else ORIGINAL_OPTIONS
   detail=fixed_grid_detail if mode in ('joint','grid_only') else original_detail
  # scoped patch; original production entry and actual generator/validation remain running.
  with patch.object(sk,'model',model),patch.object(sk,'options',options),patch.object(sk,'detail',detail):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='isolated CP geometry trial'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errors=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
   assert not q['errors'] and not errors and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   old=a['study']['trials'][0]['plan'];assert old['access']==pl['access']
   def door_pairs(z):return sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert door_pairs(old)==door_pairs(pl)
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=enclosure(pl),same_access=True,same_nonentry_openings=True)
  if mode!='base_replay':(P/f'model_{mode}.py.txt').write_text(src,encoding='utf8')
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 out['seconds']=round(time.monotonic()-start,3);write(f'{name}_{mode}.json',out);print(name,mode,out.get('errors','PASS'),out['seconds'],flush=True)
if __name__=='__main__':
 for name in ['chain','ring']:
  for mode in ['base_replay','envelope','grid_only','joint']:
   print('START',name,mode,flush=True);result(name,mode)

