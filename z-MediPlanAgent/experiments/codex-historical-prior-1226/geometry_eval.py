"""Independent verification of the closed 48-sample batch and paired post-generation sensitivity."""
from collections import Counter
from hashlib import sha256
import json
from math import log
import os
from pathlib import Path
from statistics import mean
import sys
from unittest.mock import patch

from trial import check, offline

HERE = Path(__file__).resolve().parent
ROOT = HERE/"geometry"
OTHER = HERE.parent/"codex-free-design-1226"


def load(path):
    return json.loads(path.read_bytes())


def pin():
    files = load(HERE/"geometry_protocol.json")["files"] | load(HERE/"refine_protocol.json")["read_hash"]
    for name, h in files.items():
        check(sha256((OTHER/name).read_bytes()).hexdigest() == h, name+" changed")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False),encoding="utf8")


def digest(data):
    return sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def validate(row, base, folder):
    p = base["compiled"]["problem"]
    with patch.object(verify, "PREFLIGHT", folder/"input.json"), patch.object(access,"read",lambda _:base):
        row["audit"] = a = verify.audit_row(row,p["source_contract"])
        if a["errors"]:
            return a["errors"]
        row["access_check"] = access.check(row,p["source_contract"])
        return row["access_check"]["issues"]


def stats(row, choice):
    a = row["audit"]
    plan = row["plan"]
    ratios = {}
    for k in choice["entities"]:
        x,y,u,v = plan["boxes"][k]
        ratios[k] = round(max(u-x,v-y)/min(u-x,v-y),6)
    dif = [abs(v["fraction"]) for v in a["area_deviation"].values()]
    return dict(label=row["label"], boxes=digest(plan["boxes"]), hall_axes=ratios,
                max_deviation=max(dif),mean_deviation=round(mean(dif),6),shell_m2=a["enclosure"]["shell_m2"],
                indoor_m={k:r["indoor_m"] for k,r in a["routes"].items()},
                max_wait_m=a["max_waiting_to_consult_door_m"], openings=len(a["openings"]),
                verified_openings=sum(d["verified"] for d in a["openings"].values()),
                columns=len(plan["columns"]),grid_pitch=plan["pitch"],
                gates={k:d["clear_m"] for k,d in a["openings"].items() if k.startswith("gate/")},
                access=row["access_check"],clinical_records=len(a["clinical_witnesses"]))


def refine(row, base, folder, choice, on):
    from layout_engine.concept_grid import review_with_grid
    from layout_engine.packing import Conflict
    target = round(10*choice["statistic"]["source_quantiles"][1])

    def prior(model, vs, graph):
        costs = []
        for k in choice["entities"]:
            x,y,u,v = vs[k]
            w,h = u-x,v-y
            long = model.new_int_var(1,2000,"major")
            model.add_max_equality(long,[w,h])
            err = model.new_int_var(0,200000,"error")
            model.add_abs_equality(err,10*long-target*(w+h-long))
            costs.append(err)
        return costs

    p = base["compiled"]["problem"]
    graph, sizes, seed = row["graph"],row["sizes"],row["seed"]
    budget = load(HERE/"refine_protocol.json")["budget"]
    pos, trace = polish.repair(p,graph,sizes,row["plan"]["boxes"],seed,budget,prior if on else None)
    result = dict(enabled=on,seed=seed,trace=trace,initial=digest(row["plan"]["boxes"]))
    if not pos:
        return result | dict(errors=["repair failed"])
    try:
        new = review_with_grid(p,graph,sizes,pos,row["plan"]["pitch"],seed)
    except Conflict as exc:
        return result | dict(errors=[str(exc)])
    new.update({k:row[k] for k in ("graph","sizes","rooms","binding","source","label")})
    if not new["errors"]:
        new["errors"] = validate(new,base,folder)
    result.update(errors=new["errors"],row=new)
    if not new["errors"]:
        result["stats"] = stats(new,choice)
    return result


def moved_without_origin(boxes):
    origin = [min(v[i] for v in boxes.values()) for i in (0,1)]
    return sorted(tuple(round(x-origin[i%2],6) for i,x in enumerate(b)) for b in boxes.values())


