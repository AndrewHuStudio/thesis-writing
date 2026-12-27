"""Serial local review of this experiment's generated geometries. Never open earlier designs."""
from copy import deepcopy
from itertools import combinations
import json
from math import ceil, floor, dist
import networkx as nx
from commission import HERE, save
from entry import registered
from layout_engine.openings import common,point
from layout_engine.traffic_review import valid_cut
from layout_engine.concept_grid import review_with_grid
from layout_engine.validation import fingerprint
from polish import repair
from verify import audit_row
from run import delivery


def read(path):
    return json.loads((HERE/path).read_bytes())


def distribute(row,contract):
    # Only add accessible patient/staff connections between already-public
    # transit spaces if they shorten an actual transfer or join clinical teams.
    nodes=row["graph"]["nodes"]
    plan=row["plan"]
    public=nx.Graph([(d["a"],d["b"]) for d in plan["doors"] if "patient" in d["roles"]])
    via={k for k,n in nodes.items() if n.get("transit") and k in public}
    trips=[(x,y) for t in contract["journeys"] if t["role"]=="patient"
           for x,y in zip(t["stops"],t["stops"][1:]) if "@" not in (x,y)]
    # Clinical fronts sharing a work team should not require recrossing waiting.
    teams={}
    for name,w in row["audit"]["clinical_witnesses"].items():
        teams.setdefault(w["staff"][0],set()).add(w["patient"][1])
    for group in teams.values():
        trips.extend(combinations(sorted(group),2))
    log=[]
    row["crossings"]=log
    for a,b in combinations(sorted(via),2):
        if public.has_edge(a,b):
            continue
        wall=common(plan["boxes"][a],plan["boxes"][b])
        if not wall:
            continue
        i,c,l,h=wall
        test=public.copy()
        test.add_edge(a,b)
        saved=[]
        for x,y in trips:
            before,after=[nx.shortest_path_length(g.subgraph(via|{x,y}),x,y) for g in (public,test)]
            if before>after:
                saved.append([x,y,before,after])
        if not saved:
            continue
        width=2.4
        link=dict(id="transfer/"+a+"/"+b,a=a,b=b,type="open",roles=["patient","staff"],
                  level="must",source="local trial",basis="缩短委托复诊转检或同一团队诊疗段之间的绕行",width=width)
        rec=dict(pair=[a,b],wall=round(h-l,3),shorter=saved,opened=False)
        log.append(rec)
        for v in sorted(range(ceil((l+width/2+.3)*10-1e-6),floor((h-width/2-.3)*10+1e-6)+1),
                        key=lambda v:abs(v/10-(l+h)/2)):
            d=dict(id=link["id"],a=a,b=b,roles=link["roles"],width=width,kind="open",axis=i,point=point(i,c,v/10))
            if any(dist(d["point"],t["point"])<(width+t["width"])/2+.10 for t in plan["doors"]):
                continue
            if not valid_cut(d,link,{k:[plan["boxes"][k]] for k in (a,b)},dict(columns=plan["columns"])):
                continue
            row["graph"]["relations"].append(link)
            plan["doors"].append(d)
            result=audit_row(row,contract)
            if not result["errors"]:
                rec["opened"]=True
                row["audit"]=result
                public=test
                break
            row["graph"]["relations"].pop()
            plan["doors"].pop()
    return row


def finalize(p,d,ctl,intent):
    log=[]
    rows=[]
    seen=set()
    for stage in ("phase1","connected"):
        for path in sorted((HERE/stage).glob("seed*/attempts.json")):
            receipt=read(path.parent.relative_to(HERE)/"registration.json")
            assert receipt["binding"]==intent["binding"] and receipt["revisions"]["ground_study"]==1
            for original in read(path.relative_to(HERE)):
                if "plan" not in original or not original["plan"].get("columns"):
                    continue
                row=deepcopy(original)
                assert row["rooms"]==p["source_contract"]["rooms"] and row["binding"]==intent["binding"]
                row["parent"]=str(path.relative_to(HERE).as_posix())
                key=fingerprint(row["plan"])
                if key in seen:
                    continue
                seen.add(key)
                seed=row["seed"]
                rec=dict(path=row["parent"],seed=seed,input_hash=key,initial=row["errors"])
                log.append(rec)
                if row["errors"] and "gross" in row["errors"]:
                    # Subtract both the previous layout work and the joint door budget.
                    used=sum(t["time"]+sum(x["time"] for x in t.get("metric",[]))+
                             (.1 if "metric" in t else 0) for t in row["events"])
                    left=ctl["global"]*ctl["rounds"]/4-used-.1
                    rec["remaining"]=left
                    if left<=0:
                        continue
                    pos,m=repair(p,row["graph"],row["sizes"],row["plan"]["boxes"],seed,min(.4,left))
                    rec["metric"]=m
                    if not pos:
                        continue
                    a=review_with_grid(p,row["graph"],row["sizes"],pos,ctl["pitch"],seed)
                    row.update(a)
                if row["errors"]:
                    rec["rejected"]=row["errors"]
                    continue
                row["audit"]=audit_row(row,p["source_contract"])
                if row["audit"]["errors"]:
                    rec["rejected"]=row["audit"]["errors"]
                    continue
                row.pop("check",None)
                row=distribute(row,p["source_contract"])
                rec.update(output_hash=fingerprint(row["plan"]),added=row["crossings"])
                rows.append(row)
    save("accepted/lineage.json",log)
    return dict(results=rows,errors=[] if rows else ["no complete geometry"])


if __name__=="__main__":
    s=registered("accepted",replacement=finalize,decision="本次试验同合同候选复核，按原预算扣除已用量，检查转检与接诊绕行")
    delivery("accepted",s["geometry_trial"]["results"])
