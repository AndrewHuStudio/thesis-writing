"""Independent diagnostics of registered geometry. Cannot admit a floor."""
from copy import deepcopy
import json
from importlib import import_module
import sys
from unittest.mock import patch

from run import HERE
draw = import_module("experiments.codex-multinode-spine-1226.draw")
verify = import_module("experiments.codex-multinode-spine-1226.verify")
evaluate = verify.evaluate
from layout_engine.validation import measure
from layout_engine.concept_grid import review_with_grid
from layout_engine.role_access_audit import role_errors
from layout_engine.floor_check import passage_errors
from layout_engine.openings import common
from layout_engine.traffic_review import review
from layout_engine.site import domain
from layout_engine.fit_detail import cuts


def crossing(d, pos):
    """Counterexample to accepting a physical joint alone. No graph is certified here."""
    d, pos = deepcopy(d), deepcopy(pos)
    g = d["graph"]
    boxes = pos["boxes"]
    c,y = boxes["central"][:2]
    def put(k,l,b,r,t):
        boxes[k]=[round(v,1) for v in (c+l,y+b,c+r,y+t)]
    # Same exterior and all ten wings unchanged. Clean circulation now
    # intersects the work path. A supplemental staff door cannot grant a
    # clinical arrival through a corridor reserved for logistics.
    del boxes["riser"], g["nodes"]["riser"], d["sizes"]["riser"]
    boxes["north_tip"][2] = round(c-10.5,1)
    put("s3:01",-10.5,16.4,0,21)
    put("s112:01",-10.5,21,-3,25.1)
    put("bridge",-10.5,25.1,-3,30.3)
    boxes["supply_node"][1] = round(y+21,1)
    edges = [e for e in g["relations"] if not
             (e["id"].startswith("staff-link/") and {e["a"],e["b"]} & {"riser","bridge"})]
    for e in edges:
        if e["a"]=="riser":
            e["a"]="bridge"
    for a,b,typ,width in [("north_tip","bridge","open",2.4),("bridge","supply_node","door",1.1)]:
        edges.append(dict(id=f"probe/{a}/{b}",a=a,b=b,type=typ,width=width,level="must",
                          roles=["staff"],source="topology",basis="Conditional junction test only"))
    g["relations"]=edges
    wall=common(boxes["s3:01"],boxes["s2:01"])
    assert wall and wall[3]-wall[2]>=1.2
    return d, dict(boxes=boxes, gates=pos["gates"], status="BLOCKED_TRANSFER",
                   gate_anchor_tolerance=7.8, shared_wall=wall)


def picture(p,g,q,filename,other=False):
    style, label = draw._styles, draw._text
    red = "#b32812"
    def highlights(*args):
        rows=style(*args)
        for k,(fill,name,bold) in list(rows.items()):
            if k in q["summary"]["staff_nodes"]:
                rows[k] = (fill,"",False)
            if k in ({"supply_node","bridge"} if other else {"s3:01","s2:01","bridge"}):
                if k == "bridge":
                    name = "医护" if other else "医护 3 m"
                rows[k]=("#ff9875",name,True)
            if other and k in q["paths"]["clinical"] and not q["paths"]["clinical"][k]["witness"]:
                rows[k]=("#ffb798",name,bold)
        return rows
    def text(canvas,x,y,title,size,*a,**kw):
        if x==54 and y==53:
            title="共墙接通 · 医护路径中断" if other else "药房与取药窗口缺少共墙"
            return label(canvas,x,y,"未通过  /  "+title,size,red,True,"lm")
        return label(canvas,x,y,title,size,*a,**kw)
    with patch.object(draw,"_styles",highlights),patch.object(draw,"_text",text):
        draw.render(p,g,q,filename)


def examine(tag,other):
    root=HERE/f"{tag}-dual-193"
    record=json.loads((root/"study.json").read_bytes())
    d=record["compiled"]
    pos=record["geometry_trial"]["search"]["events"][0]["position"]["partition"]["diagnostic"]
    original=json.loads((HERE/"control/dual-control-193/study.json").read_bytes())["compiled"]
    assert d["problem"]==original["problem"]
    name="transfer" if other else "joint"
    if other:
        d,pos=crossing(d,pos)
    g,p,s=d["graph"],d["problem"],d["sizes"]
    check=review(g,s,dict(size=domain(p).bounds[2:],building=True,holes={},columns=[]),
                 dict(boxes=pos["boxes"],doors=cuts(g,pos),columns=[]))
    print(name,len(check["verified"]),check["errors"][:4],flush=True)
    row=review_with_grid(p,g,s,pos,7.8,17)
    if other and not row["plan"].get("columns"):
        from layout_engine.floor_check import support_plan
        from layout_engine.post_grid import posts
        from layout_engine.packing import Conflict
        for extra in [None,1]:
            rec=dict(offline=True, extra=extra, seed=17, budget=5)
            row["grids"].append(rec)
            try:
                source=support_plan(row["plan"],pos,g,s)
                extra_grid=posts(source,7.8,17,extra,rec,budget=5)
            except Conflict as exc:
                rec["errors"]=[str(exc)]
                continue
            row["plan"].update(extra_grid)
            break
    result=evaluate(p,g,s,pos,7.8,17,d["staff_network"]["nodes"],assembled=row,original=original["graph"])
    if result["plan"].get("columns"):
        plan=result["plan"]
        result["metric"]=measure(p,d|dict(version=g["version"]),plan)
        result["metric"]["errors"].extend(passage_errors(plan,g,s))
    result["roles"]=role_errors(p,g,result["plan"],result["review"])
    result["audited_graph"]=g
    result["pre_grid"]=check["errors"]
    result["summary"]["conditional"]=True
    result["summary"]["diagnostic_grid"]=bool(result["plan"].get("columns"))
    print(name,str(result["summary"])[:1400],str(result["source"])[:420],flush=True)
    with (root/(name+".json")).open("x",encoding="utf8") as f:
        json.dump(result,f,ensure_ascii=False,allow_nan=False)
    picture(p,g,result,root/(name+".png"),other)


if __name__=="__main__":
    examine(sys.argv[1], sys.argv[2]=="transfer")
