import sys,os,json,tempfile
from pathlib import Path
def offline(event,args):
 if event in {'socket.connect','socket.getaddrinfo','socket.sendto'}: raise PermissionError('offline')
sys.addaudithook(offline)
os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT='brief09',MEDIPLAN_HANDOFF_EXPERIMENT='decisions13',MEDIPLAN_ROOM_TARGETS='programme-area/1',LANGSMITH_TRACING='false',LANGCHAIN_TRACING_V2='false',LANGCHAIN_TRACING='false')
sys.path.insert(0,str(Path.cwd()))
from experiments.campus.campaign09 import programme
from mediplan import main, mediplan
from core.store import Store
from tools.group_brief import ALL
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
assert blank["project"] == 1 and not any(v for k,v in blank.items() if k != "project")
assert {"specialist_analyst","specialist_topology","specialist_layout"} <= set(nodes)
save(out/'evidence.json',dict(cli=results,blank=blank,nodes=nodes))
