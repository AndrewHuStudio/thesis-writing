"""Independent deterministic replay of logged CP candidates; fixes audit import, no solver retuning."""
from pathlib import Path
import sys,json,copy
from collections import Counter,defaultdict
import joint as J
from joint import *
P=Path(__file__).resolve().parent;OUT=P/'replay';OUT.mkdir(exist_ok=True)
J.v6['audit'].__globals__['Counter']=Counter
def replay(r):
 old=r['study']['trials'][0]['trace'];trial=r['contract'];p=TASK;o=trial['proposal'];ref=read(P.parent/r['reference_file']);warm=r['reference_plan'];control=copy.deepcopy(ref['study']['trials'][0]['control']);control['seed']=r['scenario']['seed'];original_path=r['scenario']['id']+'.json'
 def solve(p,o,control,trace,alternatives=None):
  grp={k:g['name'] for g in o['groups'] for h in g['hubs'] for k in [h['name'],*h['rooms']]}
  samples=[x for tr in old for x in tr.get('tested',[]) if 'cell_complex' in x];t=dict(engine='deterministic_replay_of_original_CP_candidates',source=original_path,candidates=len(samples),tested=[]);trace.append(t);accepted=[];seen=set()
  for x in samples:
   cv=x['cell_complex'];vals=x['bounds'];q=dict(objective=x['objective'],cell_complex=cv,bounds=vals);t['tested'].append(q)
   try:
    pl=V.materialize(p,o,vals,cv['origin'],grp);pl=C.apply_reserved_court(pl,cv);detail(p,o,pl,control['pitch'],V.fixed_grid(p,pl,control['pitch']));resolve_exterior(p,pl)
    check=measure(p,o,pl);u,paths=V.inspect(p,o,pl);rel=link_report(o,pl);assert not check['errors'] and not u['errors'] and not any(rel[k] for k in ['missing','additional','forbidden','unapproved']),(check['errors'],u['errors'],rel)
    if check['plan_id'] in seen:continue
    seen.add(check['plan_id']);width=J.full_audit(p,o,pl);e=enclosure(pl);assert e['unassigned_m2']<=.001 and not e['wall_cavities_m2'],('residual',e['unassigned_m2'],e['wall_cavities_m2'])
    q.update(plan_id=check['plan_id'],width=width,unassigned=e['unassigned_m2']);rank=(sum(v.get('space')!=v.get('target') for v in pl['entries'].values()),x['objective'],len(e['short_steps']),u['journeys']['patient']['mean']);accepted.append((rank,pl))
   except Exception as exc:q['rejected']=[type(exc).__name__+': '+str(exc)]
  t['accepted']=len(accepted)
  if not accepted:raise Conflict('no independently verified original CP candidates')
  accepted.sort(key=lambda x:x[0])
  if alternatives is not None:alternatives.extend([z for _,z in accepted[1:3]])
  return accepted[0][1]
 data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 get=lambda keys:{k:data[k] for k in keys};out=dict(scenario=r['scenario'],contract=trial,reference_plan=warm,reference_file=r['reference_file'],raw_file=original_path,mode='replay of all original logged CP candidates, no solve')
 try:
  org=organize(dict(brief_revision=1,intent=o,decision='unchanged topology'),get);assert org['intent']==r['topology']['intent'];data[ORG]=(1,org);out['topology']=org
  with patch.object(J.inter,'connect',J.connect),patch.object(sk,'solve',solve):
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='deterministic logged candidate geometry replay'),get)
  out['study']=g;t=g['trials'][0]
  if t['errors']:raise RuntimeError(str(t['errors']))
  pl=t['plan'];q=measure(p,org['intent'],pl);paths,errs=journeys(p,org['intent'],pl);rel=link_report(org['intent'],pl);e=enclosure(pl)
  assert not q['errors'] and not errs and not any(rel[k] for k in ['missing','additional','forbidden','unapproved']);assert warm['access']==pl['access']
  dp=lambda z:sorted((tuple(sorted((d['a'],d['b']))),d['kind']) for d in z['doors'] if d['kind']!='entry')
  assert dp(warm)==dp(pl);assert e['unassigned_m2']<=.001 and not e['wall_cavities_m2']
  proof=next(z['cell_complex'] for tr in t['trace'] for z in tr['tested'] if z.get('plan_id')==q['plan_id'])
  out['readback']=dict(check=q,paths=paths,relation=rel,enclosure=e,width=J.full_audit(p,org['intent'],pl),cell_complex=proof)
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 (OUT/original_path).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8');print('REPLAY',original_path,out.get('errors','PASS'),flush=True)
if __name__=='__main__':
 for path in sorted(P.glob('*joint*.json')):
  if (OUT/path.name).exists():continue
  r=read(path)
  if 'study' in r:replay(r)
