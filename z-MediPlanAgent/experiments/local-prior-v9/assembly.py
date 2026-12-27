"""Stage 2: same actual local inventory across concept arms; solve whole-floor coordinates without a blocking macro reservation."""
from pathlib import Path
import sys,json,copy,time
from collections import Counter
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
import concepts as C
from layout_engine.coordination_graph import coordinate
from layout_engine.floor_concept import structural_limits,compile_mass
from layout_engine.floor_policy import support_span
from layout_engine.form_intent import formulate
from layout_engine.layer_search import assess
from layout_engine.validation import measure
from layout_engine.boundaries import enclosure
from layout_engine.openings import common
from shapely import box,union_all
import networkx as nx
POOL=C.read(P/'local_pool.json');CONTROL=copy.deepcopy(C.CONTROL);CONTROL.update(global_budget=6,turns=2)
def setup(name):
 d=C.setup(name)
 # Shared local pool uses original frozen area minima and existing validated local geometry; strict width remains independent final screen.
 # Overall public/back geometry itself is still solved with strengthened openings and functional public minimum dimensions.
 for k in d['sizes']:
  if d['graph']['nodes'][k]['group'] not in ('public','back'):d['sizes'][k]=copy.deepcopy(C.O['sizes'][k])
 # Arrive space must be a real lobby rather than a hallway in all concepts; task original area target 69 remains common.
 d['sizes']['arrive']['area']=max(d['sizes']['arrive']['area'],69)
 return d
def run(name):
 folder=P/'assembly'/name;folder.mkdir(parents=True,exist_ok=True);d=setup(name);g=d['graph'];s=d['sizes'];c=d['concept'];p=d['effective'];_,_,units=compile_mass(g,s,c);assert units==POOL['units'];singles={u:ids[0] for u,ids in units.items() if len(ids)==1}
 working=g|dict(nodes={k:(v|dict(group='back') if k in singles.values() else v) for k,v in g['nodes'].items()})
 options={u:rows for u,rows in POOL['options'].items() if u not in singles}
 support={k:support_span(c['pitch']) for k,n in working['nodes'].items() if n['group'] in ('public','back')}
 C.write(folder/'contract.json',dict(source='same 39 local alternatives: 13 archived independently validated whole-floor local witnesses, 26 new local verified alternatives; no whole-floor poses/coordinate hints',compiled=d,control=CONTROL,global_public_network=C.CONCEPTS[name]['edges']))
 out=dict(name=name,events=[],source='global actual coordinate with same shared room-level local geometry candidates',scope='exploratory not strict width completion')
 start=time.monotonic();excluded=[]
 for turn in range(CONTROL['turns']):
  def guard(m,r):structural_limits(m,r,c)
  try:
   q=coordinate(p,working,s,options,budget=CONTROL['global_budget'],exact=False,seed=CONTROL['seed']+turn,excluded=excluded,clearance=0,constrain=guard,footprint=('assembly',None,support),reserve_search=True,report_time=True)
   event=dict(turn=turn,position=q);out['events'].append(event);C.write(folder/f'position_{turn}.json',q);print(name,'COORD',turn,q['status'],q.get('seconds'),len(q.get('boxes',{})),flush=True)
   if 'state' not in q:continue
   excluded.append(q['state'])
   row,trace=assess(p,g,s,c,q,CONTROL,CONTROL['seed']+turn);event['assessment']=row;event['repair']=trace
   print(name,'ASSESS',turn,row.get('errors'),flush=True)
   if row.get('plan'):
    intent=dict(version=g['version'],graph=g,sizes=s,concept=c,internal=d['internal'],area_policy=d['area_policy']);check=measure(C.P0,intent,row['plan']);event['check']=check
    if not row.get('errors') and not check['errors']:
     out['accepted']=turn;out['plan']=row['plan'];out['intent']=intent;out['readback']=C.actual_concept(name,d,row['plan']);break
  except Exception as exc:out['events'].append(dict(turn=turn,error=type(exc).__name__+': '+str(exc)));print(name,'ERROR',exc,flush=True)
  C.write(folder/'result.json',out)
 out['seconds']=round(time.monotonic()-start,3);C.write(folder/'result.json',out);print('RESULT',name,out.get('accepted'),flush=True)
if __name__=='__main__':run(sys.argv[1])
