"""Readback, integrity and graph checks shared by the 14C report and atlas."""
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

from collections import Counter
import networkx as nx
from core.store import Store
from tools.group_brief import BRIEF,ORG,STUDY,FLOOR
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
