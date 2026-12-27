"""Isolated normal MediPlan graph. Saved tool choices, local scripted adapter; no model/API."""
from .frozen14b import *
from core.store import Store
from mediplan import mediplan, graph_config
from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context
from uuid import uuid4
from tools.group_brief import BRIEF, ORG, STUDY, FLOOR

class Script:
    def __init__(self, db):
        self.db = db
        self.calls = []

    def complete(self,messages,tools,publish):
        n=len(self.calls)+1
        if n>40:raise AssertionError("no further calls")
        a=args(n)
        action=dec[n-1]["actions"][0]["name"]
        shown=[t["function"]["name"]for t in tools]
        if action=="finish":
            a["message"]="离线脚本回放，仅验证工具状态与回执。"
        if "feedback" in a:
            result=self.db.read([STUDY])[STUDY][1]
            assert result
            a["feedback"]["receipt"]=fingerprint(result["response"])
        self.calls.append(dict(n=n,action=action,tools=shown))
        print(n,action,shown,flush=True)
        return dict(role="assistant",content="",tool_calls=[dict(id="offline"+str(n),type="function",
            function=dict(name=action,arguments=json.dumps(a,ensure_ascii=False)))])

def replay(folder):
    folder.mkdir()
    db=folder/'store.sqlite3'
    store=Store(db)
    store.seed({"project":hist["project",1]})
    model=Script(store)
    config=graph_config(str(uuid4()))
    task=dict(goal="本地工具回放模拟，逐轮核实委派、容量与试排，不调用模型。",
              task_type="ground_delivery",task_scope={"operation":"design"},task_budget=68)
    with SqliteSaver.from_conn_string(str(folder/'state.sqlite3')) as saver,tracing_context(enabled=False):
        graph=mediplan(model,store,checkpointer=saver,retry_delay=0)
        events=[]
        with (folder/'events.jsonl').open('x',encoding='utf8')as stream:
            for _,ev in graph.stream(task,config,stream_mode="custom",subgraphs=True,durability="sync",version="v1"):
                if ev['kind']=='tool_result':
                    t=ev['receipt'];row=dict(agent=ev['agent'],action=t['tool'],call=t['call_id'],ok=t['ok'],
                                            error=str(t.get('error',''))[:390])
                    events.append(row);stream.write(json.dumps(row,ensure_ascii=False)+'\n');stream.flush()
                    if not t['ok']:print(row['error'][:116])
        result=graph.get_state(config).values
    fresh=Store(db)
    states=fresh.read([BRIEF,ORG,STUDY,FLOOR])
    report=dict(mode="offline script with actual tools; feedback hashes recomputed",steps=model.calls,
                status=result["status"],versions={k:v[0]for k,v in states.items()},task=result['task_id'])
    if states[BRIEF][1]:
        report["balance"]=states[BRIEF][1]['problem']['brief']['balance']
    if states[STUDY][1]:
        report['response']=states[STUDY][1]['response']
    (folder/'proof.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
    print(report["status"],report["versions"])
    assert sealed()
    assert [c['n']for c in model.calls if c['action']not in c['tools']]==[5,18]
    assert report["versions"]=={BRIEF:1,ORG:2,STUDY:2,FLOOR:0}
    assert states[ORG][1]['graph_preview']['graph']==hist[ORG,2]['graph_preview']['graph']
    assert states[ORG][1]['intent']['ranked']==hist[ORG,2]['intent']['ranked']
    assert len(model.calls)==40
if __name__=="__main__":replay(work/sys.argv[1])
