"""Read only frozen #14 publications. No model, no real project session."""
from pathlib import Path
from hashlib import sha256
import json, os, sys, sqlite3
from contextlib import closing
from datetime import datetime
base=Path('workspace/acceptance/14-1224')
work=base.with_name('14B-1224')
def deny(evt,args):
 if evt in ('socket.connect','socket.getaddrinfo','http.client.connect','urllib.Request'):
  raise PermissionError('offline')
 if evt=='sqlite3.connect' and '14-1224' in str(args[0]) and 'mode=ro' not in str(args[0]):
  raise PermissionError('original sealed')
sys.addaudithook(deny)
os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT='brief09',MEDIPLAN_HANDOFF_EXPERIMENT='decisions13',MEDIPLAN_ACCESS_MODEL='Frequency',
 MEDIPLAN_ROOM_TARGETS='programme-area/1',LANGCHAIN_TRACING_V2='false',LANGSMITH_TRACING='false',MEDIPLAN_SCALE_RUN='denied')
def read(p):return json.loads(p.read_bytes())
def save(k,v):
 with (work/(k+'.json')).open('x',encoding='utf8')as f:json.dump(v,f,ensure_ascii=False,indent=2)
def log(s):
 with (work/'progress.md').open('a',encoding='utf8')as f:f.write(str(datetime.now())+' '+s+'\n\n')
def sealed():return all(sha256((Path('..')/k).read_bytes()).hexdigest()==x for k,x in read(base/'archive.json').items())
assert sealed()
with closing(sqlite3.connect((base/'run/project.sqlite3').resolve().as_uri()+'?mode=ro&immutable=1',uri=True))as con:
 hist={(k,i):json.loads(raw) for k,i,raw in con.execute("select key,revision,value from artifact_revisions order by revision")}
b=hist['design_brief',1]
dec=[json.loads(s)for s in (base/'run/decisions.jsonl').read_text('utf8').splitlines()]
def args(n):return json.loads(dec[n-1]['actions'][0]['arguments'])
from agents.layer_design import variants
from layout_engine.floor_concept import compile_mass
def setup(j):
 d,_=next(variants(hist['ground_organization',j]['intent'],b))
 sv=hist['ground_study',j]['search'][0]['solver']
 assert d["concept"]==sv["geometry_input"] and d["graph"]==sv["compiled"]
 return d
from layout_engine.validation import fingerprint
def frozen(j):
 d=setup(j)
 return dict(brief=fingerprint(b),revision=j,site=fingerprint(hist['project',1]),binding=hist['ground_organization',j]['intent']['binding'],
  graph=fingerprint(d['graph']),sizes=fingerprint(d['sizes']),form=fingerprint(d['concept']),args=args([27,38][j-1]))
if __name__=='__main__':
 work.mkdir()
 log('第 14 轮两版离线诊断。原档校验通过，数据库只读。禁止外发、计费和重启。')
 save('frozen',[frozen(j)for j in (1,2)])
