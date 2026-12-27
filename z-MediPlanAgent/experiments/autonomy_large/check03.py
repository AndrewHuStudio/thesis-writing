import sys,os,json,tempfile
from pathlib import Path
def offline(event,args):
 if event in {'socket.connect','socket.getaddrinfo','socket.sendto'}: raise PermissionError('offline')
sys.addaudithook(offline)
os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT='brief09',MEDIPLAN_HANDOFF_EXPERIMENT='decisions13',MEDIPLAN_ROOM_TARGETS='programme-area/1',LANGSMITH_TRACING='false',LANGCHAIN_TRACING_V2='false',LANGCHAIN_TRACING='false')
sys.path.insert(0,str(Path.cwd()))
from experiments.campus.campaign09 import programme
from mediplan import main,mediplan,load_prompt
from core.store import Store
from tools.group_brief import ALL
from agents.brief_design import runtime
root=Path('experiments/autonomy_large')
def save(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
import contextlib,io
out=Path(tempfile.mkdtemp(prefix='mp03-verify-'))
print(out)
assert json.loads((root/'input.json').read_bytes())==dict(project=programme('large'))
cfg=out/'offline.env'
cfg.touch()
for k in ['AGENT_MODEL','BaseURL','API_KEY','APIYI_API_KEY']:os.environ.pop(k,None)
args=['--db',str(out/'blank.db'),'--env-file',str(cfg),'--local-research']
results={}
for action in [['seed',str(root/'input.json')],['start','按照任务书完成大型门诊整层'],['handoff']]:
 log=io.StringIO()
 with contextlib.redirect_stderr(log),contextlib.redirect_stdout(log):rc=main(args+action)
 results[action[0]]=[rc,log.getvalue().strip()]
print(results)
s=Store(out/'blank.db')
assert [rc for rc,_ in results.values()]==[0,2,2]
blank={k:v[0] for k,v in s.read(ALL).items()}
nodes=list(mediplan(None,s,local_research=True).nodes)
from unittest.mock import patch
from collections import Counter
from layout_engine.site import domain
s=Store(out/'local.db')
s.seed(json.loads((root/'input.json').read_bytes()))
rt=runtime(None,s,load_prompt,structure11=True,contacts11b='rank',decisions13=True)
calls=[]
def watch(frame,event,arg):
 if event=='call' and Path(frame.f_code.co_filename).parent.name in ('agents','layout_engine') and frame.f_code.co_name in ('solve','study','layout','search','trial'):calls.append([Path(frame.f_code.co_filename).name,frame.f_code.co_name])
def invoke(role,name,a,op,**kw):
 call=dict(id=name,type='function',function=dict(name=name,arguments=json.dumps(a)))
 state=dict(agent=role,task_id='simulation-'+role,turn_id='offline',steps=1,completion_type='requirements' if role=='analyst' else role,completion_scope=dict(operation=op,**kw),evidence=[],messages=[dict(role='assistant',tool_calls=[call])])
 reg=rt.registry(rt.agents[role],False)
 with patch('core.runtime.get_stream_writer',return_value=[].append):
  sys.setprofile(watch if role=='layout' else None)
  try:r=rt.execute(state,rt.scoped_tools(state,reg))
  finally:sys.setprofile(None)
 receipt=json.loads(r['messages'][0]['content'])
 save(out/(name+'.json'),dict(simulated=True,args=a,receipt=receipt))
 print(name,str(receipt)[:260])
 return receipt
a=json.loads((root/'simulated_program_args.json').read_bytes())
assert invoke('analyst','program_ground_floor',a,'program')['ok']
b=s.read(['design_brief'])['design_brief'][1]
p=b['problem']
print(p['services'],len(p['rooms']),len(p['trips']),domain(p).area,p['brief']['room_net'])
c=invoke('topology','consult_access',dict(brief_revision=1),'organize',brief_revision=1)['data']
print(len(c['candidates']),c['inference_provenance'].keys())
l=invoke('layout','study_ground_floor',dict(organization_revision=1,expected_revision=0,seed=20261227,decision='只验证缺失组织门槛'),'compose',organization_revision=1)
print(calls)
print({k:v[0] for k,v in s.read(ALL).items()})
print(p['brief']['consultation'].keys())
assert not l['ok'] and not calls
save(out/'evidence.json',dict(cli=results,blank=blank,nodes=nodes,simulation=dict(
 revisions={k:v[0] for k,v in s.read(ALL).items()},services=Counter(r['service'] for r in p['rooms'].values()),
 trips=len(p['trips']),net=p['brief']['room_net'],buildable=domain(p).area,
 capacity=p['brief']['consultation'],model=c['model'],model_info=c['inference_provenance'],
 checkpoint=c['checkpoint_sha256'],candidates=len(c['candidates']),layout=l,layout_calls=calls)))
