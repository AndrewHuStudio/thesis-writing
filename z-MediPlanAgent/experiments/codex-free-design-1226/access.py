"""Stage 3, measured entrance landing and transfer checks. No new geometry."""
import networkx as nx
from shapely import box
from finish import read,save
from layout_engine.openings import common


def check(row,c):
    r=row["rooms"]
    plan=row["plan"]
    valid=row["audit"]["verified"]
    doors=[d for d in plan["doors"] if d["id"] in valid]
    patients=nx.Graph([(d["a"],d["b"]) for d in doors if "patient" in d["roles"]])
    links=row["graph"]["relations"]
    boxes=plan["boxes"]
    issues=[]
    arrivals={}
    for e in links:
        if e.get("entrance_role")!="patient":
            continue
        a=e["a"]
        d=next(x for x in doors if x["id"]==e["id"])
        w=d["width"]
        i=d["axis"]
        j=1-i
        pt=d["point"]
        sign=1 if boxes[a][i]==pt[i] else -1
        near=pt[i]+sign*.1
        far=pt[i]+sign*3.1
        x=sorted([near,far])
        y=[pt[j]-w/2,pt[j]+w/2]
        if i==1:
            x,y=y,x
        landing=box(x[0],y[0],x[1],y[1])
        clear=box(*boxes[a]).buffer(-.099,join_style="mitre").covers(landing) and not any(
            landing.intersection(box(u-.18,v-.18,u+.18,v+.18)).area>1e-7 for u,v in plan["columns"])
        served=[k for k,b in c["destination_obligations"].items() if "patient" in b["roles"]
                and read("preflight/study.json")["intent"]["groups"][r[k]["service"]]==a]
        required=max(row["sizes"][a]["area"],16+2.4*len(served))
        out=[k for k in patients[a] if not k.startswith("@")]
        area=row["audit"]["areas"][a]
        strip=row["audit"]["clear_widths_m"][a]
        arrivals[a]=dict(served=served,door=pt,clear_m=w,required_m2=required,net_m2=area,clear_strip_m=strip,
                         depth_3m_clear=clear,patient_branches=out)
        if not clear or area<required or strip<row["sizes"][a]["short"] or len(out)<2:
            issues.append("arrival "+a)
    imaging={}
    for k,u in r.items():
        if u["kind"]!="imaging":
            continue
        def unit(kind):
            return [key for key,s in r.items() if s["kind"]==kind and s["service"]==u["service"]]
        waiting=[q for q in unit("hall") if patients.has_edge(q,k)]
        registration=[q for q in unit("registration") if any(common(boxes[q],boxes[v]) for v in waiting)]
        controls=[d for d in doors if k in (d["a"],d["b"]) and d["roles"]==["staff"]
                  and {d["a"],d["b"]}.intersection(unit("staff_support"))]
        direct=set(arrivals)&set(patients[k])
        routes={key:trip["indoor_m"] for key,trip in row["audit"]["routes"].items() if k in trip["stops"]}
        imaging[k]=dict(waiting=waiting,registration=registration,controlled_doors=controls,
                        direct_from_arrival=sorted(direct),trip_totals_m=routes)
        if not waiting or not registration or not controls or direct or any(t in patients for t in unit("staff_support")):
            issues.append("image "+k)
    return dict(arrivals=arrivals,imaging=imaging,issues=issues)


if __name__=="__main__":
    assert read("accepted/comparison.json")["passed"] and len(read("counter/results.json")["out"])==3
    results={i:check(read(f"accepted/{i}/plan.json"),read("frozen.json")["contract"]) for i in (1,2,3)}
    save("access.json",results)
    for i,r in results.items():
        print(i,r["issues"],[(k,v["depth_3m_clear"],v["patient_branches"]) for k,v in r["arrivals"].items()])
