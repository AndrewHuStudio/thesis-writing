"""V5: cell-complex partition with exact interior ownership and exterior connectivity in CP."""
from pathlib import Path
import sys,json,math,time,inspect as inspect_module
from collections import defaultdict,deque
from itertools import product
from unittest.mock import patch
P=Path(__file__).resolve().parent;ROOT=P.parents[1];V4=P.parent/'local-prior-v4'
sys.path.insert(0,str(V4));sys.path.insert(0,str(ROOT))
import partition as V
from partition import *
from shapely.geometry import Polygon,box
from shapely import union_all
P5=Path(__file__).resolve().parent;BASE_BUILD=V.build
def read5(p):return json.loads(p.read_text(encoding='utf8'))
def write5(n,d):(P5/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def task_ref(name):
 if name=='chain':return read5(V4/'chain_local_interlock.json')
 return read5(V4/'ring_line_generic.json')
def cell_mask(p,ref,trial):
 # Axis coordinates in decimetres, origin fixed to buildable inset.
 x0,y0,x1,y1=domain(p).bounds;origin=[round(x0*10)+4,round(y0*10)+4];size=[int((x1-x0)*10)-8,int((y1-y0)*10)-8]
 rb={('FOY' if k=='$hall' else k):[round(x*10)-origin[i%2] for i,x in enumerate(v)] for k,v in ref['boxes'].items()}
 old=union_all([box(*v) for v in ref['boxes'].values()]);e=enclosure(ref)
 pockets=[Polygon(x['outline'],x['holes']) for x in e['voids']]
 # Explicit task outdoor polygons only, no automatic court from blank.
 reserved=[]
 for item in trial['intent'].get('outdoor_reserved',[]):
  if 'polygon_m' not in item:raise ValueError('explicit reserved outside needs polygon_m')
  z=Polygon(item['polygon_m'])
  if not z.is_valid or z.area<=0 or not domain(p).covers(z) or z.intersection(old).area>1e-6:raise ValueError('reserved outside invalid or overlaps existing occupied design; need redesigned warm start')
  if any(z.intersection(v).area>1e-6 for v in reserved):raise ValueError('overlapping explicit outdoor reservations')
  reserved.append(z)
 required=old.union(union_all(pockets)).difference(union_all(reserved))
 axes=[]
 for j in range(2):
  vals={0,size[j]}
  vals.update(v for r in rb.values() for v in r[j::2])
  for z in pockets+reserved:
   for x in list(z.exterior.coords):
    vals.add(round(x[j]*10)-origin[j])
  axes.append(sorted(vals))
 cats=[];initial_owner={}
 for i,j in product(range(len(axes[0])-1),range(len(axes[1])-1)):
  x,u=axes[0][i:i+2];y,v=axes[1][j:j+2]
  poly=box((x+origin[0])/10,(y+origin[1])/10,(u+origin[0])/10,(v+origin[1])/10)
  pt=poly.representative_point()
  if any(z.covers(pt) for z in reserved):kind='reserved'
  elif required.covers(pt):kind='inside'
  else:kind='outside'
  assert poly.intersection(required).area<.00001 or abs(poly.intersection(required).area-poly.area)<.001,'nonorthogonal target mask'
  cats.append([i,j,kind])
  owners=[k for k,r in rb.items() if r[0]<=x and r[2]>=u and r[1]<=y and r[3]>=v]
  if owners:initial_owner[i,j]=owners[0]
 return dict(origin=origin,size=size,axis=axes,cells=cats,initial_room_bounds=rb,pocket_area=e['unassigned_m2'],initial_owner=initial_owner,reserved_count=len(reserved),reserved_specs=trial["intent"].get("outdoor_reserved",[]))
def add_complex(p,o,control,ref,trial,style,locked=None):
 # Separate design intent for chain: positive envelope overlap, not actual collision.
 base_style='interlock_diagnostic' if trial['mode_name']=='chain' else 'generic'
 m,R,origin,G=BASE_BUILD(p,o,control,ref,trial,base_style,None)
 spec=cell_mask(p,ref,trial);N=spec['size'];ax=spec['axis'];rb=spec['initial_room_bounds'];assert origin==spec['origin']
 spec_cfg=trial['intent']['cell_complex']
 max_step=spec_cfg.get('line_radius_dm',25);index_radius=spec_cfg['line_index_radius']
 if type(max_step) is not int or not 0<=max_step<=50 or index_radius not in (0,1,2):raise ValueError('invalid bounded cell search neighbourhood')
 # Coordinates globally shared. Every actual room face selects a shared line, not post-processing geometry.
 L=[];wide=[]
 for j,a in enumerate(ax):
  lines=[]
  for i,x in enumerate(a):
   lo=max(0,x-max_step);hi=min(N[j],x+max_step)
   if i in (0,len(a)-1):lo=hi=x
   if any(round(v[j]*10)-origin[j]==x for z in spec['reserved_specs'] for v in z['polygon_m']):lo=hi=x
   z=m.new_int_var(lo,hi,f'line_{j}_{i}');lines.append(z);m.add_hint(z,x)
   if i:m.add(z>=lines[i-1])
  active=[]
  for i,(a0,a1) in enumerate(zip(lines,lines[1:])):
   q=m.new_bool_var(f'span_{j}_{i}');m.add(a1>=a0+1).only_enforce_if(q);m.add(a1==a0).only_enforce_if(q.Not());active.append(q)
   m.add_hint(q,True)
  L.append(lines);wide.append(active)
 # Room face index range in the cell complex. Endpoints can switch across nearby lines for adaptive style.
 I={};ranges={}
 for k,b in R.items():
  idx=[ax[i%2].index(rb[k][i]) for i in range(4)];ivs=[];rg=[]
  for i,z in enumerate(b):
   j=i%2;lo=max(0,idx[i]-index_radius);hi=min(len(ax[j])-1,idx[i]+index_radius)
   v=m.new_int_var(lo,hi,k+f'/face_idx_{i}');m.add_element(v,L[j],z);m.add_hint(v,idx[i]);ivs.append(v);rg.append((lo,hi))
  m.add(ivs[0]<ivs[2]);m.add(ivs[1]<ivs[3]);I[k]=ivs;ranges[k]=rg
 # Membership per axis and candidate room. Avoid a complete tile × all-room tensor.
 spanmember={}
 for k,idx in I.items():
  g=ranges[k]
  for j in range(2):
   for i in range(g[j][0],g[j+2][1]):
    left=m.new_bool_var(f'{k}/lo{j}_{i}');right=m.new_bool_var(f'{k}/hi{j}_{i}')
    m.add(idx[j]<=i).only_enforce_if(left);m.add(idx[j]>i).only_enforce_if(left.Not())
    m.add(idx[j+2]>i).only_enforce_if(right);m.add(idx[j+2]<=i).only_enforce_if(right.Not())
    z=m.new_bool_var(f'{k}/span{j}_{i}');m.add_bool_and([left,right]).only_enforce_if(z);m.add_bool_or([left.Not(),right.Not()]).only_enforce_if(z.Not())
    spanmember[k,j,i]=z
 nx_,ny_=len(ax[0])-1,len(ax[1])-1;categories={(i,j):c for i,j,c in spec['cells']};active={};assign_count=0
 outside={};inside=set()
 for (i,j),c in categories.items():
  z=m.new_bool_var(f'cell_{i}_{j}_positive')
  m.add_bool_and([wide[0][i],wide[1][j]]).only_enforce_if(z);m.add_bool_or([wide[0][i].Not(),wide[1][j].Not()]).only_enforce_if(z.Not());active[i,j]=z
  cv=[]
  for k in R:
   x=spanmember.get((k,0,i));y=spanmember.get((k,1,j))
   if x is None or y is None:continue
   q=m.new_bool_var(k+f'/owns_{i}_{j}');m.add_bool_and([x,y]).only_enforce_if(q);m.add_bool_or([x.Not(),y.Not()]).only_enforce_if(q.Not());cv.append(q);assign_count+=1
  if c=='inside':
   inside.add((i,j));m.add(sum(cv)==1).only_enforce_if(z)
  else:
   m.add(sum(cv)==0).only_enforce_if(z)
   if c=='outside':outside[i,j]=m.new_int_var(0,nx_*ny_,f'outside_rank_{i}_{j}')
 # Each positive outside tile must reach exterior boundary along nonzero shared segments.
 # Zero-width strips can disappear; add skip adjacency through all possible collapsed stripes.
 for (i,j),rank in outside.items():
  z=active[i,j]
  if i in (0,nx_-1) or j in (0,ny_-1):
   m.add(rank==0).only_enforce_if(z);continue
  prev=[];m.add(rank>=1).only_enforce_if(z)
  for axis,d in product([0,1],[-1,1]):
   v=(i,j)[axis];lim=(nx_,ny_)[axis];other=(i,j)[1-axis]
   for t in range(v+d,lim if d>0 else -1,d):
    lo=min(v,t);hi=max(v,t)
    if hi-lo>1 and ax[axis][hi]-ax[axis][lo+1]>2*max_step:break
    peer=(t,other) if axis==0 else (other,t)
    if peer not in outside:continue
    q=m.new_bool_var(f'outside_parent_{i}_{j}_{peer[0]}_{peer[1]}');prev.append(q)
    m.add_implication(q,z);m.add_implication(q,active[peer]);m.add(outside[peer]<rank).only_enforce_if(q)
    for t0 in range(lo+1,hi):m.add_implication(q,wide[axis][t0].Not())
  m.add_bool_or([z.Not(),*prev])
 # actual outside cells are not reassigned to arbitrary courtyard. Current tasks have no reserves.
 # Reduce gross exterior envelope deficit and measured pockets via shared ownership constraints.
 m._cell_meta=dict(line_vars=L,index_vars=I,categories=spec['cells'],origin=origin,original_axis=ax,pocket_area=spec['pocket_area'],candidate_assignments=assign_count,inside_cells=len(inside),outside_cells=len(outside),reserved_count=spec['reserved_count'],reserved_specs=spec['reserved_specs'],index_radius=index_radius)
 print('CELL',style,dict(lines=[len(z) for z in L],inside=len(inside),outside=len(outside),assignments=assign_count,index_radius=index_radius),flush=True)
 return m,R,origin,G
def apply_reserved_court(plan,cv):
 # Explicit single rectangular court support through the existing real geometry contract.
 # Other designated outside polygons remain unbuilt, not inferred from residuals.
 courts=[Polygon(z['polygon_m']) for z in cv.get('reserved_specs',[]) if z.get('use')=='court']
 if not courts:return plan
 if len(courts)!=1 or not courts[0].equals(courts[0].envelope):
  raise Conflict('existing Layout contract supports one explicit rectangular court only')
 plan['court']=list(courts[0].bounds)
 return plan

# Reuse real callback, construction, openings, and independent geometry proof; capture actual complex from solver.
S=inspect_module.getsource(V.solver_adapter)
S=S.replace('self.samples.append((self.objective_value,{k:[self.value(x) for x in v] for k,v in rects.items()}))','''meta=m._cell_meta
    cv=dict(lines=[[self.value(x) for x in a] for a in meta['line_vars']],indices={k:[self.value(x) for x in v] for k,v in meta['index_vars'].items()},**{k:v for k,v in meta.items() if k not in ('line_vars','index_vars')})
    self.samples.append((self.objective_value,{k:[self.value(x) for x in v] for k,v in rects.items()},cv))''')
S=S.replace('for obj,vals in pool.samples[::-1][:24]:','for obj,vals,cv in pool.samples[::-1][:64] + pool.samples[:4]:')
S=S.replace('attempt=dict(objective=obj,bounds=vals)','attempt=dict(objective=obj,bounds=vals,cell_complex=cv)')
S=S.replace('plan=materialize(p,o,vals,origin,group_of)','plan=materialize(p,o,vals,origin,group_of)'+chr(10)+'   plan=apply_reserved_court(plan,cv)')
# The interior mask removes old measured gaps. Additional geometry veto for newly appearing narrow recesses.
S=S.replace('e=enclosure(plan);groups=defaultdict(list)','e=enclosure(plan);groups=defaultdict(list)\n    if e["unassigned_m2"]>0.001 or e["wall_cavities_m2"]: raise Conflict("non-design residual recess or wall cavity",str(e["unassigned_m2"]))')
# Full hints may duplicate because BASE_BUILD adds hint for actual room coordinates only;
# shared line/index hints are separate. The solve uses actual accepted CP candidate, no fallback hand-fill.
ENV=dict(V.solver_adapter.__globals__);ENV['build']=add_complex;ENV['apply_reserved_court']=apply_reserved_court
exec(compile(S,'<cell-complex-solver>','exec'),ENV)
def run5(name,style,seconds=30):
 ref=task_ref(name);p=TASK;trial=V.contract(name);trial['mode_name']=name;trial['warm_start_sha']=ref['readback']['check']['plan_id']
 trial['intent']['cell_complex']=dict(ownership='exactly_one_positive_inside_cell',exterior='positive-face path to exterior',reserve='explicit only',line_index_radius={'complex_shared':0,'complex_adaptive':1,'complex_wide':2}[style],outer_shape='mask topology from legal design plus measured undesigned recess; all coordinates variable')
 o=trial['proposal'];control=trial['control'];warm=ref['study']['trials'][0]['plan']
 spec=cell_mask(p,warm,trial);write5(f'{name}_mask.json',{k:v for k,v in spec.items() if k!='initial_owner'})
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 out=dict(style=style,contract=trial,seconds_limit=seconds)
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='unchanged design topology'),get);assert org['intent']==ref['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(sk,'solve',ENV['solver_adapter'](warm,trial,style,seconds)):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='exact cell-complex partition'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errs=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
   assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   assert warm['access']==pl['access']
   dp=lambda z:sorted((tuple(sorted([d['a'],d['b']])),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert dp(warm)==dp(pl);en=enclosure(pl);assert en['unassigned_m2']<=.001 and not en['wall_cavities_m2']
   proof=next(z['cell_complex'] for tr in t['trace'] for z in tr['tested'] if z.get('plan_id')==q['plan_id'])
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=en,same_access=True,same_nonentry_openings=True,cell_complex=proof)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write5(f'{name}_{style}.json',out);print('RESULT',name,style,out.get('errors','PASS'),flush=True)
if __name__=='__main__':
 for n in ['chain','ring']:
  for style in ['complex_shared','complex_adaptive']:
   print('START',n,style,flush=True);run5(n,style)


