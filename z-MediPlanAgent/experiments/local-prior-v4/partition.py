"""Case-informed joint local-floor partition. All actual room rectangles are solver variables."""
import sys,json,time,math,hashlib,itertools
from pathlib import Path
from collections import defaultdict
from unittest.mock import patch
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from ortools.sat.python import cp_model as cp
import layout_engine.skeleton as sk
from layout_engine.site import domain,approach_face
from layout_engine.openings import detail,resolve_exterior
from layout_engine.validation import measure,fingerprint
from layout_engine.boundaries import enclosure,column_audit
from layout_engine.relations import link_report
from layout_engine.journeys import journeys
from layout_engine.use import inspect
from layout_engine.public_space import constrain
from layout_engine.packing import Conflict
from tools.group_brief import PROJECT,BRIEF,ORG,STUDY,FLOOR,make
from tools.spatial_design import organize
from tools.group_design import generate
from shapely import box,union_all
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda n,x:(P/n).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
V2=P.parent/'local-prior-v2';V3=P.parent/'local-prior-v3';TASK=read(V2/'caseB_input.json')['problem']
def contract(name):
 old=read(V2/f'caseB_{name}_prior.json');o=old['proposal']['intent'];h=read(V3/f'{name}_lns.json')
 ref=['58','101'] if name=='chain' else ['109','93']
 # No mapping of precedent coordinates or historical target edges to this new task.
 return dict(schema='mediplan.concept.partition.v1',source='researcher_defined_design_hypothesis_not_model_response',reference_case_ids=ref,case_evidence_status='historical normalized observations only',task_sha=fingerprint(TASK),proposal=o,control=old['controls'],intent=dict(entrances=o['main']+' / '+o['staff']+' / '+o['waste'],public_graph=o['links'],clinical_groups=o['units'],joint_boundaries='all actual rooms and public cells independently variable',grid=dict(pitch_m=7.5,anchor='buildable inset + 0.4m'),soft_sizes='existing room min/target/cap; public centres task-defined minima',outdoor_reserved=[],outdoor_note='no declared courtyard or forecourt in this fixed task; do not infer blank areas as reservations',interlock_preference=dict(groups=['A','B'] if name=='chain' else ['C','P'],status='soft geometry preference, no door permission')),warm_start_sha=h['readback']['check']['plan_id'])
def fixed_grid(p,plan,pitch):
 x0,y0,x1,y1=domain(p).bounds
 grid=[[round(lo+.4+i*pitch,4) for i in range(math.ceil((hi-lo)/pitch)+1) if lo+.4+i*pitch<=hi] for lo,hi in [(x0,x1),(y0,y1)]]
 return dict(grid=grid,doors=[])
