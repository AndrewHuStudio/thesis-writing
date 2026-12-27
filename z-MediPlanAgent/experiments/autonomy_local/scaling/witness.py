"""Subproblem diagnostics only. Never pass a reduced model to acceptance."""
from itertools import combinations
import json
from pathlib import Path
import sqlite3
import sys
from time import perf_counter

import networkx as nx

from layout_engine.coordination_graph import coordinate
from layout_engine.traffic import OPENINGS
from .. import run


def motifs(g):
    edges=[r for r in g["relations"] if r["level"]=="must" and r["type"] in OPENINGS-{"interface"}]
    graph=nx.Graph((e["a"],e["b"]) for e in edges)
    for a,b in graph.edges:
        for other in combinations(sorted(set(graph[a]) & set(graph[b])),3):
            keys={a,b,*other}
            yield keys,[e for e in edges if {e["a"],e["b"]}<=keys and {a,b}&{e["a"],e["b"]}]


def diagnose(p,d,keys,edges,seed,pitch):
    nodes={k:v|dict(group="back") for k,v in d["graph"]["nodes"].items() if k in keys}
    def test(relations):
        sub=d["graph"]|dict(nodes=nodes,relations=relations)
        graph=nx.Graph((e["a"],e["b"]) for e in relations)
        graph.add_nodes_from(keys)
        pos=coordinate(p,sub,d["sizes"],{},budget=.6,seed=seed,exact=True,
                       report_time=True,initial_pitch=pitch,receiver_network=graph)
        return {k:pos[k] for k in ("status","deterministic","seconds")}
    base=test(edges)
    core=edges.copy()
    tests=[]
    if base["status"]=="INFEASIBLE":
        for e in edges:
            trial=[r for r in core if r!=e]
            ans=test(trial)
            tests.append(dict(omit=e["id"],remaining=[r["id"] for r in trial],**ans))
            if ans["status"]=="INFEASIBLE":
                core=trial
    return dict(nodes=sorted(keys),base=base,edges=edges,subset=core,tests=tests)


def main(folder):
    start=perf_counter()
    db=sqlite3.connect((folder/"trial.db").resolve().as_uri()+"?mode=ro",uri=True)
    def get(k):
        return json.loads(db.execute("select data from evidence where name=?",(k,)).fetchone()[0])
    b=get("brief")
    report=[]
    for seed in range(3):
        before=run.organize(b,seed)
        after=get(f"{seed}/graph/details")["intent"]
        pitch=get(f"{seed}/control/details")["result"]["pitch"]
        for keys,edges in motifs(before["graph"]):
            record=diagnose(b["problem"],before,keys,edges,seed,pitch)
            changed=[e for e in after["graph"]["relations"] if e["id"] in {z["id"]for z in edges} and e not in edges]
            record.update(seed=seed,changed=changed,still_present=any(k==keys for k,_ in motifs(after["graph"])))
            report.append(record)
            print(seed,record["nodes"],record["base"],[r["status"] for r in record["tests"]],changed)
    with (folder/"witness.json").open("x",encoding="utf8") as f:
        json.dump(dict(scope="isolated current-run contacts only",seconds=perf_counter()-start,
                       trials=report),f,ensure_ascii=False,indent=2)


if __name__=="__main__":
    main(Path(sys.argv[1]))
