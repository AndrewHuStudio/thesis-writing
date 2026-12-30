"""Paired offline feasibility checks, using the unmodified S algorithm."""
from pathlib import Path
import json
import sqlite3
import tempfile
from time import perf_counter
import random
from collections import Counter

from core.tools import ToolError
from experiments.campus.scale_tasks import programme, validate_task
from experiments.campus.run import frozen
from layout_engine.validation import fingerprint
from layout_engine.site import anchors, domain, anchor_roles
from layout_engine.floor_check import clear_widths
from layout_engine.building_review import itineraries
from tools.traffic_intent import internal_rooms
from tools.clinical import counters
from .. import run
from ..feedback import respond, signature, duty_routes


def source(name):
    if name == "layers06":
        p = programme("medium")
        validate_task("medium",p)
        return p
    return frozen(name)


def summary(p):
    brief = p["brief"]
    assert sum(r["area"] for r in p["rooms"].values())==brief["room_net"]
    assert set(anchors(p))=={t["gate"] for t in p["trips"]}
    return dict(digest=fingerprint(p),rooms=len(p["rooms"]),groups=len(p["services"]),
                trips=len(p["trips"]),legs=sum(len(t["stops"])-1 for t in p["trips"]),
                roles=anchor_roles(p),net=brief["room_net"],gross=p["gross"],
                peak=brief["peak_hour"],hall=brief["lobby"],parcel=domain(p).area)


def check_graph(b,d):
    p = b["problem"]
    g = d["graph"]
    duty_routes(g)
    assert all(d["sizes"][k]==v for k,v in p["rooms"].items())
    doors = [e|dict(kind=e["type"]) for e in g["relations"]
             if e["type"] in {"door","open","window","interface"} and e["level"]=="must"]
    check = dict(verified=[e["id"] for e in doors],access={
        role:[[e["a"],e["b"]] for e in doors if role in e["roles"] and e["kind"]!="window"]
        for role in ("patient","staff","logistics","waste")})
    errors = []
    paths = itineraries(p,g,dict(doors=doors),check,errors)
    assert not errors,errors
    return dict(scope="graph only",legs=paths,
                supply=[[e["a"],e["b"]] for e in doors if "logistics" in e["roles"]],
                counts=dict(Counter(e["type"] for e in doors)))


def main(name,bind=False, *, programme_args=None):
    if name == "task03" and programme_args is None:
        raise ValueError("task03 requires explicit programme arguments")
    from .contacts import constraints,generate,check
    start = perf_counter()
    folder = Path(tempfile.mkdtemp(prefix="autonomy_scale_"+name+"_"))
    print(folder)
    db = sqlite3.connect(folder/"trial.db")
    db.execute("CREATE TABLE evidence(name TEXT PRIMARY KEY,data TEXT,elapsed REAL)")
    def save(k,v):
        elapsed = perf_counter()-start
        db.execute("INSERT INTO evidence VALUES (?,?,?)",(k,json.dumps(v,ensure_ascii=False),elapsed))
        db.commit()
        if k not in ("input","brief") and not k.endswith("/details"):
            print(k,round(elapsed,2),str(v)[:450])
    if name=="task03":
        from tools.brief09 import program
        from layout_engine.clinical09 import interfaces
        root=Path("experiments/autonomy_large")
        raw = json.loads((root/"input.json").read_bytes())["project"]
        save("raw", {"project": raw})
        save("programme_args", programme_args)
        b=program(programme_args,lambda keys:{"project":(1,raw)},capacity=True)
        save("input",b["problem"])
    else:
        save("input",source(name))
    p = json.loads(db.execute("SELECT data FROM evidence WHERE name='input'").fetchone()[0])
    save("source",summary(p))
    if name!="task03":
        b = run.prepare(p)
    else:
        assert p==b["problem"] and len(p["rooms"])==89
        save("interfaces",interfaces(p))
    # Same experimental scope as agents.scale_design.programme_for and layer_run.check.
    if name in ("layers06","M"):
        back = {"生化检验","血液检验","标本接收","洗消","护士站","医护梯","污物与污洗专用梯"}
        b["staff_only"] = sorted(k for k,r in p["rooms"].items() if r["name"] in back)
    b["patient_destinations"] = sorted(p["rooms"].keys()-internal_rooms(b))
    save("brief",b)
    save("semantics",dict(staff=sorted(internal_rooms(b)),windows=sorted(counters(b["clinical"])),
                          unnamed_roles=[k for k,v in anchor_roles(p).items() if v is None]))
    accepted = []
    for seed in range(3):
        key=str(seed)
        try:
            if bind:
                policy=constraints(p)
                d,log=generate(b,seed,policy)
                save(key+"/binding/details",log)
            else:
                d=run.organize(b,seed)
            if not bind and name=="task03":
                required = [i for i in interfaces(p) if i["kind"]=="operation"]
                missing = [i for i in required if not any(e["level"]=="must" and
                     e["type"]=="wall" and {e["a"],e["b"]}=={i["a"],i["b"]}
                     for e in d["graph"]["relations"])]
                if missing:
                    save(key+"/gap/details",dict(intent=d,missing=missing))
                    raise ToolError("operation","missing mandatory control walls "+str(missing))
            graph=check_graph(b,d)
        except ToolError as exc:
            save(key+"/preflight",dict(code=exc.code,reason=str(exc)))
            continue
        save(key+"/graph/details",dict(intent=d,graph=graph))
        save(key+"/graph",dict(links=graph["counts"],supply=graph["supply"]))
        extent=domain(p).bounds
        span=extent[seed%2+2]-extent[seed%2]
        pitch=round(min(9,max(6,span/round(span/random.Random(seed).uniform(6,9)))),1)
        _,_,trace=run.project(b,d,seed,pitch,.65)
        alt,receipt=respond(b,d,trace)
        assert signature(alt["graph"],p["rooms"])==signature(d["graph"],p["rooms"])
        save(key+"/diagnosis/details",dict(trace=trace,receipt=receipt))
        arms={"control":d}
        if alt!=d:
            arms["feedback"]=alt
        for arm,intent in arms.items():
            if bind:
                save(key+"/"+arm+"/readback/details",check(b,intent,policy))
            info=check_graph(b,intent)
            before=perf_counter()
            row=run.search(b,intent,seed,pitch,4.5)
            pos=row["position"]
            verdict=dict(seconds=perf_counter()-before,status=pos["status"],det=pos["deterministic"],
                         projection=row["trace"]["network"]["status"],hint=len(row["trace"]["hint"]),
                         total=len(intent["sizes"]),review=row.get("review",{}).get("errors"))
            if "check" in row and not row["check"]["errors"]:
                from agents.scale_design import usage
                check=row["check"]
                plan=row["review"]["plan"]
                verdict.update(usage=usage(check,p,b),widths=clear_widths(plan,intent["graph"]),
                               posts=check["posts"],gross=check["footprint"])
                assert {e["id"]for e in plan["doors"]}<=set(check["verified"])
                accepted.append((sum(len(path)-1 for leg in check["legs"].values() for path in leg),
                                 key+"/"+arm))
            save(key+"/"+arm+"/details",dict(result=row,intent=intent,graph=info))
            save(key+"/"+arm,verdict)
    save("selection",min(accepted) if accepted else None)
    db.close()


if __name__=="__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--bind", action="store_true")
    parser.add_argument("--programme-args", type=Path)
    options = parser.parse_args()
    main(options.name, options.bind, programme_args=(
        json.loads(options.programme_args.read_bytes()) if options.programme_args else None
    ))
