"""V7 whole-floor joint mutable cell complex, without forced room-side counts."""
from pathlib import Path
import sys,json,math,copy,itertools,ast,time,types
from collections import defaultdict
P=Path(__file__).resolve().parent;P5=P.parent/'local-prior-v5';P6=P.parent/'local-prior-v6';sys.path.insert(0,str(P5))
import cell_partition as C
from cell_partition import *
P=Path(__file__).resolve().parent;P5=P.parent/'local-prior-v5';P6=P.parent/'local-prior-v6'
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def extract(path,names,env):
 t=ast.parse(path.read_text(encoding='utf-8-sig'));exec(compile(ast.Module(body=[x for x in t.body if isinstance(x,ast.FunctionDef) and x.name in names],type_ignores=[]),str(path), 'exec'),env);return env
v6=extract(P6/'v6.py',{'widths','audit'},dict(globals()));portal=extract(P6/'portal_safe.py',{'opening_constraints'},dict(globals()));col=extract(P5/'column_safe.py',{'col_safe_build'},dict(globals()))
def var(m,a,b,name=''):return m.new_int_var(a,b,name)
def dynamic(p,o,control,ref,trial,style,locked=None):
 # Unrestricted room-side choice; initial geometry provides only bounded line/index search neighborhoods.
 m,R,origin,G=C.BASE_BUILD(p,o,control,ref,trial,'generic',None)
 spec=C.cell_mask(p,ref,trial);N=spec['size'];ax=spec['axis'];rb=spec['initial_room_bounds'];assert origin==spec['origin']
 radius=trial['intent']['cell_complex']['line_radius_dm'];ir=trial['intent']['cell_complex']['line_index_radius']
 L=[];wide=[]
 for j,axis in enumerate(ax):
  lines=[];active=[]
  for i,x in enumerate(axis):
   lo=max(0,x-radius);hi=min(N[j],x+radius)
   if i in (0,len(axis)-1) or any(round(v[j]*10)-origin[j]==x for z in spec['reserved_specs'] for v in z['polygon_m']):lo=hi=x
   q=var(m,lo,hi,'line');m.add_hint(q,x);lines.append(q)
   if i:
    w=m.new_bool_var('span');m.add(q>=lines[i-1]+1).only_enforce_if(w);m.add(q==lines[i-1]).only_enforce_if(w.Not());m.add_hint(w,True);active.append(w)
  L.append(lines);wide.append(active)
 I={};ranges={};span={}
 for k,b in R.items():
  idx=[ax[i%2].index(rb[k][i]) for i in range(4)];ivs=[];rg=[]
  for i,z in enumerate(b):
   j=i%2;lo=max(0,idx[i]-ir);hi=min(len(ax[j])-1,idx[i]+ir);q=var(m,lo,hi,'face_idx');m.add_element(q,L[j],z);m.add_hint(q,idx[i]);ivs.append(q);rg.append((lo,hi))
  m.add(ivs[0]<ivs[2]);m.add(ivs[1]<ivs[3]);I[k]=ivs;ranges[k]=rg
  for j in range(2):
   for i in range(rg[j][0],rg[j+2][1]):
    a=m.new_bool_var('lo');b0=m.new_bool_var('hi');q=m.new_bool_var('membership')
    m.add(ivs[j]<=i).only_enforce_if(a);m.add(ivs[j]>i).only_enforce_if(a.Not());m.add(ivs[j+2]>i).only_enforce_if(b0);m.add(ivs[j+2]<=i).only_enforce_if(b0.Not());m.add_bool_and([a,b0]).only_enforce_if(q);m.add_bool_or([a.Not(),b0.Not()]).only_enforce_if(q.Not());span[k,j,i]=q
 nx,ny=len(ax[0])-1,len(ax[1])-1;categories={(i,j):s for i,j,s in spec['cells']};active={};inside={};outside={};rank={};nassign=0
 for (i,j),kind in categories.items():
  z=m.new_bool_var('positive');m.add_bool_and([wide[0][i],wide[1][j]]).only_enforce_if(z);m.add_bool_or([wide[0][i].Not(),wide[1][j].Not()]).only_enforce_if(z.Not());active[i,j]=z
  owners=[]
  for k in R:
   u=span.get((k,0,i));v=span.get((k,1,j))
   if u is None or v is None:continue
   q=m.new_bool_var('owns');m.add_bool_and([u,v]).only_enforce_if(q);m.add_bool_or([u.Not(),v.Not()]).only_enforce_if(q.Not());owners.append(q);nassign+=1
  a=m.new_bool_var('owned_positive');inside[i,j]=a
  m.add_implication(a,z);m.add(sum(owners)==1).only_enforce_if(a);m.add(sum(owners)==0).only_enforce_if([z,a.Not()])
  if kind=='reserved':m.add(a==0);continue
  b=m.new_bool_var('exterior_positive');outside[i,j]=b;rank[i,j]=var(m,0,nx*ny,'outside_rank')
  m.add(a+b==z)
  m.add_hint(a,kind=='inside' and (i,j) in spec['initial_owner']);m.add_hint(b,(i,j) not in spec['initial_owner'])
 # Actual exterior cell connectivity, with skips across collapsed shared line intervals.
 for (i,j),r in rank.items():
  z=outside[i,j]
  if i in (0,nx-1) or j in (0,ny-1):m.add(r==0).only_enforce_if(z);continue
  m.add(r>=1).only_enforce_if(z);prev=[]
  for axis,d in itertools.product((0,1),(-1,1)):
   v=(i,j)[axis];lim=(nx,ny)[axis];other=(i,j)[1-axis]
   for t in range(v+d,lim if d>0 else -1,d):
    lo=min(t,v);hi=max(t,v)
    if hi-lo>1 and ax[axis][hi]-ax[axis][lo+1]>2*radius:break
    peer=(t,other) if axis==0 else (other,t)
    if peer not in outside:continue
    q=m.new_bool_var('parent');prev.append(q);m.add_implication(q,z);m.add_implication(q,outside[peer]);m.add(rank[peer]<r).only_enforce_if(q)
    for s in range(lo+1,hi):m.add_implication(q,wide[axis][s].Not())
  m.add_bool_or([z.Not(),*prev])
 # True occupied envelope and gross area, not bounding-box-intersection proxy alone.
 ex=[var(m,0,N[i%2],'overall_extent') for i in range(4)]
 for i,q in enumerate(ex):(m.add_min_equality if i<2 else m.add_max_equality)(q,[b[i] for b in R.values()])
 dim=[var(m,1,N[j],'overall_dimensions') for j in range(2)]
 for j in range(2):m.add(dim[j]==ex[j+2]-ex[j])
 env=var(m,0,N[0]*N[1],'overall_envelope');m.add_multiplication_equality(env,dim);ar=[]
 for k,b in R.items():
  q=var(m,0,N[0]*N[1],'gross_room');m.add_multiplication_equality(q,[b[2]-b[0],b[3]-b[1]]);ar.append(q)
 # Clear separation: no exterior assumption is fixed except an explicitly reserved court.
 # Encourage smaller gap; hard admissible lower bound broad enough for articulated cases.
 gap=var(m,0,N[0]*N[1],'envelope_deficit');m.add(gap==env-sum(ar));m.add(100*sum(ar)>=trial['coverage_min_pct']*env)
 gapm=var(m,0,N[0]*N[1]);m.add(100*gapm>=gap);cost=[trial['gap_weight']*gapm]
 # Clinical/public connections share exact actual boundary; prefer enough frontage, no new doors.
 for a,b in list(o['links'])+list(o['attach'].items()):
  flag=[]
  for i in range(4):
   k=1-i%2;q=m.new_bool_var('public_shared_face');flag.append(q)
   m.add(R[a][i]==R[b][(i+2)%4]).only_enforce_if(q)
   m.add(R[a][k]+30<=R[b][k+2]).only_enforce_if(q);m.add(R[b][k]+30<=R[a][k+2]).only_enforce_if(q)
  m.add_exactly_one(flag)
 # Shorter building edges/contact and shared public use; no hidden task coordinates.
 for a,b in list(o['links'])+list(o['attach'].items()):
  for j in range(2):
   d=var(m,0,2*N[j],'public_center_offset');m.add_abs_equality(d,R[a][j]+R[a][j+2]-R[b][j]-R[b][j+2]);cost.append(trial['route_weight']*d)
 # Distinct department shared walls: soft hint only; no access edges are created.
 groups=defaultdict(list)
 for k,g in G.items():groups[g].append(k)
 for g,h in itertools.combinations(sorted(groups),2):
  rewards=[]
  for a in groups[g]:
   for b in groups[h]:
    for i in range(4):
     j=1-i%2;q=m.new_bool_var('cross_department_wall')
     m.add(R[a][i]==R[b][(i+2)%4]).only_enforce_if(q);m.add(R[a][j]+10<=R[b][j+2]).only_enforce_if(q);m.add(R[b][j]+10<=R[a][j+2]).only_enforce_if(q);rewards.append(q)
  q=m.new_bool_var('department_interface_present');m.add_bool_or([q.Not(),*rewards]);cost.append(-trial['interface_reward']*q)
 # Add to the previous physical objective, retaining area and grid regularizers.
 po=m.proto.objective;original=sum(int(c)*m.get_int_var_from_proto_index(i) for i,c in zip(po.vars,po.coeffs))
 m.minimize(original+sum(cost))
 m._cell_meta=dict(line_vars=L,index_vars=I,categories=spec['cells'],inside_vars=inside,outside_vars=outside,origin=origin,original_axis=ax,pocket_area=spec['pocket_area'],candidate_assignments=nassign,inside_cells=None,outside_cells=None,reserved_count=spec['reserved_count'],reserved_specs=spec['reserved_specs'],index_radius=ir)
 print('DYNAMIC',style,'axes',list(map(len,L)),'all_cell_classifications',len(categories),'assignments',nassign,flush=True)
 return m,R,origin,G
