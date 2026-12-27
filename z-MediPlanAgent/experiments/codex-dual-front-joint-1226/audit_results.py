"""Verify the two offline inspections against the current registered receipt."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from math import ceil

from run import HERE, OLD
from diagnosis import picture
from layout_engine.openings import common
from layout_engine.site import domain
from layout_engine.traffic import OPENINGS
from prior import build


def load(path):
    return json.loads((HERE/path).read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def evidence():
    models = {}
    for size,tag in [(193,"ledger"),(80,"paired"),(46,"paired")]:
        control = load(f"control/checkpoints/dual-control-{size}.json")
        run = load(f"checkpoints/{tag}-dual-{size}.json")
        for key in ["original","baseline_input_sha256","baseline_compiled","model","control"]:
            assert run[key] == control[key]
        if size != 193:
            for key in ["rounds","input_sha256","topology","errors","status"]:
                assert run[key] == control[key]
        models[size] = dict(controls=run["control"], raw=run["original"], model=run["model"],
                            old=control["input_sha256"], revised=run["input_sha256"],
                            wall_s=[control["seconds"],run["seconds"]], outcomes=[control["status"],run["status"]])
    base = load("control/dual-control-193/study.json")["compiled"]
    record = load("ledger-dual-193/study.json")
    d = record["compiled"]
    first,last = [e["position"] for e in record["geometry_trial"]["search"]["events"]]
    assert last["occupation"]["eager"] and not record["geometry_trial"].get("plan")
    partition = first["partition"]
    assert d == load("final-dual-193/study.json")["compiled"] and base["problem"] == d["problem"]
    p, g = d["problem"], d["graph"]
    measurements = {}
    for key, expected in [("joint",362),("transfer",339)]:
        q = load(f"final-dual-193/{key}.json")
        pos = q["placement"]
        assert not q["summary"]["floor_pass"] and q["source"]["verified"] == expected
        if key=="joint":
            assert pos == partition["diagnostic"] and q["audited_graph"] == g
            assert q["metric"]["errors"] == ["brief/shared_wall/0 wall s3:01 s2:01"]
        boxes = pos["boxes"]
        assert set(boxes)==set(q["audited_graph"]["nodes"]) and set(p["rooms"])<=set(boxes)
        assert not q["roles"] and not q["geometry"]["overlaps_m2"]
        assert not q["geometry"]["area_violations"] and not q["posts"]["door_hits"]
        assert q["summary"]["shell_m2"] <= p["gross"][1] and not q["summary"]["unassigned_m2"]
        assert sum(q["paths"]["total"]["role_walks"].values())==352
        assert q["paths"]["total"]["post_crossings"]==len(q["plan"]["doors"])
        assert len(q["paths"]["windows"])==3 and not q["paths"]["patient_exposure"]
        invalid = [p["rooms"][k]["service"] for k,v in q["paths"]["clinical"].items() if not v["witness"]]
        assert len(invalid)==(0 if key=="joint" else 24)
        spans = {}
        for e in q["audited_graph"]["relations"]:
            if e["type"] not in OPENINGS-{"interface"} | {"wall"}:
                continue
            wall = common(boxes[e["a"]],boxes[e["b"]])
            actual = round(wall[3]-wall[2],4) if wall else 0
            width = e.get("width",1.1)
            required = width if e["type"]=="wall" else 2*(ceil(ceil(10*width)/2)+3)/10
            spans[e["id"]] = [actual,required]
        missed = [k for k,(a,b) in spans.items() if a < b]
        assert missed == (["brief/shared_wall/0"] if key=="joint" else []), missed
        metrics = dict(summary=q["summary"],original=q["source"],posts=q["posts"],
                       lost_clinical=Counter(invalid),contact_actual_required_m=spans,
                       post_time=sum(r.get("deterministic",0) for r in q["assembled"]["grids"]))
        picture(p,q["audited_graph"],q,HERE/(key+"-193.png"),key=="transfer")
        measurements[key]=metrics
    contract = partition["contract"]
    rows = contract["regions"]
    assert set(contract["skeleton"]) | {k for r in rows for k in r["members"]} == set(base["graph"]["nodes"])
    assert build() == json.loads((OLD/"prior.json").read_bytes())
    return dict(models=models,regions=len(rows),ports=sum(len(r["ports"]) for r in rows),
                measurements=measurements,occupancy=last["occupation"],released=last["released"],
                dt=[partition["conditional"]["deterministic"],partition["diagnostic"]["deterministic"],
                    last["deterministic"]],training=digest(OLD/"prior.json"))


if __name__=="__main__":
    report=evidence()
    before=load("../codex-group-joint-1226/checkpoints/01.json")["input_sha256"]
    root=HERE.parents[2]
    tracked={k:v for k,v in before.items() if k.startswith("z-MediPlanAgent/") and
             (k.split("/")[1] in {"agents","layout_engine","tests","prompts","core","tools"} or k.endswith(".sqlite3"))}
    differences=[k for k,v in tracked.items() if not (root/k).exists() or digest(root/k)!=v]
    assert not differences, differences[:10]
    v11=load("control/checkpoints/control-final.json")["protected"]["v11_hash_only"]
    assert all(digest(HERE.parents[1]/k)==v["previous"] for k,v in v11.items())
    lines={f.name:len(f.read_text(encoding="utf8").splitlines()) for f in HERE.glob("*.py")}
    assert max(lines.values())<600 and sum(lines.values())<1000
    print(lines,sum(lines.values()),len(tracked),report["regions"],report["ports"],report["dt"],report["models"][193])
    report.update(lines=lines,protected_matches=len(tracked),v11=len(v11),next="No production admission",
                  time=datetime.now().astimezone().isoformat(),images=["joint-193.png","transfer-193.png"])
    manifest={str(k.relative_to(HERE)):digest(k) for k in HERE.rglob("*")
              if k.is_file() and k.name!="06.json" and k.suffix in {".json",".png",".py",".md"}}
    report["sha256"]=manifest
    (HERE/"checkpoints/06.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
