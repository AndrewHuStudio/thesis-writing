import sys,json,math,hashlib,copy,itertools
from pathlib import Path
from collections import defaultdict,Counter
P=Path(__file__).resolve().parent; ROOT=P.parents[1];sys.path.insert(0,str(ROOT))
from tools.group_brief import PROJECT,BRIEF,ORG,STUDY,FLOOR,make,organize
from tools.group_design import generate
from layout_engine.validation import measure,fingerprint
from PIL import Image,ImageDraw,ImageFont
import numpy as np
M=ROOT.parent/'m-MediGraph'; data=next(ROOT.parent.glob('p-*')); ORGDATA=data/'organization-eligibility-v1-20261225'/'full'
H=M/'experiments/design-hierarchical-prior-v1/output-v2/fold0'
read=lambda p:json.loads(p.read_text(encoding='utf8'))
write=lambda name,v:(P/name).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
fold=read(M/'experiments/organization-v1-training/run01/fold0/data.json')['sets']
groups={sid:g for g,ss in read(M/'datasets/splits.json')['source_groups'].items() for sid in ss}
def pair(a,b):return tuple(sorted((a,b)))
def fit():
 counts=defaultdict(Counter);acc=Counter()
 for sid in fold['train']:
  doc=read(ORGDATA/sid/'training-view.json');v=doc['views']['expanded_complete_candidate'];h=read(H/'train'/f'{sid}.json')
  assert h['split']=='train' and groups[sid] not in h['training_source_groups']
  for label,key in [(1,'positive_pairs'),(0,'negative_pairs')]:
   for a,b in v[key]:
    k=pair(h['rooms'][a]['type'],h['rooms'][b]['type']);counts[k][(groups[sid],label)]+=1;acc[label]+=1
 prior=acc[1]/sum(acc.values());res={}
 for k,c in counts.items():
  gs={g for g,l in c}
  if len(gs)>=3:
   vals=[(c[g,1]+2*prior)/(c[g,1]+c[g,0]+2) for g in gs]
   res[k]=(float(np.mean(vals)),len(gs),sum(c.values()))
 return prior,res
prior,stats=fit()
write('history.json',dict(fold=0,train=fold['train'],groups=sorted({groups[x] for x in fold['train']}),global_prior=prior,statistics=[dict(types=k,score=v[0],sources=v[1],support=v[2]) for k,v in stats.items()]))
# Explicit predesign program: two patient service pockets, roles and room areas, no observed case.
TASKS={
 'consultation':[('候诊A','hall',26,'A'),('诊室1','consultation',13,'A'),('诊室2','consultation',13,'A'),('治疗室','treatment',16,'A'),('候诊B','hall',24,'B'),('诊室3','consultation',13,'B'),('诊室4','consultation',13,'B'),('检查室','examination',16,'B')],
 'diagnostic':[('影像候诊','hall',26,'A'),('影像检查','imaging',22,'A'),('检查室','examination',16,'A'),('准备室','patient_preparation',12,'A'),('检验候诊','hall',24,'B'),('采样检查','examination',12,'B'),('检验室','laboratory',18,'B'),('治疗室','treatment',13,'B')],
 'nursing':[('护理候诊','hall',26,'A'),('观察室1','observation',20,'A'),('护士站','nurse_station',13,'A'),('治疗室1','treatment',14,'A'),('治疗候诊','hall',24,'B'),('治疗室2','treatment',14,'B'),('观察室2','observation',20,'B'),('康复室','rehabilitation',18,'B')]
}
def polygon(x,y,w,h):return dict(exterior=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]],holes=[])
def task(name,rows):
 rooms={f'R{i+1:02}':dict(name=nm,kind=k,area=a,short=2.8,cap=a*1.65,service=g) for i,(nm,k,a,g) in enumerate(rows)}
 site=dict(units='m',boundary=dict(polygon=polygon(0,0,42,32)),buildable_areas=[dict(polygon=polygon(1,1,40,30))],entrance_anchors=[dict(id='main',point=[21,0]),dict(id='staff',point=[42,16]),dict(id='waste',point=[0,16])])
 trips=[dict(id='T'+k,role='patient',gate='main',stops=['@',next(i for i,v in rooms.items() if v['service']==r['service'] and v['kind']=='hall'),k,'@']) for k,r in rooms.items() if r['kind'] not in ('hall','laboratory','nurse_station')]
 return dict(rooms=rooms,layout_site=site,trips=trips,services={'A':{},'B':{}})
