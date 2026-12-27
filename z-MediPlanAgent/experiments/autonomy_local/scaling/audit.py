"""Recheck only this batch's own inputs and dispatch evidence; never accept a partial graph."""
from pathlib import Path
from collections import Counter
import json
import sqlite3
import sys

from core.tools import ToolError
from layout_engine.clinical09 import cases
from tools.floor_input import checked_graph
from .bench import run, summary, check_graph


def audit(folder):
    uri=(folder/"trial.db").resolve().as_uri()+"?mode=ro"
    with sqlite3.connect(uri,uri=True) as db:
        rows={k:json.loads(v) for k,v in db.execute("select name,data from evidence")}
        elapsed=db.execute("select elapsed from evidence where name='selection'").fetchone()[0]
    p,b=rows["input"],rows["brief"]
    assert p==b["problem"] and summary(p)==rows["source"]
    report=dict(source=rows["source"],elapsed=elapsed,selection=rows["selection"],
                model=b["prediction"]["model"],candidates=len(b["prediction"]["candidates"]),
                gate_trips=dict(Counter(t["gate"] for t in p["trips"])),
                supply_stops=[[p["rooms"][k]["name"] for k in t["stops"] if k!="@"]
                              for t in p["trips"] if t["gate"]=="logistics"],
                attempts=[],built_geometry=False)
    for seed in range(3):
        entry=dict(seed=seed,solver=[])
        report["attempts"].append(entry)
        try:
            d=run.organize(b,seed)
            g=d["graph"]
            assert checked_graph(b,g,d["sizes"])==g
            assert all(d["sizes"][k]==v for k,v in p["rooms"].items())
            entry["supply_edges"]=[[e["a"],e["b"]] for e in g["relations"] if "logistics" in e["roles"]]
            entry["interfaces"]=[r|dict(types=[e["type"] for e in g["relations"]
                                    if {e["a"],e["b"]}=={r["a"],r["b"]}]) for r in cases(p)]
            entry["controlled_transfers"]=[[e["a"],e["b"]] for e in g["relations"]
                       if e["roles"]==["staff"] and e["a"] not in p["rooms"] and e["b"] in g["nodes"]]
            if "commission09" in p:
                absent=[r for r in entry["interfaces"] if r["kind"]=="operation" and "wall" not in r["types"]]
                assert absent and rows[str(seed)+"/gap/details"]["intent"]==d
                entry["preflight"]=rows[str(seed)+"/preflight"]
                continue
            info=check_graph(b,d)
        except ToolError as exc:
            entry["preflight"]=rows[str(seed)+"/preflight"]
            assert entry["preflight"]==dict(code=exc.code,reason=str(exc))
            continue
        assert info==rows[str(seed)+"/graph/details"]["graph"]
        entry["graph_only_legs"]=sum(map(len,info["legs"].values()))
        assert entry["graph_only_legs"]==report["source"]["legs"]
        for arm in ("control","feedback"):
            key=f"{seed}/{arm}"
            if key not in rows:
                continue
            trial=rows[key+"/details"]["result"]
            position=trial["position"]
            assert position["seed"]==seed and position["budget"]==4.5
            assert position["status"]==rows[key]["status"]
            report["built_geometry"] |= "boxes" in position
            entry["solver"].append(rows[key]|dict(arm=arm))
    if not report["built_geometry"]:
        assert report["selection"] is None
        report["not_verified"]=["geometry","clear widths","columns/openings","actual routes","supply contacts"]
    with (folder/"coverage.json").open("x",encoding="utf8") as out:
        json.dump(report,out,ensure_ascii=False,indent=2)
    print(folder,elapsed,report["gate_trips"],report["built_geometry"])


if __name__=="__main__":
    for arg in sys.argv[1:]:
        audit(Path(arg))
