"""Place fresh joint alternatives and the five commissioned entry hosts together."""
import json
import sys
from math import ceil

from baseline import PREV, ROOT, save, inputs, replay
sys.path.insert(0, str(PREV / "local"))
from probe import walks
from joint import subgraph, site_guard, coordinate, receiving_face, OPENINGS, structural_limits
from layout_engine.traffic import validate_graph
from layout_engine.site import anchors,domain
from layout_engine.floor_check import assemble,entries,passage_errors
from layout_engine.openings import exterior_errors
from layout_engine.traffic_review import review
from layout_engine.building_review import check_posts
from layout_engine.clinical_routes import clinical_witness
from layout_engine.metric_precision import box
from measure import clear_strip
from shapely import union_all, Polygon


def offer(unit, members, graph, boxes):
    keys = set(members)
    origin = [min(boxes[k][j] for k in keys) for j in (0,1)]
    cells = {k:[round(v-origin[i%2],5) for i,v in enumerate(boxes[k])] for k in sorted(keys)}
    ports, links = {}, []
    for e in graph["relations"]:
        a,b = e["a"],e["b"]
        if a in keys and b in keys:
            links.append(e)
        elif (a in keys) != (b in keys) and e["level"] == "must" and e["type"] in OPENINGS:
            if b in keys:
                a,b = b,a
            ports[e["id"]] = receiving_face(boxes[a],boxes[b])
            links.append(e | dict(a=a,b="@"+b,type="interface"))
    return dict(unit=unit, ports=ports, graph=dict(relations=links),
                result=dict(status="verified",plan=dict(boxes=cells)))


def review_local(p, g, sizes, q, h, pitch, seed):
    result = dict(placement=q, building_pass=False)
    if "boxes" not in q:
        return result
    assert set(q["boxes"]) == set(g["nodes"])
    row = result["assembled"] = assemble(p,g,sizes,q | dict(gate_anchor_tolerance=pitch),pitch,seed)
    if "plan" not in row:
        return result
    plan = row["plan"]
    errors = result["errors"] = []
    footprint = union_all([box(*v) for v in plan["boxes"].values()])
    if footprint.geom_type != "Polygon" or not domain(p).covers(footprint.buffer(.16,join_style="mitre")):
        errors.append("footprint")
    gates = entries(plan)
    errors.extend(exterior_errors(p, plan | dict(doors=gates,columns=plan.get("columns",[]))))
    offsets = {d["b"]:round(abs(d["point"][1-d["axis"]]-anchors(p)[d["b"][1:]][1-d["axis"]]),5)
               for d in gates}
    assert len(offsets)==len(anchors(p))==5 and max(offsets.values())<=pitch+1e-6
    if not plan.get("columns"):
        errors.append("no supported grid")
    else:
        result["posts"] = check_posts(plan,footprint,errors)
        errors.extend(passage_errors(plan,g,sizes))
        if any(not domain(p).covers(box(x-.18,y-.18,x+.18,y+.18)) for x,y in plan["columns"]):
            errors.append("post setback")
    holes = {f"yard{i}":Polygon(y["outline"]).bounds for i,y in enumerate(plan["courts"])}
    site = dict(size=domain(p).bounds[2:],building=True,holes=holes,columns=plan.get("columns",[]))
    check = result["review"] = review(g,sizes,site,plan)
    errors.extend(e for e in check["errors"] if not e.startswith("unassigned void"))
    if check["areas"]["hall"] < p["brief"]["lobby"]:
        errors.append("lobby")
    required = {e["id"] for e in g["relations"] if e["level"]=="must" and e["type"] in OPENINGS}
    verified = set(check["verified"])
    assert required == {d["id"] for d in plan["doors"]}
    if required - verified:
        errors.append("unverified openings")
    routes = [e for e in g["relations"] if "clinical_route" in e]
    result["clinical"] = {e["b"]:clinical_witness(g,e,verified) for e in routes}
    assert len(routes) == len(h["clinics"])
    record = dict(graph=g,rooms=[h["wait"],h["office"],*h["clinics"]])
    paths = result["walks"] = walks(record,plan,check)
    if paths["exposed"] or not all(result["clinical"].values()):
        errors.append("access")
    if any(not d["own_receiver"] or not d["own_receiver"].get("polyline") for d in paths["gates"].values()):
        errors.append("gate trace")
    widths = result["widths"] = {k:clear_strip(plan["boxes"][k],site["columns"])
                                  for k,v in g["nodes"].items() if v.get("transit")}
    env = row["enclosure"]
    result["summary"] = dict(openings=len(required),verified=len(required & verified),
        rooms=len(set(p["rooms"]) & set(g["nodes"])),nodes=len(g["nodes"]),entry_offsets=offsets,
        columns=len(site["columns"]),min_strip_m=min(widths.values()),court_count=len(holes),
        shell=env["shell_m2"],unassigned=env["unassigned_m2"],holes=env["axis_holes"],
        errors=errors,counts=paths["counts"],assembly_errors=row["errors"])
    return result


