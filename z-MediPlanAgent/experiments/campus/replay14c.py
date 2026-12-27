"""14C. Scripted Topology choices only. No prompts, model, run resumption or old boxes."""
import os, sys, json, sqlite3
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from contextlib import closing
base=Path("workspace/acceptance/14-1224")
work=base.with_name("14B-1224")
def deny(event,args):
    if event in ("socket.connect","socket.getaddrinfo","http.client.connect","urllib.Request"):
        raise PermissionError("offline")
    if event=="sqlite3.connect" and any(s in str(args[0]) for s in ("14-1224","14B-1224")) and 'mode=ro' not in str(args[0]):
        raise PermissionError("sealed")
sys.addaudithook(deny)
os.environ.update(MEDIPLAN_BUILDING_EXPERIMENT='brief09',MEDIPLAN_HANDOFF_EXPERIMENT='decisions13',
    MEDIPLAN_ACCESS_MODEL='Frequency',MEDIPLAN_ROOM_TARGETS='programme-area/1',LANGCHAIN_TRACING_V2='false',
    LANGSMITH_TRACING='false',MEDIPLAN_SCALE_RUN='denied')
def read(p):return json.loads(p.read_bytes())
def sealed():
    return all(sha256((Path('..')/k).read_bytes()).hexdigest()==x for k,x in read(base/'archive.json').items())
def args(n):
    row=(base/'run/decisions.jsonl').read_text('utf8').splitlines()[n-1]
    return json.loads(json.loads(row)['actions'][0]['arguments'])
