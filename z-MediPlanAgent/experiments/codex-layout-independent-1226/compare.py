"""Recheck actual local coordinates. Global acceptance is always recorded separately."""
from collections import Counter
from math import dist
import sys

from inventory import inputs
from record import read, events, draw, IMAGES, OUT, save, checkpoint
from measure import admitted, summarize_inventory, clear_strip
from local_check import inspect_region
from layout_engine.post_grid import posts
from layout_engine.packing import Conflict
from layout_engine.boundaries import column_audit


def regional(label):
    p,d = inputs(193)
    s = read(OUT/label/"193.json")["study"]
    inventory = OUT/("05" if label in ("05","06","07") else "before")/"193-inventory.json"
    summary = summarize_inventory(p,d,read(inventory))
    batch = []
    for e in events(s):
        part = e["position"]["partition"]
        regions = {}
        for r in part["local"]:
            plan,m = inspect_region(p,d,part,r)
            regions[r["region"]] = {"plan":plan,"audit":m,"admitted":bool(r["offer"])}
        batch.append(dict(inventory=admitted(summary,e),regions=regions))
    save(OUT/label/"regions.json", batch)
    return batch


def totals(batch):
    output = []
    for t in batch:
        accepted = [z["audit"] for z in t["regions"].values() if z["admitted"]]
        counts = Counter()
        for a in accepted:
            counts.update(a.get("form",{}).get("multi_room_hosts",{}))
        output.append(dict(inventory=t["inventory"],admitted=len(accepted),forms=dict(counts),
            closed_holes=sum(a.get("axis_holes",0) for a in accepted),
            failed_rechecks=sum(bool(a["errors"]) for a in accepted),
            total_unassigned_m2=round(sum(a.get("unassigned_m2",0) for a in accepted),3)))
    return output


def inspect(label):
    batch = regional(label)
    print(label, totals(batch))
    for t in batch:
        for k,z in t["regions"].items():
            a = z["audit"]
            if not z["plan"]:continue
            print(k, int(z["admitted"]), a["room_count"],a["net_m2"],a["unassigned_m2"],
                  a["enclosed_m2"], a["room_absolute_deviation_m2"],a["min_strip_m"],a["form"]["multi_room_hosts"],
                  a["errors"][:1])


def draw_region(label, turn, number, title, *, prefix=""):
    _,d = inputs(193)
    data = read(OUT/label/"regions.json")[turn]["regions"][f"region/{number}"]
    plan = data["plan"]
    a = data["audit"]
    assert plan and not a["missing_members"] and a["verified_cuts"]==a["openings"]
    h = {}
    grid = dict(scope="离线区域独立试柱，非整层柱网。保留原开口。")
    try:
        detail = posts(plan,d["concept"]["pitch"],17+turn,None,h)
    except Conflict as exc:
        grid["errors"]=[str(exc)]
    else:
        plan = plan | detail
        cols = plan["columns"]
        grid.update(column_audit(plan),max_bay_m=max((dist(cols[i],cols[j]) for i,j in plan["bays"]),default=None),
                    min_strip_m=min(clear_strip(plan["boxes"][k],cols) for k in a["strip_widths_m"]),
                    actual=detail)
    grid["solver"]=h
    save(OUT/label/f"regional-{turn}-{number}.json",dict(plan=plan,audit=a,offline_grid=grid))
    g = d["graph"]
    nodes = {k:v | dict(name="诊廊") if v["kind"]=="traffic" and v["name"]==k else v
             for k,v in g["nodes"].items()}
    file=IMAGES/f"{prefix}193-{label}-{turn}-{number}.png"
    draw(plan,g | dict(nodes=nodes),file,title)
    return "images/"+file.name, dict(area=a["net_m2"],unassigned_m2=a["unassigned_m2"],
        closed_m2=a["enclosed_m2"],host_faces=a["form"]["multi_room_hosts"],
        room_count=a["room_count"],openings=a["verified_cuts"],min_strip_m=a["min_strip_m"],
        deviation_m2=a["room_absolute_deviation_m2"],errors=a["errors"],
        support_check={k:v for k,v in grid.items() if k!="actual"})


if __name__=="__main__":
    for label in sys.argv[1:]:
        inspect(label)
