import sys,json,math,itertools,hashlib,time
from pathlib import Path
from collections import defaultdict,Counter
P=Path(__file__).resolve().parent;ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from tools.group_brief import PROJECT,BRIEF,ORG,STUDY,FLOOR,make
from tools.spatial_design import organize
from tools.group_design import generate
from layout_engine.validation import measure,fingerprint
from layout_engine.relations import link_report
from layout_engine.structure import network
from layout_engine.boundaries import enclosure
from layout_engine.coordination import movements
from layout_engine.journeys import journeys
from tools.organization11 import routes
import networkx as nx
read=lambda x:json.loads(x.read_text(encoding='utf8'))
write=lambda n,x:(P/n).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
prior=read(P.parent/'local-prior-v1/history.json')
stats={tuple(x['types']):(x['score'],x['sources'],x['support']) for x in prior['statistics']}
default=prior['global_prior']
def pair(a,b):return tuple(sorted((a,b)))
# Clinical core services provided by synthetic commission, shared allocation intentionally unresolved.
def project(name):
 R={};G={};F={}
 def add(k,n,kind,area,group=None,allowed=None):
  R[k]=dict(name=n,kind=kind,area=area,cap=round(area*1.55+3,2),short=3.0 if kind not in ['storage','toilet'] else 2.4,service=group or 'shared',zone='unknown',scope='outpatient')
  if group:G.setdefault(group,[]).append(k)
  else:F[k]=allowed
 for g,title,kinds in [('A','门诊',['consultation','consultation','consultation','treatment','examination']),('B','医技',['imaging','imaging','examination','laboratory','patient_preparation']),('C','治疗护理',['treatment','observation','nurse_station','medication_preparation','rehabilitation'])]:
  add(g+'0',title+'候诊','hall',30,g)
  for j,k in enumerate(kinds,1):
   add(g+str(j),title+{'consultation':'诊室','treatment':'治疗室','examination':'检查室','imaging':'影像检查','laboratory':'检验室','patient_preparation':'准备室','observation':'观察室','nurse_station':'护士站','medication_preparation':'配药间','rehabilitation':'康复室'}[k]+str(j),k,{'imaging':22,'observation':20,'laboratory':18,'nurse_station':14,'medication_preparation':12}.get(k,15),g)
  if name=='caseB':add(g+'6',title+'辅助用房','auxiliary_room',12,g)
 for j,(n,k,a) in enumerate([('分诊咨询','triage',13),('公共卫生间','toilet',10),('挂号收费','registration',15),('患者服务','service',12)],1):
  add('P'+str(j),n,k,a,'P')
 add('F1','共享检查室','examination',16,None,['A','B'])
 add('F2','共享治疗室','treatment',16,None,['A','C'])
 assert len(R) in [24,27]
 def polygon(x,y,w,h):return dict(exterior=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]],holes=[])
 site=dict(units='m',boundary=dict(polygon=polygon(0,0,76,58)),buildable_areas=[dict(polygon=polygon(2,2,72,54))],entrance_anchors=[dict(id='main',point=[38,0]),dict(id='staff',point=[76,39]),dict(id='waste',point=[0,39])])
 trips=[dict(id='T1',role='patient',gate='main',stops=['@','P1','A0','A1','B0','B1','C0','C1','@']),dict(id='T2',role='patient',gate='main',stops=['@','P3','A0','A2','F1','@']),dict(id='T3',role='patient',gate='main',stops=['@','B0','B3','C0','F2','@']),dict(id='T4',role='staff',gate='staff',stops=['@','C3','B4','C4','@']),dict(id='T5',role='patient',gate='main',stops=['@','P2','A0','A3','@'])]
 return dict(rooms=R,layout_site=site,trips=trips,services={g:{} for g in G},minimum_lobby=35),G,F
def candidates(p,G,F):
 R=p['rooms'];ids=sorted(R);allrows=[]
 for a,b in itertools.combinations(ids,2):
  x,y=R[a],R[b];v=stats.get(pair(x['kind'],y['kind']),(default,0,0))
  cat='public' if 'hall' in [x['kind'],y['kind']] or x['service']=='P' or y['service']=='P' else 'same' if x['service']==y['service']!='shared' else 'cross'
  allrows.append(dict(a=a,b=b,score=v[0],n_sources=v[1],support=v[2],category=cat,candidate_only=True))
 ranks={}
 for a in ids:
  es=sorted([r for r in allrows if a in [r['a'],r['b']]],key=lambda r:(-r['score'],hashlib.sha256((r['a']+'|'+r['b']).encode()).hexdigest()))
  ranks[a]={pair(r['a'],r['b']):i+1 for i,r in enumerate(es)}
 for r in allrows:r['rrf']=sum(1/(5+ranks[x][pair(r['a'],r['b'])]) for x in [r['a'],r['b']])
 o=sorted(allrows,key=lambda r:-r['rrf']);B=min(4*len(ids),len(o));sel=o[:int(.8*B)];q,rem=divmod(B-len(sel),3)
 for i,c in enumerate(['public','same','cross']):
  sel.extend([r for r in o if r not in sel and r['category']==c][:q+(i<rem)])
 sel.extend([r for r in o if r not in sel][:B-len(sel)])
 return dict(model='fold0_source_balanced_Frequency',candidate_budget=B,candidates=[dict(r,from_id=r['a'],to_id=r['b'],logit=r['score']) for r in sel])
