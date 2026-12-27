"""Same archived 46-room brief, executable alternative public organization concepts, one actual layer_search solver."""
from pathlib import Path
import sys,json,copy,time,hashlib,itertools,os
from collections import Counter
from unittest.mock import patch
import networkx as nx
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from layout_engine.validation import measure,fingerprint
from layout_engine.programme_area import effective
from layout_engine.traffic import validate_graph
from layout_engine.form_intent import formulate,public_network
from layout_engine.floor_concept import compile_mass,failures
from layout_engine.boundaries import enclosure
from layout_engine import layer_search
from layout_engine.openings import common
from shapely.geometry import box
from shapely.ops import unary_union
read=lambda p:json.loads(p.read_text(encoding='utf-8-sig'))
write=lambda p,d:p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
SRC=ROOT/'workspace/acceptance/06-1223/medium';P0=read(SRC/'input.json')['project'];OLD=read(SRC/'layout-replay.json')['study'];O=OLD['intent'];BASE=OLD['trials'][0]
PUBLIC=set(O['concept']['hierarchy'])
BASE_EDGES=[(e['a'],e['b']) for e in O['graph']['relations'] if e['type']=='open' and e['a'] in PUBLIC and e['b'] in PUBLIC]
CONCEPTS={
 'module':dict(label='pure module regenerated baseline',edges=BASE_EDGES,form={},outline='axial',rank={'arrive':0,'west':1,'east':1,'south':1,'ped':1,'treat':1}),
 'street':dict(label='medical street, arrival followed by continuous shared spine, separated local waiting',edges=[('arrive','west'),('west','south'),('south','east'),('east','ped'),('east','treat')],outline='axial',rank={'arrive':0,'west':0,'south':0,'east':0,'ped':1,'treat':1},form=dict(axes={'west':[0,1.0],'south':[0,1.0],'east':[0,1.0]},before=[['arrive','west',0],['west','south',0],['south','east',0]])),
 'central':dict(label='compact distribution hall, three-way service dispersal and separate local waiting',edges=BASE_EDGES,outline='compact',rank={'arrive':0,'west':1,'east':1,'south':1,'ped':1,'treat':1},form=dict(before=[['arrive','east',0],['south','arrive',1],['arrive','ped',1]]),central_aspect=1.65),
 'court':dict(label='true exterior court surrounded by four public routes and two connected centers',edges=[('arrive','west'),('west','south'),('south','east'),('east','arrive'),('arrive','ped'),('east','treat')],outline='perimeter',rank={'arrive':0,'west':1,'east':0,'south':1,'ped':1,'treat':1},form=dict(court=dict(fronts=['arrive','west','south','east'],min=7.6,max=9.5)))}
CONTROL=dict(seed=11,local=.26,rounds=4,stretch=1,clearance=3.2,pitch=7.8,macro=3,wall_repair=True,estimate_groups=False,**{"global":3})
def frozen_edges(g):return [e for e in g['relations'] if not(e['type']=='open' and e['a'] in PUBLIC and e['b'] in PUBLIC)]
def setup(name):
 s=CONCEPTS[name];g=copy.deepcopy(O['graph']);sizes=copy.deepcopy(O['sizes']);c=copy.deepcopy(O['concept']);c['outline']=s['outline'];c['hierarchy']=s['rank'];c['orientation']={};c['min_length']={};c['clear_span']=sorted(PUBLIC)
 # Same task safety and area policy across alternatives. Width of public route is newly strengthened geometric field not clinical graph rewrite.
 for k,v in g['nodes'].items():
  if v.get('kind')=='waiting':sizes[k]['short']=max(sizes[k]['short'],4.2)
  elif v.get('transit'):
   req=2.4 if v['group']=='back' or k.startswith('_staff') else 3.0
   sizes[k]['short']=max(sizes[k]['short'],req)
 for k in PUBLIC:sizes[k]['short']=max(sizes[k]['short'],3.0)
 # Lobby demand remains 69 m2 soft in original policy; alternate central form sets compact proportion,
 # no per-room locations, uniform public planning target included across all arms.
 if name=='central':sizes['arrive']['aspect']=s['central_aspect'];sizes['arrive']['short']=max(6.0,sizes['arrive']['short'])
 if name!='module':
  g['relations']=frozen_edges(g)
  for i,(a,b) in enumerate(s['edges']):
   g['relations'].append(dict(id=f'concept/{name}/{i+1}',a=a,b=b,type='open',width=2.4,level='must',roles=['patient','staff'],source='researcher_design_concept',basis='public organization alternative, not clinical room requirement'))
 else:
  for e in g['relations']:
   if e['type']=='open' and e['a'] in PUBLIC and e['b'] in PUBLIC:e['width']=max(2.4,e.get('width',1.8))
 assert frozen_edges(g)==frozen_edges(O['graph'])
 assert set(g['nodes'])==set(O['graph']['nodes']);assert len(P0['rooms'])==46
 validate_graph(g)
 d=dict(graph=g,sizes=sizes,concept=c,internal=O['internal'],area_policy=O['area_policy'],effective=effective(P0,O['area_policy']),preference=O['review'],main=O['gates']['main'],gates=O['gates'])
 if s['form']:d=formulate(d,s['form'])
 compile_mass(d['graph'],d['sizes'],d['concept'])
 return d