def aspect_fit(a, b, target):
    def deviation(box):
        x,y,u,v = box
        r = max(u-x,v-y)/min(u-x,v-y)
        return abs(log(r/target))
    delta = deviation(b)-deviation(a)
    return "same" if abs(delta)<1e-9 else "closer" if delta<0 else "further"


def run():
    choice = load(ROOT/"C-17/registration.json")["reviews"]["layout"][0]
    check(choice["aspect_reference"] == "q1",choice)
    summary, valid, stats_list, paired, lookup = {},[],[],[],{}
    for arm in "ABCD":
        rows, times, regs = [],[],[]
        for s in (17,18,19):
            folder = ROOT/f"{arm}-{s}"
            base = load(folder/"input.json")
            path = folder/"attempts.json"
            reg = load(folder/"registration.json")
            check(sha256(path.read_bytes()).hexdigest() == reg["results_sha256"],path)
            times.append([reg["graph_seconds"],reg["solver_seconds"]])
            regs.append(reg)
            if arm in "CD":
                check(reg["reviews"]["layout"][0]["statistic"]==choice["statistic"],arm)
            for row in load(path):
                rows.append(row)
                seed = row["seed"]
                lookup[arm,seed] = row
                if row["errors"]:
                    continue
                check(not validate(row,base,folder),row["label"])
                valid.append(row)
                item = stats(row,choice)
                item["image"] = f"{arm}-{seed}.png"
                text = "无新增先验" if arm == "A" else "几何先验"
                compare.draw(row | dict(label=f"{arm}   {text}   /   {seed}"),ROOT/item["image"])
                stats_list.append(item)
                pair = [refine(row,base,folder,choice,on) for on in (False,True)]
                save(folder/f"refine-{seed}.json",pair)
                rec = dict(label=row["label"],errors=[r["errors"] for r in pair])
                if all(not r["errors"] for r in pair):
                    a,b = [r["row"]["plan"]["boxes"] for r in pair]
                    rec.update(changed=[k for k in a if a[k] != b[k]],
                               ratios=[r["stats"]["hall_axes"] for r in pair])
                paired.append(rec)
        check(len(rows)==12,arm)
        summary[arm] = dict(batch_seconds=[round(sum(c),3) for c in zip(*times)],
                            graph=regs[0]["graph_sha256"],commission=regs[0]["commission"],
                            reads=sum(v is not None for reg in regs for k,v in reg["typed_reads"]),
                            counts=dict(Counter(r["errors"][0] if r["errors"] else "ok" for r in rows)),
                            first_coordinates=sum("rects" in r["events"][0] for r in rows))
    check(len({a["commission"] for a in summary.values()})==1,"different tasks")
    stages = {}
    for a,b in ("AC","BD"):
        result = []
        for arm,seed in lookup:
            if arm!=a:
                continue
            rows = [lookup[k,seed] for k in (a,b)]
            check(all(rows[0][k]==rows[1][k] for k in ("graph","sizes","rooms","binding")),seed)
            u,v = [r["events"][0].get("rects") for r in rows]
            if u and v:
                check(u.keys()==v.keys(),seed)
                fit = {k:aspect_fit(u[k],v[k],choice["statistic"]["source_quantiles"][1])
                       for k in choice["entities"]}
                result.append(dict(seed=seed,moved=[k for k in u if u[k]!=v[k]],total=len(u),
                                   distinct=moved_without_origin(u)!=moved_without_origin(v),fit=fit))
        stages[a+b] = result
    save(ROOT/"diversity.json",compare.compare(valid))
    save(ROOT/"assessment.json",dict(groups=summary,verified=stats_list,first_stage=stages,
                                      post_generation=paired,reference=choice))
    print(summary,stages,paired)


if __name__=="__main__":
    sys.addaudithook(offline)
    check(os.environ["PYTHONHASHSEED"]=="0","fix hash seed")
    pin()
    sys.path.insert(0,str(OTHER))
    sys.modules.pop("trial",None)
    import verify, access, polish, compare
    run()
    pin()
