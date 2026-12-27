"""Independent offline checks of scoped delegation, versions and real stored responses."""
from .frozen14b import *
from core.store import Store
from mediplan import mediplan,graph_config
from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context
from uuid import uuid4
from tools.group_brief import BRIEF, ORG, STUDY, FLOOR
from tools.demand13 import verified
from layout_engine.reservation_proof import InterfaceProof


class Hidden:
    def __init__(self):
        self.scopes=[]

    def complete(self, messages, tools, publish):
        n=len(self.scopes)+1
        self.scopes.append([t["function"]["name"]for t in tools])
        assert n<=2
        name = "delegate" if n==1 else "finish"
        a=args(1) if n==1 else dict(status="blocked",message="离线权限负例")
        return dict(role="assistant",content="",tool_calls=[dict(id="negative"+str(n),type="function",
                 function=dict(name=name,arguments=json.dumps(a,ensure_ascii=False)))])


def denial(source_db,folder):
    folder.mkdir()
    db=folder/'copy.sqlite3'
    with closing(sqlite3.connect(source_db.resolve().as_uri()+'?mode=ro',uri=True))as src,closing(sqlite3.connect(db))as to:
        src.backup(to)
    store=Store(db)
    model=Hidden()
    cfg=graph_config(str(uuid4()))
    task=dict(goal="冻结试排次数已达上限，核对不允许第三次委派。",task_type="ground_delivery",
              task_scope={"operation":"design"},task_budget=3)
    with SqliteSaver.from_conn_string(str(folder/'state.sqlite3'))as saver,tracing_context(enabled=False):
        graph=mediplan(model,store,checkpointer=saver,retry_delay=0)
        ev=[x for _,x in graph.stream(task,cfg,stream_mode="custom",subgraphs=True,durability="sync",version="v1")]
    denial=[x["receipt"]["error"]["code"]for x in ev if x["kind"]=="tool_result"and not x["receipt"]["ok"]]
    assert "delegate"not in model.scopes[0]and denial==["permission_denied"]
    assert not any(x['kind']=='delegated'for x in ev)
    return dict(visible=model.scopes,errors=denial,child_count=0)


def inspect_run():
    path=work/"isolated"/"store.sqlite3"
    db=Store(path)
    states=db.describe([BRIEF,ORG,STUDY,FLOOR])
    verified(states[BRIEF][1])
    assert not states[FLOOR][0]
    rows=[]
    for j in (1,2):
        o=db.read_revision(ORG,j)[0]
        study,stale,_=db.read_revision(STUDY,j)
        x=study["response"][0]["feedback"]["structure"]
        certificate=read(work/f'certificate{j}.json')
        assert certificate["included"][0]=='INFEASIBLE'
        assert all(t[0]=='OPTIMAL'for t in certificate['leave_one_out'].values())
        f=frozen(j)
        assert x["binding"]==o["intent"]["binding"] and x["organization_revision"]==j
        assert fingerprint(study['search'][0]['solver']['compiled'])==f["graph"]==x["conflicts"][-1]["graph"]
        assert fingerprint(study['search'][0]['solver']['geometry_input'])==f["form"]
        assert o["intent"]["ranked"]==hist[ORG,j]['intent']['ranked']
        if j==2:assert o['intent']['respond_to']['receipt']==rows[0]['response']
        rows.append(dict(revision=j,stale=stale,graph=f['graph'],response=fingerprint(study['response']),diagnosis=x,
                         old_binding=f['binding'],trial_status=study['report'][0]['attempts'][0]['coarse']))
    return dict(versions={k:v[0]for k,v in states.items()},history=rows,negative=denial(path,work/sys.argv[1]))


def confirm():
    for j in (1,2):
        p=InterfaceProof(setup(j))
        keys=read(work/f'certificate{j}.json')['core']
        assert p.check(keys,j==2,1.5)[0]=='INFEASIBLE'
        for k in keys:
            assert p.check([z for z in keys if z!=k],j==2,2)[0]=='OPTIMAL',k
        if j==2:
            w=read(work/'width.json')
            for t,expected,_ in w['trace'][-2:]:
                p.caps[w['unit']]=t
                assert p.check(keys,True,1.5)[0]==expected
        print('certified',j,len(keys))


if __name__=="__main__":
    if sys.argv[1:]==['check']:confirm()
    else:
        out=inspect_run()
        print(out['negative'],out['versions'])
        save('readback',out)
    assert sealed()