def build(p,o,control,ref,trial,style,locked=None):
 with patch.object(C,'add_complex',dynamic):m,R,origin,G=col['col_safe_build'](p,o,control,ref,trial,style,locked)
 v6['widths'](m,R,p,o,control);portal['opening_constraints'](m,R,p,o,control)
 return m,R,origin,G
# Original actual detail + strict current experimental public opening minimum.
import layout_engine.interfaces as inter
orig=inter.connect
def connect(p,o,pl,footprint,fit,join):
 def strict(a,b,kind='door',width=1.1):
  if kind=='open' and width<2.4:raise Conflict('public junction minimum 2.4m',a,b)
  return join(a,b,kind,width)
 return orig(p,o,pl,footprint,fit,strict)
def full_audit(p,o,pl):
 a=v6['audit'](p,o,pl);assert all(z['width']>=2.4-1e-6 for z in pl['doors'] if z['kind']=='open');return a
def adapter(ref,trial,seconds):
 env=dict(C.ENV);env.update(build=build,audit=full_audit)
 src=C.S
 # Capture solver-selected inside/outside classifications, not fixed warm mask labels.
 src=src.replace("**{k:v for k,v in meta.items() if k not in ('line_vars','index_vars')}","**{k:v for k,v in meta.items() if k not in ('line_vars','index_vars','inside_vars','outside_vars','categories')},categories=[[i,j,'reserved' if z=='reserved' else 'inside' if self.value(meta['inside_vars'][i,j]) else 'outside'] for i,j,z in meta['categories']]")
 src=src.replace('e=enclosure(plan);groups=defaultdict(list)','audit(p,o,plan);e=enclosure(plan);groups=defaultdict(list)')
 src=src.replace("rank=(e['unassigned_m2']+sum(e['wall_cavities_m2']),sum(v.get('space')!=v.get('target') for v in plan['entries'].values()),len(e['short_steps']),-min(over,4) if style!='generic' else 0,u['journeys']['patient']['mean'])","rank=(e['unassigned_m2']+sum(e['wall_cavities_m2']),sum(v.get('space')!=v.get('target') for v in plan['entries'].values()),obj,len(e['short_steps']),u['journeys']['patient']['mean'])")
 exec(compile(src,'<joint-mutable-cells>','exec'),env);return env['solver_adapter'](ref,trial,'v7_dynamic',seconds)