def build(p,o,control,ref,trial,style,locked=None):
 hubs,commons=sk.check_program(p,o);bounds=domain(p).bounds;origin=[round(bounds[0]*10)+4,round(bounds[1]*10)+4];size=[int((bounds[2]-bounds[0])*10)-8,int((bounds[3]-bounds[1])*10)-8]
 m=cp.CpModel();rects={};intervals=[[],[]];areas=[];cost=[];dims_map={};group_of={};phase=round(control['pitch']*10)
 var=lambda lo,hi,label='':m.new_int_var(lo,hi,label)
 def region(k,mins,maxs,target,cap,ratio=2.35,waiting=False,kind='room'):
  x=var(0,size[0],k+'/x');y=var(0,size[1],k+'/y');u=var(0,size[0],k+'/u');v=var(0,size[1],k+'/v')
  w=var(mins[0],maxs[0],k+'/w');h=var(mins[1],maxs[1],k+'/h')
  m.add(u==x+w);m.add(v==y+h);rect=[x,y,u,v];rects[k]=rect;dims_map[k]=(w,h)
  for j,(a,b,c) in enumerate([(x,w,u),(y,h,v)]):intervals[j].append(m.new_interval_var(a,b,c,k))
  ar=var(0,size[0]*size[1],k+'/net');m.add_multiplication_equality(ar,[w-2,h-2])
  m.add(ar>=math.ceil(target*100-1e-7))
  if cap is not None:m.add(ar<=math.floor(cap*100+.5)+50) # allow model-side column deduction only; exact readback cap unchanged.
  for a,b in [(w,h),(h,w)]:m.add(100*(a-2)<=round(100*ratio)*(b-2))
  areas.append(ar+2*(w+h)-4)
  # Area flexibility: target + 10% only a soft regularizer, not room hard cap.
  delta=var(0,size[0]*size[1],k+'/target_dev');m.add_abs_equality(delta,ar-round(110*target))
  scaled=var(0,size[0]*size[1],k+'/area_dev_m2');m.add(100*scaled>=delta);cost.append(2*scaled)
  return rect
 for g in o['groups']:
  for h in g['hubs']:
   k=h['name'];r=p['rooms'].get(k)
   if r:
    lo=math.ceil(r['short']*10)+2;hi=min(max(size),math.floor(10*r['cap']/(lo/10-.2))+2)
    region(k,[lo,lo],[min(hi,size[0]),min(hi,size[1])],max(r['area'],r.get('minimum',0)),r['cap'],4.5,True)
   else:region(k,[32,32],[180,180],9.6,90,4.5,True)
   group_of[k]=g['name']
   for q in h['rooms']:
    r=p['rooms'][q];lo=math.ceil(r['short']*10)+2;hi=min(max(size),math.floor(10*r['cap']/(lo/10-.2))+2)
    region(q,[lo,lo],[min(hi,size[0]),min(hi,size[1])],max(r['area'],r.get('minimum',0)),r['cap'])
    group_of[q]=g['name']
 for k,c in commons.items():
  lo=round(control['clearance']*10) if c['use']!='hall' else max(44,math.ceil(c['area']**.5*6))
  region(k,[lo,lo],size,max(c['area'],p.get('minimum_lobby',0) if k=='FOY' else 0),None,6.0,False,'centre')
 def contact(a,b,width):
  aa,bb=rects[a],rects[b];flags=[]
  for side in range(4):
   j=side%2;k=1-j;yes=m.new_bool_var(a+'~'+b+str(side))
   m.add(aa[side]==bb[(side+2)%4]).only_enforce_if(yes);m.add(aa[k]+width<=bb[k+2]).only_enforce_if(yes);m.add(bb[k]+width<=aa[k+2]).only_enforce_if(yes);flags.append(yes)
  m.add_exactly_one(flags)
 for h,v in hubs.items():
  for k in v['rooms']:contact(k,h,36 if p['rooms'][k]['kind'] in ('registration','pharmacy_counter') else 19)
 for a,b in o['links']:contact(a,b,29)
 for a,b in o['attach'].items():contact(a,b,26)
 for a,b in o['direct']:contact(a,b,18)
 for a,b in o.get('work_doors',{}).items():contact(a,b,17)
 m.add_no_overlap_2d(*intervals)
 ext=[]
 for i in range(4):
  t=var(0,size[i%2],'extent');(m.add_min_equality if i<2 else m.add_max_equality)(t,[b[i] for b in rects.values()]);ext.append(t)
 spans=[var(1,size[i],'span') for i in range(2)]
 for i,s in enumerate(spans):m.add(s==ext[i+2]-ext[i]);cost.append(6*s)
 envelope=var(0,size[0]*size[1],'envelope');m.add_multiplication_equality(envelope,spans)
 deficit=var(0,size[0]*size[1],'envelope_minus_actual');m.add(deficit==envelope-sum(areas));dm2=var(0,size[0]*size[1],'envelope_gap_m2');m.add(100*dm2>=deficit);cost.append(5*dm2)
 for k,role in [('FOY','main'),(o['staff_at'],'staff'),(o['waste_at'],'waste')]:
  side=approach_face(p,o[role]);inset=(rects[k][side]-ext[side])*(1 if side<2 else -1)
  if role=='main':m.add(inset==0)
  else:cost.append(4*inset)
 for k,b in rects.items():
  for t in b:
   rem=var(0,phase-1,'grid_mod');m.add_modulo_equality(rem,t,phase);off=var(0,phase//2,'grid_dist');m.add_min_equality(off,[rem,phase-rem]);cost.append(off)
 # All boundaries are actual variables. Historical overlap evidence is not a fixed shape.
 gbox={}
 for g in sorted(set(group_of.values())):
  xx=[rects[k] for k,v in group_of.items() if v==g]
  b=[]
  for i in range(4):
   q=var(0,size[i%2],g+'/bbox');(m.add_min_equality if i<2 else m.add_max_equality)(q,[r[i] for r in xx]);b.append(q)
  gbox[g]=b
 ga,gb=trial['intent']['interlock_preference']['groups'];a,b=gbox[ga],gbox[gb];ov=[]
 for i in range(2):
  left=var(0,size[i]);right=var(0,size[i]);m.add_max_equality(left,[a[i],b[i]]);m.add_min_equality(right,[a[i+2],b[i+2]])
  z=var(-size[i],size[i]);m.add(z==right-left);q=var(0,size[i]);m.add_max_equality(q,[z,0]);ov.append(q)
 over=var(0,size[0]*size[1],'bbox_overlap');m.add_multiplication_equality(over,ov)
 capover=var(0,400,'overlap_cap');m.add_min_equality(capover,[over,400]);reward=var(0,4,'overlap_m2');m.add(100*reward<=capover)
 if style=='case_guided':cost.append(-15*reward)
 elif style=='interlock_diagnostic':
  # Explicit optional form hypothesis: 1m penetration in both projected axes, actual cells still disjoint.
  m.add(ov[0]>=10);m.add(ov[1]>=10);cost.append(-15*reward)
 # Warm start geometry is existing generated design, not historic target plan.
 for k,b in rects.items():
  old=ref['boxes']['$hall' if k=='FOY' else k]
  for i,z in enumerate(b):m.add_hint(z,round(10*old[i])-origin[i%2])
  if locked and k not in locked:
   for i,z in enumerate(b):m.add(z==round(10*old[i])-origin[i%2])
 m.minimize(sum(cost))
 return m,rects,origin,group_of
def materialize(p,o,vals,origin,group_of):
 boxes={};names={};kinds={};groups={};access={};parts=[]
 for k,r in vals.items():
  key='$hall' if k=='FOY' else k
  boxes[key]=[round((v+origin[i%2])/10,4) for i,v in enumerate(r)]
  names[key]=p['rooms'].get(k,{}).get('name',next((x['title'] for x in o['centres'] if x['id']==k),k))
  kinds[key]='room' if k in p['rooms'] and p['rooms'][k]['kind']!='hall' else 'public'
  if k in group_of:groups[key]=group_of[k]
 for g in o['groups']:
  owners={}
  for h in g['hubs']:
   k=h['name']
   for r in h['rooms']:owners[r]=k
  access.update(owners);parts.append(dict(group=g['name'],owners=owners))
 return dict(boxes=boxes,names=names,kinds=kinds,groups=groups,access=access,parts=parts,assembly=True,skeleton=True,court=[])
def solver_adapter(ref,trial,style,seconds=18,locked=None):
 def solve(p,o,control,trace,alternatives=None):
  start=time.monotonic();m,rects,origin,group_of=build(p,o,control,ref,trial,style,locked)
  # Complete feasible hint without altering actual constraints. Diagnostic forced interlock may need new solution.
  hint=cp.CpSolver();hint.parameters.max_time_in_seconds=2;hint.parameters.num_search_workers=1;hint.parameters.fix_variables_to_their_hinted_value=True
  hs=hint.solve(m);full=hs in (cp.OPTIMAL,cp.FEASIBLE)
  if full:
   m.clear_hints()
   for j in range(len(m.proto.variables)):
    q=m.get_int_var_from_proto_index(j);m.add_hint(q,hint.value(q))
  row=dict(engine='room_partition_CP-SAT',style=style,hint_status=hint.status_name(hs),full_hint=full,variables=len(m.proto.variables),constraints=len(m.proto.constraints),seconds_limit=seconds,locked=locked);trace.append(row)
  class Pool(cp.CpSolverSolutionCallback):
   def __init__(self):super().__init__();self.samples=[]
   def on_solution_callback(self):
    self.samples.append((self.objective_value,{k:[self.value(x) for x in v] for k,v in rects.items()}))
  ss=cp.CpSolver();ss.parameters.max_time_in_seconds=seconds;ss.parameters.num_search_workers=6;ss.parameters.random_seed=control['seed'];ss.parameters.randomize_search=True
  pool=Pool();status=ss.solve(m,pool);row.update(status=ss.status_name(status),solutions=len(pool.samples),elapsed=round(time.monotonic()-start,3))
  print('CP',style,row,flush=True)
  if status not in (cp.OPTIMAL,cp.FEASIBLE):raise Conflict('budget exhausted; feasibility unknown' if status==cp.UNKNOWN else 'CP model '+ss.status_name(status))
  accepted=[];seen=set()
  for obj,vals in pool.samples[::-1][:24]:
   attempt=dict(objective=obj,bounds=vals);row.setdefault('tested',[]).append(attempt)
   plan=materialize(p,o,vals,origin,group_of)
   try:
    # No refine_voids or hand geometry adjustment: directly generate real doors/columns.
    detail(p,o,plan,control['pitch'],fixed_grid(p,plan,control['pitch']));resolve_exterior(p,plan)
    q=measure(p,o,plan);u,paths=inspect(p,o,plan);rel=link_report(o,plan)
    if q['errors'] or u['errors'] or any(rel[k] for k in ['missing','additional','forbidden','unapproved']):raise Conflict('readback',*(q['errors']+u['errors'])[:5])
    if q['plan_id'] in seen:continue
    seen.add(q['plan_id']);e=enclosure(plan);groups=defaultdict(list)
    for k,b in plan['boxes'].items():
     if k in plan['groups']:groups[plan['groups'][k]].append(box(*b))
    a,b=trial['intent']['interlock_preference']['groups'];over=union_all(groups[a]).envelope.intersection(union_all(groups[b]).envelope).area
    attempt.update(plan_id=q['plan_id'],unassigned=e['unassigned_m2'],interlock_m2=over)
    # Frozen architecture-first choice: geometry legality, measured gap, entrance mismatch, wall steps; no hand-picked route.
    rank=(e['unassigned_m2']+sum(e['wall_cavities_m2']),sum(v.get('space')!=v.get('target') for v in plan['entries'].values()),len(e['short_steps']),-min(over,4) if style!='generic' else 0,u['journeys']['patient']['mean'])
    accepted.append((rank,plan))
   except Exception as exc:attempt['rejected']=[str(exc)]
  if not accepted:raise Conflict('no verified cell-partition realization',*row.get('tested',[{}])[-1].get('rejected',[])[:3])
  accepted.sort(key=lambda x:x[0])
  if alternatives is not None:alternatives.extend([v for _,v in accepted[1:3]])
  return accepted[0][1]
 return solve
def run(name,style,seconds=18,locked=None):
 trial=contract(name);p=TASK;o=trial['proposal'];control=trial['control'];old=read(V3/f'{name}_lns.json');ref=old['study']['trials'][0]['plan']
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 out=dict(style=style,contract=trial,locked=locked,seconds_limit=seconds)
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='case evidence, researcher proposal'),get);assert org['intent']==old['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(sk,'solve',solver_adapter(ref,trial,style,seconds,locked)):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='full local floor room-variable partition'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errors=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl)
   assert not q['errors'] and not errors and not any(rel[k] for k in ['missing','additional','forbidden','unapproved'])
   assert ref['access']==pl['access']
   dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
   assert dp(ref)==dp(pl)
   out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=enclosure(pl),same_nonentry_openings=True,same_access=True)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write(f'{name}_{style}.json',out);print('RESULT',name,style,out.get('errors','PASS'),out.get('readback',{}).get('enclosure',{}).get('unassigned_m2'),flush=True)
if __name__=='__main__':
 for n in ['chain','ring']:
  write(n+'_contract.json',contract(n))
  for style in ['generic','case_guided','interlock_diagnostic']:
   print('START',n,style,flush=True);run(n,style)