def enumerate_concepts(p,G,F,pred):
 # Generic search space: allowed shared assignments and 2/3-node connected public skeletons.
 # Clinical cores cannot change service; all physical room IDs exactly once.
 R=p['rooms'];lookup={pair(r['a'],r['b']):r for r in pred['candidates']}
 res=[]
 for owner_tuple in itertools.product(*(F[k] for k in F)):
  groups={g:list(v) for g,v in G.items()}
  for k,g in zip(F,owner_tuple):groups[g].append(k)
  owner={k:g for g,vs in groups.items() for k in vs}
  for links in [[['FOY','H1']],[['FOY','H1'],['FOY','H2']],[['FOY','H1'],['H1','H2']],[['FOY','H1'],['FOY','H2'],['H1','H2']]]:
   centres=sorted(set(sum(links,[]))); graph=nx.Graph(links)
   for loc in itertools.product(centres,repeat=3):
    attach=dict(zip(['A','B','C'],loc))|{'P':'FOY'}
    if set(attach.values())!=set(centres):continue
    # Group balance and explicit patient cross-service flow distance. Same for both modes.
    dist=lambda a,b:nx.shortest_path_length(graph,attach[a],attach[b])
    balance=(max(len(groups[g]) for g in ['A','B','C'])-min(len(groups[g]) for g in ['A','B','C']))/4
    moves=[dist(owner[a],owner[b]) for t in p['trips'] for a,b in itertools.pairwise([k for k in t['stops'] if k!='@'])]
    base=0.3*balance+0.12*np.mean(moves)+0.08*(len(centres)-2)+0.04*(len(links)-len(centres)+1)
    # Priors are evidence of soft grouping/near potential, not direct access targets.
    # Average support-adjusted selected edge weights, penalty for separation across public nodes.
    weighted=[]
    for r in lookup.values():
     a,b=r['a'],r['b'];g,h=owner[a],owner[b]
     if r['n_sources']<3:continue
     if g==h:distance=0
     else:distance=1+dist(g,h)
     weighted.append((r['score']*min(1,r['n_sources']/10),distance))
    soft=sum(w*d for w,d in weighted)/max(1e-9,sum(w for w,d in weighted))
    total=base+0.8*soft
    units=[]
    for g,vs in groups.items():
     hub=g+'0' if g!='P' else 'PUB'
     units.append(dict(group=g,name=hub,to=attach[g],rooms=[k for k in vs if k!=hub]))
    # Public geometry alternatives: actual planning nodes; not added as room candidates.
    cc=[dict(id=k,title='入口大厅' if k=='FOY' else '共享公共交通中心'+k[-1],use='hall' if k=='FOY' else 'street',area=35 if k=='FOY' else 32) for k in centres]
    intent=dict(units=units,direct=[],main='main',staff='staff',waste='waste',entries={},staff_at='C0',waste_at='B0',centres=cc,links=links,court_at='',adopt=[],reject=[],allow=[],forbid=[],work_doors={})
    structur=dict(public=centres,root_degree=graph.degree('FOY'),edges=links,cycle_rank=len(links)-len(centres)+1,attachment=attach,flex_assignment=dict(zip(F,owner_tuple)))
    res.append(dict(id=fingerprint(structur)[:12],structure=structur,intent=intent,base=float(base),prior_cost=float(soft),combined=float(total)))
 return res
import numpy as np
CONTROL=dict(axes={},bias={},depth=4.5,pitch=7.5,clearance=3.6,court=6,seed=42)
def structural_key(r):
 s=r['structure'];return (len(s['public']),s['root_degree'],s['cycle_rank'],tuple(sorted(s['flex_assignment'].items())))
def choices(res,mode):
 score='base' if mode=='baseline' else 'combined'
 # Top two structurally distinct proposals, no outer geometry tuning.
 order=sorted(res,key=lambda r:(r[score],r['id']))
 first=order[0];second=next(x for x in order if structural_key(x)!=structural_key(first))
 return [first,second]
def evaluate(p,pred,proposal,mode):
 start=time.monotonic();i=proposal['intent'];data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=pred if mode=='prior' else None)),FLOOR:(0,None),STUDY:(0,None),ORG:(0,None)}
 def get(keys):return {k:data[k] for k in keys}
 out=dict(proposal=proposal,mode=mode,controls=CONTROL,problem_sha=fingerprint(p))
 try:
  org=organize(dict(brief_revision=1,intent=i,decision='offline deterministic proposal'),get);data[ORG]=(1,org);out['topology']=org
  study=generate(dict(organization_revision=1,edit_revision=0,controls=[CONTROL],decision='offline actual layout'),get);out['study']=study
  t=study['trials'][0]
  if t['errors']:out['errors']=t['errors']
  else:
   pl=t['plan'];q=measure(p,org['intent'],pl);paths,errors=journeys(p,org['intent'],pl);links=link_report(org['intent'],pl);g=network(pl);e=enclosure(pl)
   assert not q['errors'] and not errors
   out['readback']=dict(check=q,paths=paths,link_report=links,public_graph=dict(nodes=sorted(g.nodes),edges=sorted([sorted(x) for x in g.edges]),cycles=len(nx.cycle_basis(g))),unassigned_m2=e['unassigned_m2'],axis_holes=e['axis_holes'],movements=movements(p['rooms'],paths))
 except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
 out['seconds']=round(time.monotonic()-start,3)
 return out
if __name__=='__main__':
 for name in ['caseA','caseB']:
  p,G,F=project(name);pred=candidates(p,G,F);res=enumerate_concepts(p,G,F,pred)
  write(name+'_input.json',dict(problem=p,explicit_groups=G,flexible_assignments=F,prediction=pred,history_sha=fingerprint(prior),proposals=res))
  for mode in ['baseline','prior']:
   for j,r in enumerate(choices(res,mode),1):
    print('START',name,mode,j,r['structure'],r['base'],r['combined'],flush=True)
    z=evaluate(p,pred,r,mode);write(f'{name}_{mode}_{j}.json',z)
    print('DONE',name,mode,j,z.get('errors','PASS'),z['seconds'],flush=True)