def actual_concept(name,d,plan):
 g=d['graph'];b=plan['boxes'];pnet=nx.Graph();pnet.add_nodes_from(PUBLIC)
 for z in plan['doors']:
  if z['a'] in PUBLIC and z['b'] in PUBLIC and z['kind'] in ('door','open') and 'patient' in z['roles']:pnet.add_edge(z['a'],z['b'])
 wanted=public_network(g);edges=lambda x:sorted(sorted(e) for e in x.edges)
 # Actual geometry, not labels: public axes, area, aspect, arrival directions, court from actual plan.
 arr=b['arrive'];area=(arr[2]-arr[0])*(arr[3]-arr[1]);ratio=max(arr[2]-arr[0],arr[3]-arr[1])/min(arr[2]-arr[0],arr[3]-arr[1])
 sides={}
 for k in pnet['arrive']:
  z=b[k];sides[k]=next(i for i in range(4) if abs(arr[i]-z[(i+2)%4])<1e-5 and min(arr[3-i%2],z[3-i%2])-max(arr[1-i%2],z[1-i%2])>0)
 courts=plan.get('courts',[]);fail=list(failures(d['concept'],plan,g))
 return dict(expected_public_edges=edges(wanted),actual_public_edges=edges(pnet),public_graph_match=edges(wanted)==edges(pnet),cycles=len(nx.cycle_basis(pnet)),max_public_degree=max(dict(pnet.degree).values()),arrival_area=round(area,3),arrival_aspect=round(ratio,3),arrival_actual_sides=sides,actual_courts=courts,form_errors=fail,actual_room_count=len(set(P0['rooms'])&set(b)),actual_space_count=len(b),public_open_widths=[z['width'] for z in plan['doors'] if z['a'] in PUBLIC and z['b'] in PUBLIC and z['kind']=='open'])
def run(name):
 outdir=P/name;outdir.mkdir(exist_ok=True);d=setup(name);write(outdir/'contract.json',dict(schema='v9.concept/1',source='research assistant/human-authored architectural concept; no paid model',task_source=str(SRC.relative_to(ROOT)),task_hash=fingerprint(P0),geometry_source='none for solver; archived generated floor only baseline comparison',task=P0,concept=CONCEPTS[name],compiled=d,control=CONTROL,changed_public_edges=dict(original=BASE_EDGES,proposed=CONCEPTS[name]['edges']),all_nonpublic_hard_relations_unchanged=True))
 progress=[];n=0
 def log(stage,value):
  nonlocal n
  n+=1;write(outdir/f'{n:03}_{stage}.json',value);progress.append(dict(stage=stage,status=value.get('status') if isinstance(value,dict) else None));write(outdir/'progress.json',progress);print(name,stage,progress[-1]['status'],flush=True)
 old_res=layer_search.reserve;old_local=layer_search.local_options;old_coord=layer_search.coordinate;old_assess=layer_search.assess
 def reserve(*a,**kw):
  q,u=old_res(*a,**kw);log('macro',q);return q,u
 def local(*a,**kw):
  q,stats=old_local(*a,**kw);log('local_stats',stats);return q,stats
 def coord(*a,**kw):
  q=old_coord(*a,**kw);log('coordinate',q);return q
 def assess(*a,**kw):
  q,t=old_assess(*a,**kw);log('assessment',dict(errors=q.get('errors'),plan=q.get('plan'),gaps=q.get('gaps'),trace=t));return q,t
 started=time.monotonic()
 try:
  with patch.object(layer_search,'reserve',reserve),patch.object(layer_search,'local_options',local),patch.object(layer_search,'coordinate',coord),patch.object(layer_search,'assess',assess):
   result=layer_search.solve(P0,d,copy.deepcopy(CONTROL))
  out=dict(name=name,seconds=round(time.monotonic()-started,2),result=result)
  if not result['errors']:
   pl=result['plan'];q=measure(P0,result['intent'],pl);out['readback']=dict(check=q,concept=actual_concept(name,d,pl),enclosure=enclosure(pl))
   assert not q['errors']
 except Exception as exc:out=dict(name=name,seconds=round(time.monotonic()-started,2),errors=[type(exc).__name__+': '+str(exc)])
 write(outdir/'result.json',out);print('RESULT',name,out.get('errors',out.get('result',{}).get('errors')),flush=True)
if __name__=='__main__':
 write(P/'protocol.json',dict(task='existing 46-room 06-1223 medium',task_sha=fingerprint(P0),concepts=CONCEPTS,control=CONTROL,hard='same nonpublic graph edges, all 46 rooms, area planning policy and four entrance anchors, same public opening width; no coordinate hints from final historical plan',baseline='module rerun + original archived legal readback',scope='researcher-authored executable concept; not production agent autonomous, no new cost'))
 run(sys.argv[1])

