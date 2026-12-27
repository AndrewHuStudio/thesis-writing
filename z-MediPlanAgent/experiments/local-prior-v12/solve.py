"""Four-arm v11 frozen solver wrapper, same phase/seed/budget. No new algorithmic geometry features."""
from pathlib import Path
import sys,json,inspect,copy,time,traceback
P=Path(__file__).resolve().parent;Z=P.parents[1];V11=P.parent/'local-prior-v11';V10=P.parent/'local-prior-v10'
sys.path[:0]=[str(V11),str(V10),str(P.parent/'local-prior-v9'),str(Z)]
import structure_first as S,joint_phase as J
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
def run(arm):
 folder=P/arm;folder.mkdir(exist_ok=True);decision=read(P/'decisions.json')[arm];phase=1;seed=43
 # Supply only the previously saved design-level choice, not any final geometry.
 S.P=folder
 old=S.O.prepare
 def prepare(name):return copy.deepcopy(decision['compiled'])
 S.O.prepare=prepare
 try:
  if not (folder/f'phase{phase}_seed{seed}'/'result.json').exists():S.run(phase,seed,False)
 finally:S.O.prepare=old
 stage=folder/f'phase{phase}_seed{seed}'/'result.json';r=read(stage)
 out=dict(arm=arm,phase=phase,seed=seed,source='exact v11 upstream structural phase and prior-agnostic solver, updated only topology soft decision input',stage_status=r.get('position',{}).get('status'))
 if not r.get('assessment',{}).get('plan'):
  out['failure']='upstream geometry unavailable';write(folder/'pipeline.json',out);return
 # Same v11 adaptive joint support solver, with original clear-span bug correction already applied.
 src=inspect.getsource(J.run)
 src=src.replace("a=(P.parent/'local-prior-v10'/'adaptive.py')","a=(V10/'adaptive.py')")
 src=src.replace("rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}","from layout_engine.floor_policy import span_limits,public_spans;span_limits(m,R,public_spans(C));rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}")
 src=src.replace("REF=rr['assessment']['plan'];e=", "REF=rr['assessment']['plan']|dict(courts=[]);e=");env=dict(J.__dict__);env.update(P=folder,V10=V10);exec(compile(src,'<v12-v11-joint>','exec'),env)
 try:env['run'](phase,seed)
 except Exception as ex:out['error_1']=str(ex)
 jpath=folder/f'joint_phase{phase}_{seed}.json'
 if not jpath.exists():write(folder/'pipeline.json',out);return
 first=read(jpath);out['joint_status']=first.get('status');out['joint_candidates']=len(first.get('candidates',[]))
 if not first.get('candidates'):write(folder/'pipeline.json',out);return
 # Same bounded v11 residual-generated cut continuation in each arm. Select only on true geometric residual/holes/shell,
 # not model scores. Two equal predefined 100s geometry stages, no per-arm tuning.
 src2=src.replace("REF=rr['assessment']['plan']|dict(courts=[]);e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))", """parent=read(P/'joint_phase1_43.json')
 def quality(v):
  r=U.enclosure(dict(boxes=v['boxes'],doors=[z|dict(kind='entry') for z in v['doors'] if z['kind']=='interface']))
  return (r['unassigned_m2']+sum(r['wall_cavities_m2']),r['axis_holes'],v['shell'])
 idx,prior=min(enumerate(parent['candidates']),key=lambda iv:quality(iv[1]))
 REF=rr['assessment']['plan']|dict(boxes=prior['boxes'],doors=prior['doors'],courts=[])
 e=U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface']))
 print('V12 SAME CUT',idx,e['unassigned_m2'],flush=True)""")
 src2=src2.replace("cfg=dict(id=f'joint_phase{phase}_{seed}',seed=seed,radius_dm=36,index_radius=2,seconds=100)","cfg=dict(id='continuation',phase=phase,seed=44,radius_dm=25,index_radius=2,seconds=100,parent_candidate=idx)")
 src2=src2.replace("src=src.replace(\"active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))\",\"active.update(raw)\")","")
 src2=src2.replace("span_limits(m,R,public_spans(C));rg=","span_limits(m,R,public_spans(C));add_recess_cuts(m,R,REF,U.enclosure(REF|dict(doors=[z|dict(kind='entry') for z in REF['doors'] if z['kind']=='interface'])));rg=")
 src2=src2.replace("square(m,xy,[x,y],39,'shift');m.add(sx==x)","pk=f'{x},{y}';m.add_hint(q,pk in prior['actual_columns']);m.add_hint(sx,round(prior['actual_columns'].get(pk,[x/10,y/10])[0]*10));m.add_hint(sy,round(prior['actual_columns'].get(pk,[x/10,y/10])[1]*10));square(m,xy,[x,y],39,'shift');m.add(sx==x)")
 # Identical generic v11 opposing wall cut, actual entry paths remain excluded from non-design residuals.
 def add_recess_cuts(m,R,ref,env):
  for z in env['voids']:
   a=z['bounds'];opts=[]
   for j in (0,1):
    t=1-j
    low=[k for k,r in ref['boxes'].items() if abs(r[j+2]-a[j])<1e-6 and min(r[t+2],a[t+2])-max(r[t],a[t])>1e-6]
    high=[k for k,r in ref['boxes'].items() if abs(r[j]-a[j+2])<1e-6 and min(r[t+2],a[t+2])-max(r[t],a[t])>1e-6]
    for u in low:
     for v in high:
      f=m.new_bool_var('recess_opposite_face_join');m.add(R[u][j+2]==R[v][j]).only_enforce_if(f);opts.append(f)
   if opts:m.add_bool_or(opts)
 env2=dict(J.__dict__);env2.update(P=folder,V10=V10,add_recess_cuts=add_recess_cuts);exec(compile(src2,'<v12-v11-recess-cut>','exec'),env2)
 try:env2['run'](phase,seed)
 except Exception as ex:out['error_2']=str(ex)
 second=folder/'continuation.json'
 if second.exists():
  x=read(second);out['continuation_status']=x.get('status');out['continuation_candidates']=len(x.get('candidates',[]))
 write(folder/'pipeline.json',out);print('DONE',arm,out,flush=True)
if __name__=='__main__':run(sys.argv[1])