def connect(p, d, region, h, options, *, seed=17, budget=1.1, close=True):
    pitch = d["concept"]["pitch"]
    members = set(region["members"])
    g = d["graph"]
    hosts = {e["a"] for e in g["relations"] if e["type"] == "interface"}
    trunk = hosts | set(region["receivers"])
    local = validate_graph(subgraph(g,members | trunk, gates=True))
    sizes = {k:d["sizes"][k] for k in local["nodes"]}
    key = region["id"]
    working = local | dict(nodes={k:v | dict(group=key) if k in members else v
                                  for k,v in local["nodes"].items()})
    def guard(m,r):
        structural_limits(m,r,d["concept"])
        site_guard(m,{k:v for k,v in r.items() if k in trunk},g,sizes,pitch)
        if key in r and close:
            # Close the trunk cycle at a wall; there is no new traversable edge.
            m.add(r[h["staff"]][1] == r[h["patient"]][3])
            m.add(r[h["staff"]][0] == r[h["patient"]][0])
            m.add(r["hall"][0] == r[h["staff"]][2])
            m.add(r[h["patient"]][2] == r[h["staff"]][2])
    kw = dict(exact=True,frontage_probe=True,constrain=guard,
              gate_anchor_tolerance=pitch,report_time=True,seed=seed)
    base = coordinate(p,subgraph(working,hosts,gates=True),sizes,{},budget=.2,**kw)
    share = budget-base["deterministic"]
    cp = coordinate(p,working,sizes,{key:options},budget=share,hint=base.get("state"),
                    guide_faces={key:{k:"E" for k in options[0]["ports"]}} if close else None,
                    compact_occupancy=True,**kw)
    check = review_local(p,local,sizes,cp,h,pitch,seed)
    return dict(graph=local,sizes=sizes,seed=seed,entry=base,budget=budget,
                total_cp=cp["deterministic"]+base["deterministic"],**check)


def main(label, source, numbers):
    p,d = inputs(193)
    for i in numbers:
        r = json.loads((ROOT / f"{source}/{i}.json").read_bytes())
        assert r["graph"] == replay.digest(d["graph"])
        group = r["region"]
        opts = [offer(group["id"],group["members"],d["graph"],q["cp"]["boxes"])
                for q in r["candidates"] if q["result"]["accepted"]]
        if not opts:
            print("no offer",i,flush=True)
            continue
        result = connect(p,d,group,r["motif"],opts,close="--free" not in sys.argv)
        save(f"{label}/{i}.json",result)
        print(i,result["entry"]["status"], result["placement"]["status"],result["total_cp"],
              result.get("summary",result.get("assembled",{}).get("errors")),flush=True)


if __name__ == "__main__":
    main(sys.argv[1],sys.argv[2],[a for a in sys.argv[3:] if a!="--free"] or ("24","25"))