assert sealed()
with closing(sqlite3.connect((base/'run/project.sqlite3').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
    hist={(k,i):json.loads(value) for k,i,value in con.execute(
        "select key,revision,value from artifact_revisions where key in ('project','design_brief','ground_organization')")}
b=hist['design_brief',1]
from agents.layer_design import variants
from layout_engine.validation import fingerprint
from tools.traffic_design import candidates

from copy import deepcopy
from collections import Counter
from time import perf_counter
import networkx as nx
from mediplan import mediplan,graph_config
from uuid import uuid4
from core.store import Store
from langgraph.checkpoint.sqlite import SqliteSaver
from langsmith import tracing_context
from tools.group_brief import BRIEF,ORG,STUDY,FLOOR
from tools.demand13 import verified
from layout_engine.reservation_proof import InterfaceProof,budget_note
from layout_engine.form_intent import public_network

archive=work
root=base.with_name("14C-1224")
def intact():
    assert sealed() and all(sha256((Path('..')/k).read_bytes()).hexdigest()==x
                            for k,x in read(archive/'archive.json').items())

def append(msg):
    print(msg,flush=True)
    with (root/'progress.md').open("a",encoding="utf8") as f:
        f.write(f"{datetime.now()}  {msg}\n\n")

def dump(name,q):
    with (root/(name+'.json')).open('x',encoding='utf8') as f:
        json.dump(q,f,ensure_ascii=False,indent=2)

def first():
    a=args(35)
    del a["feedback"]
    a["expected_revision"]=0
    c=a["concept"]
    public={t["id"]:t for t in c["public"]}
    public["MAINW"]["name"]="东西公共分配街，向门诊专科和医技分流"
    public["WRX"]["parent"]="HALL"
    for row in c["back"]:
        if row["id"]=="BK_LOG":row["parent"]="WRX"
    c["loops"][0].update(between=["CAREH","LABG"],name="医技采血到护理区的独立患者联络段")
    geo=c["geometry"]
    geo["wings"]=[]
    geo["depth"] += [dict(node=k,axis=1,bays=3) for k in ("SUH","IMH")]
    geo["order"]=[dict(first="HALL",second="ARR",axis=0),dict(first="WRX",second="LABG",axis=0)]
    a["decision"]="研究者离线修订 A。药事分支接清洁补给，采血支廊接独立污物段。护理与采血另设回科联络。分区进深只约束本组，不再将多科候诊锁为线列。"
    a["typology_review"]=dict(pattern="lanes",alternative="单一串列使东西向顺序与后台来向相互牵制。",
        reason="入口在西、两种后场来向在南，补给在污物之西。让取药近门厅，医技与护理靠近同一独立收运段。",
        whole="入口连接药事、垂直交通和东西分配街。采血与护理间增设公共联络，回科不穿换药。",
        groups="各科从主街分流，检验、影像由医技段分流。医护北入，南侧供给和污物独立。",
        inside="单独候诊与护理支路保留。治疗和采血分患者面与收运面，换药不得承担过境通行。")
    a["coordination"]["reason"]="保留四门来向、医技机控、观察与调剂交接。后台端口分置，人员和物流权限不变。"
    a["review"][0]["reason"]="取药等候与综合候诊争取邻近，由门厅分出药事，不把软关系变成必须开门。"
    return a

def patient_edges(g):
    # Check every required room edge, direction, role, type and minimum clear passage.
    ids=set(b['problem']['rooms'])
    return Counter(fingerprint({k:v for k,v in e.items() if k!='id'})
                   for e in g["relations"] if e["level"]=="must" and ({e["a"],e["b"]}&ids))

def audit(d,n,org):
    old,_=next(variants(hist[ORG,2]['intent'],b))
    g=d['graph']
    assert patient_edges(old['graph'])==patient_edges(g)
    def ranking(i):
        return [{k:v for k,v in r.items() if k!='reason'} for r in i["ranked"]]
    assert ranking(org['intent'])==ranking(hist[ORG,2]['intent'])
    assert org['intent']['building']['structure']['exterior']==args(35)['concept']['geometry']['exterior']
    assert d['effective']['rooms']==old['effective']['rooms']
    assert d['effective']['layout_site']==old['effective']['layout_site']
    assert d['effective']['trips']==old['effective']['trips']
    net=public_network(g)
    assert nx.is_connected(net)
    care=[k for k in ("CAREH","RET_CARE") if k in net]
    independent=net.copy()
    independent.remove_nodes_from(care)
    assert nx.is_connected(independent)
    edges=[e for e in g["relations"] if e["level"]=="must" and e["type"]in ("open","door","interface")]
    services={}
    for role,targets in [('waste',['CARE05','LAB02']),('logistics',['RX04'])]:
        flow=nx.Graph([(a["a"],a["b"])for a in edges if role in a.get('roles',[])])
        assert not (set(flow)&set(net))
        services[role]={k:nx.shortest_path(flow,"@"+role,k) for k in targets if k in flow}
    assert len(services['waste'])==2 and len(services['logistics'])==1
    proof=InterfaceProof(d)
    rows=[]
    for metric in (False,True):
        keys=proof.controls(metric)
        status,elapsed=proof.check(keys,metric,1.5)
        rows.append(dict(metric=metric,status=status,time=elapsed,controls=keys,live_nodes=proof.nodes))
    removed={j:[k for k in read(archive/f"certificate{j}.json")['core'] if k not in rows[j-1]['controls']]
             for j in (1,2)}
    dump(f'projection{n}',dict(graph=fingerprint(g),binding=org["intent"]["binding"],
          control=rows,obsolete_group_ids=removed,room_requirements=sum(patient_edges(g).values()),
          transport=services,public=sorted(net.edges),aux=budget_note(d),rooms=len(d["effective"]["rooms"])))
    append(f"方案 {n} 试排前。核对80间、全部房间必须关系、行程、场地、室外保护及候选一致。"
           f"删去护理入口和联络段后其他公共段仍连通。相对关系与尺寸投影 {[t['status'] for t in rows]}。")

def finish(ok,msg):
    return "finish",dict(status="completed" if ok else "blocked",message="离线工具验证。"+msg)

class Choices:
    def __init__(self,db,n):
        self.db=db
        self.n=n
        self.calls=[]
        self.steps=self.script()

    def script(self):
        n=self.n
        if n==1:
            yield "delegate",dict(args(1),assignment="原匿名任务，按已存分析参数复算，核对客流和面积。")
            yield "program_ground_floor",args(10)
            yield finish(True,"核对已发布任务书。")
        p=verified(self.db.read([BRIEF])[BRIEF][1])
        assert p['problem']['brief']['balance']==read(archive/'isolated/proof.json')['balance']
        assert p['problem']['rooms']==b['problem']['rooms'] and fingerprint(candidates(p))==fingerprint(candidates(b))
        yield "delegate",dict(args(12),assignment="按研究者结构修订，核对当前候选与设计限制，保持医疗硬条件。")
        yield "consult_access",args(13)
        a=first() if n==1 else read(root/'revision2.json')
        if n==2:
            a["feedback"]=dict(study=1,receipt=fingerprint(self.db.read([STUDY])[STUDY][1]['response']))
        yield "organize_ground_floor",a
        m,org=self.db.read([ORG])[ORG]
        assert m==n
        yield finish(True,"已通过组织工具发布。")
        d,_=next(variants(org["intent"],p))
        audit(d,n,org)
        assert all(t["status"]=="OPTIMAL" for t in read(root/f"projection{n}.json")["control"])
        yield "delegate",dict(agent="layout",assignment="按当前版本独立试排，不删房间或更改医疗与室外保护。",task_scope=dict(operation="compose",organization_revision=n))
        yield "study_ground_floor",dict(organization_revision=n,expected_revision=n-1,seed=args(38)["seed"],
                                       decision="按本版公共通路、局部进深及前后场分工，从空坐标试排，沿用原预算。")
        m,s=self.db.read([STUDY])[STUDY]
        assert m==n
        ok=not s['trials'][0]['errors'] and not s.get('clinical_review')
        yield finish(ok,"候选已核验。" if ok else "本版未取得可直接交付的平面，保留真实反馈。")
        if ok:
            yield "select_ground_floor",dict(expected_revision=0,study_revision=n,candidate=1,
                decision="离线验证本版唯一可核验候选的工程交接，保留人工建筑复核。")
            ok=bool(self.db.read([FLOOR])[FLOOR][0])
        yield finish(ok,"本版选案已保存，仍须独立读回。" if ok else "未交付平面。")

    def complete(self,messages,tools,publish):
        action,a=next(self.steps)
        shown=[q["function"]["name"] for q in tools]
        assert action in shown,(action,shown)
        self.calls.append(dict(action=action,arguments=a,visible=shown))
        return dict(role="assistant",content="",tool_calls=[dict(id=f"offline{self.n}_{len(self.calls)}",
          type="function",function=dict(name=action,arguments=json.dumps(a,ensure_ascii=False)))])

def run(n):
    intact()
    if n==1:
        root.mkdir(exist_ok=True)
        if (root/'study.sqlite3').exists():raise FileExistsError("no repeated cold start")
        append("14C 离线结构验证。14与14B原档摘要一致。研究者模拟决策，最多两案，禁止联网。")
    db=Store(root/'study.sqlite3')
    if n==1:db.seed({"project":hist["project",1]})
    assert db.read([STUDY])[STUDY][0]==n-1 and not db.read([FLOOR])[FLOOR][0]
    script=Choices(db,n)
    task=dict(goal="离线中型门诊结构验证。按现行工具发布与复核。",task_type="ground_delivery",
              task_scope={"operation":"design"},task_budget=32)
    cfg=graph_config(str(uuid4()))
    start=perf_counter()
    with SqliteSaver.from_conn_string(str(root/'state.sqlite3')) as saver,tracing_context(enabled=False):
        graph=mediplan(script,db,checkpointer=saver,retry_delay=0)
        with (root/f'events{n}.jsonl').open('x',encoding="utf8") as stream:
            for _,ev in graph.stream(task,cfg,stream_mode='custom',subgraphs=True,durability="sync",version="v1"):
                if ev["kind"]=="tool_result":
                    t=ev['receipt']
                    rec=dict(agent=ev['agent'],tool=t['tool'],call=t['call_id'],ok=t['ok'],error=t.get('error'))
                    stream.write(json.dumps(rec,ensure_ascii=False)+'\n')
                    stream.flush()
                    print(str(rec)[:550],flush=True)
        outcome=graph.get_state(cfg).values['status']
    dump(f'calls{n}',script.calls)
    s=db.read([STUDY])[STUDY][1]
    assert s["sources"][ORG]==n
    dump(f'result{n}',dict(status=outcome,seconds=perf_counter()-start,report=s["report"],response=s["response"]))
    append(f'方案 {n} 正式工具回放 {outcome} 用时 {perf_counter()-start:.2f}s，'
           f'试排 {s["report"][0]["attempts"][0].get("coarse")}，平面版本 {db.read([FLOOR])[FLOOR][0]}。')
    intact()
if __name__=="__main__":run(int(sys.argv[1]))