def candidate(p):
 R=p['rooms'];ids=list(R);allrows=[]
 for a,b in itertools.combinations(ids,2):
  x,y=R[a],R[b];k=pair(x['kind'],y['kind']);v=stats.get(k,(prior,0,0))
  category='public' if 'hall' in k else 'same_program' if x['service']==y['service'] else 'cross_program'
  allrows.append(dict(a=a,b=b,score=v[0],n_sources=v[1],support=v[2],category=category,candidate_only=True))
 # rank both endpoints and 20% role quota, 4N. Stable tie key hash not ID adjacency.
 o=sorted(allrows,key=lambda r:(-r['score'],hashlib.sha256((r['a']+'|'+r['b']).encode()).hexdigest()))
 ranks=defaultdict(dict)
 for k in ids:
  for i,r in enumerate([r for r in o if k in [r['a'],r['b']]],1):ranks[k][pair(r['a'],r['b'])]=i
 for r in o:
  k=pair(r['a'],r['b']);a,b=r['a'],r['b'];r['rrf']=1/(5+ranks[a][k])+1/(5+ranks[b][k])
 o.sort(key=lambda r:-r['rrf'])
 B=min(2*len(ids),len(o));sel=o[:int(.8*B)];q,rem=divmod(B-len(sel),3)
 for i,c in enumerate(['public','same_program','cross_program']):
  sel.extend([r for r in o if r not in sel and r['category']==c][:q+(i<rem)])
 sel.extend([r for r in o if r not in sel][:B-len(sel)])
 return dict(method='fold0_source_balanced_Frequency',candidate_budget=B,candidates=sel,all_scores=o)
def intent(p,pred=None):
 R=p['rooms'];hs=[]
 for g in ['A','B']:
  h=next(k for k,r in R.items() if r['service']==g and r['kind']=='hall')
  mem=[k for k,r in R.items() if r['service']==g and k!=h]
  if pred:
   lookup={pair(r['a'],r['b']):r['rrf'] for r in pred['candidates']}
   # Soft order only: choose highest evidence near waiting, then adjacent evidence.
   cur=h;remaining=mem.copy();mem=[]
   while remaining:
    k=max(remaining,key=lambda k:(lookup.get(pair(cur,k),0),lookup.get(pair(h,k),0),-remaining.index(k)))
    mem.append(k);remaining.remove(k);cur=k
  hs.append(dict(name=h,rooms=mem))
 return dict(groups=[dict(name='local',hubs=hs)],direct=[],near=[],first='local',main='main',staff='staff',waste='waste',entries={},secondary=[])
control=dict(order=['local'],breadth=45,link=3.2,pitch=7.5,depth=4.8,weight=2)
# Real Topology organize + Layout generation tools, no LLM.
results={}
for name,rows in TASKS.items():
 p=task(name,rows);pred=candidate(p);results[name]={}
 for mode in ['baseline','prior']:
  i=intent(p,pred if mode=='prior' else None)
  data={PROJECT:(1,p),BRIEF:(1,make({PROJECT:1},problem=p,prediction=pred if mode=='prior' else None)),FLOOR:(0,None),STUDY:(0,None)}
  def get(keys):return {k:data[k] for k in keys}
  out=dict(problem=p,pred=pred if mode=='prior' else None,organization=i,controls=control)
  try:
   org=organize(dict(brief_revision=1,intent=i,decision='offline deterministic response'),get);data[ORG]=(1,org)
   out['topology']=org
   g=generate(dict(organization_revision=1,edit_revision=0,controls=[control],decision='offline paired trial'),get)
   out['study']=g;t=g['trials'][0]
   if not t['errors']:
    out['readback']=measure(p,i,t['plan']);assert not out['readback']['errors']
   else:out['errors']=t['errors']
  except Exception as exc:out['errors']=[type(exc).__name__+': '+str(exc)]
  write(name+'_'+mode+'.json',out);results[name][mode]=out
  print(name,mode,out.get('errors','PASS'),flush=True)
write('summary.json',{name:{m:{'errors':v.get('errors',[]),'readback':v.get('readback'),'organization':v['organization'],'candidate_count':len((v['pred'] or {}).get('candidates',[]))} for m,v in d.items()} for name,d in results.items()})


