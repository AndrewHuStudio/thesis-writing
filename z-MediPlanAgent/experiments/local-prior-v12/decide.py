"""Same deterministic topology organization policy for four arms; candidate scores are never direct doors."""
from pathlib import Path
import sys,json,copy,itertools
from collections import defaultdict,Counter
P=Path(__file__).resolve().parent;Z=P.parents[1];sys.path[:0]=[str(Z),str(P.parent/'local-prior-v9')]
import objective as O
from layout_engine.floor_concept import compile_mass,owner
from layout_engine.traffic import validate_graph
from layout_engine.form_intent import public_network
from layout_engine.validation import fingerprint
import networkx as nx
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,x:p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
d=O.prepare('central');project=O.C.P0;g=d['graph'];c=d['concept'];_,_,units=compile_mass(g,d['sizes'],c)
fronts=c['form']['fronts'];front_for={u:k for k,ls in fronts.items() for u in ls};room_for={k:owner(g,k) for k in project['rooms']};service={k:v['service'] for k,v in project['rooms'].items()};front_room={k:front_for.get(room_for[k]) for k in room_for}
# Use explicit task program group membership for organization; no model sees target coordinates or archived true edges.
plan=read(P/'inference.json');assert set(room_for)=={r['space_id'] for r in plan['nodes']}
arms=['baseline','Frequency','MLP','GCN'];possible=[('west','south'),*[(a,b) for a,b in itertools.permutations(('west','east','south'),2) if (a,b)!=('west','south')]]
clinical=[x for x in g['relations'] if not(x['type']=='open' and x['a'] in c['hierarchy'] and x['b'] in c['hierarchy'])]
oldnear={tuple(sorted(q)) for q in c['near']};allowed=set()
for a,b in itertools.combinations(sorted(front_for),2):
 if front_for[a]==front_for[b]:continue
 if not any(service.get(x)!=service.get(y) for x in units[a] for y in units[b] if x in service and y in service):continue
 q=tuple(sorted((a,b)))
 if q not in oldnear:allowed.add(q)
task_aff=Counter()
for trip in project['trips']:
 if trip['gate']!='main':continue
 for a,b in zip(trip['stops'],trip['stops'][1:]):
  if a in room_for and b in room_for:
   q=tuple(sorted((room_for[a],room_for[b])))
   if q in allowed:task_aff[q]+=1
out={}
for model in arms:
 scores=plan['models'].get(model,{}).get('selected',[]);selected={tuple(sorted((r['a'],r['b']))):r for r in scores}
 weights={q:(185-r['candidate_rank'])/184 for q,r in selected.items()}
 # Public branch assignment using aggregate candidate rank mass normalized by possible endpoint pairs.
 # Same feasible 3-arm concept for all, ped and treat attached to distinct arms; default v11 arrangement is tie-break.
 def strength(a,b):
  aa=[r for r,f in front_room.items() if f==a];bb=[r for r,f in front_room.items() if f==b]
  return sum(weights.get(tuple(sorted((x,y))),0.) for x in aa for y in bb)/max(1,len(aa)*len(bb))
 choices=[]
 for a,b in possible:
  v=strength('ped',a)+strength('treat',b)
  choices.append(dict(ped_parent=a,treat_parent=b,rank_affinity=v,per_branch=[strength('ped',a),strength('treat',b)]))
 # All baseline scores zero, stable default. No public link is direct from score; this is a designer-authored choice among legal alternatives.
 ix=max(range(len(choices)),key=lambda i:(choices[i]['rank_affinity'],-i));chosen=choices[ix]
 # Secondary group proximity: same four soft affinities and weight for every arm. Task-only transition counts
 # lead equally; candidate rank is an additional bounded tie/soft signal, never makes a room pair mandatory.
 affin=[]
 for u,v in sorted(allowed):
  aa=[k for k in units[u] if k in service];bb=[k for k in units[v] if k in service]
  mass=sum(weights.get(tuple(sorted((a,b))),0.) for a in aa for b in bb)/max(1,len(aa)*len(bb))
  task=float(task_aff[u,v]);affin.append(dict(a=u,b=v,task_transitions=task,rank_mass=mass,utility=task+mass))
 affin.sort(key=lambda z:(-z['utility'],z['a'],z['b']));near=affin[:4]
 dd=copy.deepcopy(d);gg=dd['graph'];cc=dd['concept']
 for e in gg['relations']:
  if e['id']=='concept/central/4':e['a']=chosen['ped_parent'];e['b']='ped';e['basis']='structure-independent soft aggregated candidate policy choice; not directly predicted access'
  if e['id']=='concept/central/5':e['a']=chosen['treat_parent'];e['b']='treat';e['basis']='structure-independent soft aggregated candidate policy choice; not directly predicted access'
 cc['near']+= [[r['a'],r['b']] for r in near]
 assert clinical==[x for x in gg['relations'] if not(x['type']=='open' and x['a'] in cc['hierarchy'] and x['b'] in cc['hierarchy'])]
 assert len(cc['near'])==len(c['near'])+4 and len(gg['nodes'])==60
 validate_graph(gg);net=public_network(gg);assert nx.is_tree(net) and net.degree('arrive')==3;compile_mass(gg,dd['sizes'],cc)
 decisions=[]
 for r in scores:
  a,b=r['a'],r['b'];q=tuple(sorted((room_for[a],room_for[b])));fa,fb=front_room[a],front_room[b];branch_contribution=({fa,fb}=={'ped',chosen['ped_parent']} or {fa,fb}=={'treat',chosen['treat_parent']})
  affinity_contribution=q in {tuple(sorted((z['a'],z['b']))) for z in near}
  decisions.append(dict(a=a,b=b,rank=r['candidate_rank'],model_score=r['probability'],group_pair=q,public_fronts=[fa,fb],accepted_soft_support=branch_contribution or affinity_contribution,role=('supports_chosen_public_branch' if branch_contribution else 'supports_soft_group_proximity' if affinity_contribution else 'not_chosen_or_no_eligible_public_group_pair'),direct_opening_created=False))
 result=dict(model=model,policy='6 same alternatives, rank-weighted normalized cross-front evidence, stable v11 tie-break; same four soft clinical group affinities task transitions+rank mass; no direct candidate becomes a hard opening',chosen=chosen,alternatives=choices,near_selected=near,affinity_alternatives=affin,candidate_receipts=decisions,public_edges=sorted(sorted(x) for x in net.edges),hard_relations_hash=fingerprint(clinical),topology_hash=fingerprint(gg),soft_contract_hash=fingerprint(cc),compiled=dd)
 out[model]=result
 print(model,chosen,[(r['a'],r['b'],round(r['utility'],3)) for r in near], 'candidate support',sum(r['accepted_soft_support'] for r in decisions),flush=True)
write(P/'decisions.json',out)
assert len({v['hard_relations_hash'] for v in out.values()})==1
