"""Independent local post-run CLI. Inspect and export only, deny all network."""
from pathlib import Path
import hashlib,json,os,sys,sqlite3
from contextlib import closing,redirect_stdout,redirect_stderr
V=Path('workspace/acceptance/14-1224').resolve()
r=V/'run'
db=r/'project.sqlite3'
def read(p):return json.loads(p.read_bytes())
def rows(name):return [json.loads(i)for i in (r/(name+'.jsonl')).read_text('utf8').splitlines()if i]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def restrict(event,args):
 if event in ('socket.connect','socket.getaddrinfo','http.client.connect','urllib.Request'):raise PermissionError('readback only')
 if event=='sqlite3.connect' and '14-1224' not in str(args[0])and args[0]!=':memory:':raise PermissionError('outside database')
 if event=='open' and isinstance(args[0],str) and '13-1224' in args[0]:raise PermissionError('outside project')
sys.addaudithook(restrict)
os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT='brief09',MEDIPLAN_HANDOFF_EXPERIMENT='decisions13',
 MEDIPLAN_ACCESS_MODEL='Frequency',MEDIPLAN_ROOM_TARGETS='programme-area/1',LANGCHAIN_TRACING_V2='false',
 LANGSMITH_TRACING='false',MEDIPLAN_SCALE_RUN='denied')
import mediplan
run=read(r/'end.json')
assert sys.argv[1].isalnum()
out=V/sys.argv[1]
out.mkdir()
(out/'blank.env').write_text('',encoding='utf8')
initial=sha(db)
events=rows('events')
tid=read(r/'result.json')['task_id']if (r/'result.json').stat().st_size else next(a['task_id']for a in events if a.get('task_id'))
status={}
for cmd in ['inspect','handoff']:
 with (out/(cmd+'.json')).open('x',encoding='utf8')as a,(out/(cmd+'.log')).open('x',encoding='utf8')as f,redirect_stdout(a),redirect_stderr(f):
  try:status[cmd]=mediplan.main(['--db',str(db),'--env-file',str(out/'blank.env'),'--local-research',cmd]+([tid]if cmd=='inspect'else[]))
  except Exception as ex:status[cmd]=type(ex).__name__;print(str(ex)[:170],file=f)
print(status)
post=sha(db)
with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
 states=[(k,n,stale)for k,n,stale in c.execute('select key,revision,stale from artifact_revisions order by key,revision')]
info=read(out/'inspect.json') if not status['inspect'] else {}
floor=read(out/'handoff.json') if not status['handoff']else{}
paid=rows('meter')
attempts=[x for x in paid if x['stage']=='reserved']
costs=[x for x in paid if x['stage']=='usage']
assert len(attempts)==len(set(x['digest']for x in attempts))==run['attempts']<=68
assert all(x['prior_nano']+x['pre_nano']<2000000000 and x['privacy']=='checked' and x['host']=='tokease.cn'and x['model']=='deepseek-v4.1-flash-1214/bd3'for x in attempts)
assert all(x['n']==i+1 for i,x in enumerate(attempts))
total=0
for i,c in enumerate(costs):
 u=c['usage'];total+=u['input']*700+max(u['total']-u['input'],u['output'],u['reasoning'])*2800
 assert c['n']==i+1 and total==c['total_nano']
assert total==run['known_nano']
delivery=info.get('delivery',{})
ok=bool(delivery.get('current')and floor and floor['floor_revision']==delivery['revision'] and
 not floor['check']['errors'] and floor['floor']['delivery']['geometry_sha256']==floor['check']['plan_id'])
summary=dict(commands=status,initial=initial,after=post,versions=states,status=info.get('status'),stop_reason=info.get('stop_reason'),
             pending=info.get('pending_nodes'),budget=info.get('budget'),attempts=len(attempts),usages=len(costs),
             prompt=sum(c['usage']['input']for c in costs),completion=sum(c['usage']['output']for c in costs),
             estimated_yuan=total/1e9,delivery=delivery,verified=ok)
(out/'proof.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
print(summary)
