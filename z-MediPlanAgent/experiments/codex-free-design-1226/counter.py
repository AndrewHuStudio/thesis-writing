"""Paired offline intention interventions. No change to contract, initial pose or geometry budget."""
from math import log
from itertools import combinations
from statistics import median,mean

from commission import save,HERE
from finish import read,registered,fingerprint,review_with_grid,repair,audit_row
from compare import draw

SCENARIOS={"free":("仅保留相同基础目标",0,0),"A":("优先拓宽患者到达厅的短边",180,0),
           "B":("优先缩短候诊至诊室的平均中心折线距离",0,60)}


def priorities(a,b):
    def objective(m,boxes,g):
        cost=[]
        for e in g["relations"]:
            if e.get("entrance_role")=="patient":
                r=boxes[e["a"]]
                width=m.new_int_var(0,2000,"clear")
                m.add_min_equality(width,[r[i+2]-r[i] for i in (0,1)])
                cost.append(-a*width)
            if e.get("clinical_route"):
                r,t=boxes[e["clinical_route"]["waiting"]],boxes[e["b"]]
                for i in (0,1):
                    v=m.new_int_var(0,4000,"walk")
                    m.add_abs_equality(v,r[i]+r[i+2]-t[i]-t[i+2])
                    cost.append(b*v)
        return cost
    return objective


def history_score(row,stats):
    areas=row["audit"]["areas"]
    boxes=row["plan"]["boxes"]
    scale=median(areas[k] for k in row["rooms"])
    terms={}
    for k,r in row["rooms"].items():
        t=stats.get("types",{}).get(r["kind"])
        if not t:
            continue
        x,y,u,v=boxes[k]
        aspect=max(u-x,v-y)/min(u-x,v-y)
        degree=sum(k in (d["a"],d["b"]) for d in row["plan"]["doors"])
        terms[k]=dict(kind=r["kind"],sources=t["sources"],aspect=abs(log(aspect/t["aspect"])),
                      relative_area=abs(log(areas[k]/scale/t["area_ratio"])),
                      degree=abs(degree-t["degree"])/(1+t["degree"]))
    return dict(terms=terms,penalty=mean(sum(t[z] for z in ("relative_area","aspect","degree"))
                                        for t in terms.values()) if terms else 0)


def run():
    assert read("accepted/comparison.json")["passed"]
    stats=read("history.json")
    scores={}
    for i in (1,2,3):
        r=read(f"accepted/{i}/plan.json")
        scores[i]=dict(on=history_score(r,stats),off=history_score(r,{}))
    save("counter/history_switch.json",dict(scores=scores,source=fingerprint(stats)))
    assert all(s["on"]["penalty"]>s["off"]["penalty"] for s in scores.values())
    ref=read("accepted/1/plan.json")
    cases={}
    for code,(decision,a,b) in SCENARIOS.items():
        def refine(p,d,ctl,intent):
            assert intent["binding"]==ref["binding"]
            g,sizes=ref["graph"],ref["sizes"]
            pos,trace=repair(p,g,sizes,ref["plan"]["boxes"],ctl["seed"],.4,priorities(a,b))
            meta=dict(start=fingerprint(ref["plan"]),seed=ctl["seed"],budget=.4,weights=[a,b],trace=trace)
            if not pos:
                return dict(errors=["metric"],**meta)
            q=review_with_grid(p,g,sizes,pos,ctl["pitch"],ctl["seed"])
            if q["errors"]:
                return q|meta
            row={k:ref[k] for k in ("graph","sizes","rooms","source","binding")}|q|meta
            row["audit"]=audit_row(row,p["source_contract"])
            row["errors"]=row["audit"]["errors"]
            return row
        row=registered("counter/"+code,replacement=refine,decision=decision)["geometry_trial"]
        row["label"]="离线意图对照 "+code
        save("counter/"+code+"/plan.json",row)
        cases[code]=row
        print(code,row["errors"][:3],flush=True)
        if not row["errors"]:
            draw(row,HERE/f"counter/{code}/plan.png")
    out={}
    for key,r in cases.items():
        out[key]=dict(errors=r["errors"],weights=r["weights"],initial=r["start"])
        if not r["errors"]:
            ch=r["audit"]
            lobbies=[e["a"] for e in r["graph"]["relations"] if e.get("entrance_role")=="patient"]
            out[key].update(geometry=fingerprint(r["plan"]["boxes"]),clear=[ch["clear_widths_m"][k] for k in lobbies],
                            waiting_door=mean(d["door_to_door_m"] for d in ch["waiting_to_consult"].values()),
                            trips={k:t["indoor_m"] for k,t in ch["routes"].items()})
    pairs=[]
    for u,v in combinations(cases,2):
        if out[u]["errors"] or out[v]["errors"]:
            continue
        x,y=cases[u]["plan"],cases[v]["plan"]
        doors={d["id"]:d["point"] for d in y["doors"]}
        pairs.append(dict(names=[u,v],changed_rectangles=sum(x["boxes"][k]!=w for k,w in y["boxes"].items()),
                          moved_doors=sum(d["point"]!=doors[d["id"]] for d in x["doors"])))
    save("counter/results.json",dict(out=out,pairs=pairs))
    print(out,pairs)


if __name__=="__main__":
    run()
