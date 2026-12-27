"""V6 isolated free-face room initialisation + shared-cell refinement. No production changes."""
from pathlib import Path
import sys,json,math,copy,time,itertools,inspect
from collections import Counter
P=Path(__file__).resolve().parent;P5=P.parent/'local-prior-v5';sys.path.insert(0,str(P5))
import cell_partition as C

from cell_partition import *
import inspect as pyinspect,types,ast
P=Path(__file__).resolve().parent;P5=P.parent/"local-prior-v5"
col_ast=ast.parse((P5/"column_safe.py").read_text(encoding="utf-8-sig")); col_env=dict(globals());exec(compile(ast.Module(body=[n for n in col_ast.body if isinstance(n,ast.FunctionDef) and n.name=="col_safe_build"],type_ignores=[]),"<column-safe-existing>","exec"),col_env);CS=types.SimpleNamespace(col_safe_build=col_env["col_safe_build"])
from shapely import box
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda n,d:(P/n).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
SPEC=[('chain','three_face',42),('chain','adjacent_face',42),('ring','three_face',43),('chain','three_face',44)]
write('protocol.json',dict(scenarios=SPEC,initial_seconds=45,partition_seconds=45,selection='fixed legal geometry comparisons; all scenarios retained; no retries using outcomes',mode='three_face: at least three free faces on A,B; adjacent_face: exactly two adjacent free faces on A,B, with >=2 rooms per face; directions not fixed',width='all public circulation rectangles: 3m continuous unobstructed core; clinical waiting assumes 0.6m seat bands on each cross-side, minimum raw 4.4m; hall elsewhere 3.2m. Fixed grid: guarantee all inside clear rects column-free, not furniture/detail compliance.'))
def widths(m,R,p,o,control):
 pitch=round(control['pitch']*10)
 H={h['name'] for g in o['groups'] for h in g['hubs']}
 for k in H|{a['id'] for a in o['centres']}:
  b=R[k];need=44 if k in H and k in p['rooms'] and p['rooms'][k]['kind']=='hall' else 32
  flags=[]
  for j in range(2):
   m.add(b[j+2]-b[j]>=need)
   # Clear rectangle [lo+.1,hi-.1] must lie between fixed column strips (each +/-.18m).
   # Both coordinates are exact dm; require lo%pitch >= 1, hi<=next grid -1.
   rem=m.new_int_var(0,pitch-1,k+'/clear_phase'+str(j));m.add_modulo_equality(rem,b[j],pitch)
   q=m.new_bool_var(k+'/column_free_axis'+str(j));m.add(rem>=1).only_enforce_if(q);m.add(rem+b[j+2]-b[j]<=pitch-1).only_enforce_if(q);flags.append(q)
  m.add_bool_or(flags)
 return H
def faces(m,R,o,style):
 # Explicit free four-face contact; count occupied sides, not orientations/positions.
 for g in o['groups']:
  if g['name'] not in ('A','B'):continue
  for h in g['hubs']:
   a=R[h['name']];rows=[[] for _ in range(4)]
   for k in h['rooms']:
    b=R[k];fs=[]
    for i in range(4):
     q=m.new_bool_var(k+'/free_face'+str(i));j=1-i%2
     m.add(b[i]==a[(i+2)%4]).only_enforce_if(q)
     m.add(a[j]+19<=b[j+2]).only_enforce_if(q);m.add(b[j]+19<=a[j+2]).only_enforce_if(q)
     fs.append(q);rows[i].append(q)
    m.add_exactly_one(fs)
   occ=[]
   for i,row in enumerate(rows):
    q=m.new_bool_var(h['name']+'/used'+str(i));m.add(sum(row)>=1).only_enforce_if(q);m.add(sum(row)==0).only_enforce_if(q.Not());occ.append(q)
    if style=='adjacent_face':m.add(sum(row)>=2).only_enforce_if(q)
   if style=='three_face':m.add(sum(occ)>=3)
   else:
    m.add(sum(occ)==2);m.add(occ[0]+occ[2]<=1);m.add(occ[1]+occ[3]<=1)
def initbuild(p,o,control,ref,trial,style,locked=None):
 m,R,origin,G=C.BASE_BUILD(p,o,control,ref,trial,'generic',None)
 widths(m,R,p,o,control);faces(m,R,o,trial['form'])
 # retain only original room hints, they are not fixed. Net room caps conservative in first phase.
 for k,r in p['rooms'].items():
  b=R[k];net=m.new_int_var(0,1000000,k+'/rawcap');m.add_multiplication_equality(net,[b[2]-b[0]-2,b[3]-b[1]-2]);m.add(net<=math.floor(r['cap']*100))
 return m,R,origin,G
def refinebuild(p,o,control,ref,trial,style,locked=None):
 m,R,origin,G=CS.col_safe_build(p,o,control,ref,trial,style,locked)
 widths(m,R,p,o,control);faces(m,R,o,trial['form'])
 return m,R,origin,G