SPEC=[
 dict(id='ring_joint42',shape='ring',ref='v6ring',seed=42,radius=35,ir=1,coverage_min_pct=78,gap_weight=22,route_weight=3,interface_reward=40),
 dict(id='ring_joint43_articulated',shape='ring',ref='v6ring',seed=43,radius=35,ir=2,coverage_min_pct=75,gap_weight=10,route_weight=2,interface_reward=75),
 dict(id='chain_joint42',shape='chain',ref='v6chain',seed=42,radius=35,ir=1,coverage_min_pct=70,gap_weight=22,route_weight=3,interface_reward=40),
 dict(id='chain_joint44_original',shape='chain',ref='v5chain',seed=44,radius=35,ir=1,coverage_min_pct=78,gap_weight=22,route_weight=3,interface_reward=40)]
def run(r,seconds=65):
 path={'v6ring':P6/'compact/ring_three_face_43.json','v6chain':P6/'balanced/chain_balanced_42.json','v5chain':P5/'chain_complex_adaptive.json'}[r['ref']]
 ref=read(path);warm=ref['study']['trials'][0]['plan'];shape=r['shape'];p=TASK;trial=V.contract(shape);trial.update(r);trial['mode_name']=shape
 trial['intent']['cell_complex']=dict(line_index_radius=r['ir'],line_radius_dm=r['radius']);o=trial['proposal'];control=copy.deepcopy(ref['study']['trials'][0]['control']);control['seed']=r['seed']
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys};out=dict(scenario=r,contract=trial,reference_plan=warm,reference_file=str(path.relative_to(P.parent)),seconds=seconds)
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='unchanged topology; joint mutable cells'),get);assert org['intent']==ref['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(inter,'connect',connect),patch.object(sk,'solve',adapter(warm,trial,seconds)):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='all room/public shape and exterior partition jointly variable'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:raise RuntimeError(str(t['errors']))
  pl=t['plan'];q=measure(p,org['intent'],pl);paths,errs=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl);e=enclosure(pl)
  assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved']);assert warm['access']==pl['access']
  dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
  assert dp(warm)==dp(pl);assert e['unassigned_m2']<=.001 and not e['wall_cavities_m2']
  proof=next(z['cell_complex'] for tr in t['trace'] for z in tr['tested'] if z.get('plan_id')==q['plan_id'])
  out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=e,width=full_audit(p,org['intent'],pl),cell_complex=proof)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write(r['id']+'.json',out);print('RESULT',r['id'],out.get('errors','PASS'),flush=True)
if __name__=='__main__':
 write('protocol.json',dict(scenarios=SPEC,seconds_each=65,scope='geometry-only controlled exploratory, no historical target input, no forced sides, no production, no shape selection after output',minimum_public_opening_m=2.4,waiting_clear_core_m=3,clearance_constraint='same v6 no-post full rectangles',cell='variable inside/outside except explicit reserve, exact ownership, outside connectivity; bounded face movement',budget_note='same solver CP cap, different initial geometry'))
 for r in SPEC:
  print('START',r,flush=True);run(r)