def audit(p,o,pl):
 H={h['name'] for g in o['groups'] for h in g['hubs']};rows={}
 for k in sorted(H|{c['id'] for c in o['centres']}):
  z='$hall' if k=='FOY' else k;b=pl['boxes'][z];dims=[b[j+2]-b[j]-.2 for j in range(2)]
  seats=.6 if k in H and k in p['rooms'] and p['rooms'][k]['kind']=='hall' else 0
  clear=box(b[0]+.1,b[1]+.1,b[2]-.1,b[3]-.1)
  posts=[(x,y) for x,y in pl['columns'] if clear.intersection(box(x-.18,y-.18,x+.18,y+.18)).area>1e-8]
  available=min(dims)-2*seats
  assert not posts and available>=3-1e-6,(k,posts,available)
  rows[k]=dict(wall_clear_m=[round(x,3) for x in dims],seat_bands_m_each=seats,continuous_clear_core_m=round(available,3),actual_intersecting_posts=len(posts))
 sides={}
 for k,h in pl['access'].items():
  a,b=pl['boxes'][k],pl['boxes'][h]
  i=next(i for i in range(4) if abs(a[i]-b[(i+2)%4])<1e-6 and min(a[3-i%2],b[3-i%2])-max(a[1-i%2],b[1-i%2])>0)
  sides.setdefault(h,Counter())[i]+=1
 return dict(widths=rows,actual_faces={k:dict(v) for k,v in sides.items()})
# Preserve layout validation and actual opening generation; only add width veto independent of constraint.
def initial_adapter(ref,trial):
 env=dict(V.solver_adapter.__globals__);env['build']=initbuild;env['audit']=audit
 src=pyinspect.getsource(V.solver_adapter).replace('e=enclosure(plan);groups=defaultdict(list)','audit(p,o,plan);e=enclosure(plan);groups=defaultdict(list)').replace('for obj,vals in pool.samples[::-1][:24]:','for obj,vals in pool.samples[::-1][:64]+pool.samples[:4]:')
 exec(compile(src,'<free-faces>','exec'),env)
 return env['solver_adapter'](ref,trial,'generic',45)
def refined_adapter(ref,trial):
 env=dict(C.ENV);env['build']=refinebuild;env['audit']=audit
 src=C.S.replace('e=enclosure(plan);groups=defaultdict(list)','audit(p,o,plan);e=enclosure(plan);groups=defaultdict(list)')
 # Preserve all original constraints, but don't hardwire the old chain-specific overlap threshold.
 old=C.BASE_BUILD
 def base(p,o,control,ref,trial,style,locked=None):return old(p,o,control,ref,trial,'generic',locked)
 exec(compile(src,'<free-faces-and-cell-complex>','exec'),env)
 return env['solver_adapter'](ref,trial,'complex_adaptive',45)
def execute(shape,form,seed):
 name=f'{shape}_{form}_{seed}';ref=read(P5/f'{shape}_complex_adaptive.json');warm=ref['study']['trials'][0]['plan'];p=copy.deepcopy(TASK);trial=V.contract(shape);trial['form']=form;trial['mode_name']=shape;trial['intent']['cell_complex']=dict(line_index_radius=1,line_radius_dm=25);o=trial['proposal'];control=copy.deepcopy(ref['study']['trials'][0]['control']);control['seed']=seed
 # avoid importing/writing prior pressure.py output beyond its existing immutable protocol.
 out=dict(scenario=[shape,form,seed],contract=trial,reference_plan=warm)
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys}
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='unchanged topology; free faces'),get);assert org['intent']==ref['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(sk,'solve',initial_adapter(warm,trial)):
   study=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='independent free face CP'),get)
  out['initial']=study;write(name+'.json',out)
  t=study['trials'][0]
  if t['errors']:raise RuntimeError(str(t['errors']))
  pl=t['plan'];out['initial_width']=audit(p,org['intent'],pl)
  print('INITIAL ACCEPTED',name,out['initial_width'],flush=True)
  old=C.BASE_BUILD
  def base(p,o,control,ref,trial,style,locked=None):return old(p,o,control,ref,trial,'generic',locked)
  with patch.object(C,'BASE_BUILD',base),patch.object(sk,'solve',refined_adapter(pl,trial)):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='shared cells plus free-face constraints'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:raise RuntimeError(str(t['errors']))
  final=t['plan'];q=measure(p,org['intent'],final);paths,errs=journeys(p,org['intent'],final);rel=link_report(org['intent'],final);en=enclosure(final)
  dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
  assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved']);assert warm['access']==final['access'] and dp(warm)==dp(final);assert en['unassigned_m2']<=.001 and not en['wall_cavities_m2']
  proof=next(z['cell_complex'] for tr in t['trace'] for z in tr['tested'] if z.get('plan_id')==q['plan_id'])
  out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=en,width=audit(p,org['intent'],final),cell_complex=proof)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 write(name+'.json',out);print('RESULT',name,out.get('errors','PASS'),flush=True)
if __name__=='__main__':
 import concurrent.futures
 for a in SPEC:
  print('START',a,flush=True);execute(*a)

