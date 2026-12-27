"""Read four frozen conditional studies. Rebuild cuts and traces; never re-select a layout."""
from collections import Counter
from hashlib import sha256
from itertools import pairwise
import json

import networkx as nx
from shapely import LineString, union_all

from baseline import ROOT, save, replay, inputs
from entrance import offer, subgraph, entries, exterior_errors, check_posts, clear_strip, walks
from layout_engine.building_review import audit
from layout_engine.clinical_routes import clinical_witness
from layout_engine.coordination_graph import rotations
from layout_engine.fit_detail import cuts
from layout_engine.floor_check import envelope, passage_errors, support_plan
from layout_engine.metric_precision import box
from layout_engine.post_grid import posts
from layout_engine.role_access_audit import role_errors
from layout_engine.site import domain, anchors
from layout_engine.traffic import OPENINGS
from layout_engine.traffic_review import review
from routes import _trace


def load(name):
    raw = (ROOT / name).read_bytes()
    return json.loads(raw), sha256(raw).hexdigest()


def pose(shape, d, position):
    group = shape["region"]
    key = group["id"]
    x, y, _, _, index = position["state"][key]
    slot, direction = divmod(index, 8)
    options = [offer(key, group["members"], d["graph"], c["cp"]["boxes"])
               for c in shape["candidates"] if c["result"]["accepted"]]
    cells, _ = list(rotations(options[slot]))[direction]
    assert slot == position["chosen"][key] and set(cells) == set(group["members"])
    for k, r in cells.items():
        assert [x+r[0], y+r[1], x+r[2], y+r[3]] == [round(v*10) for v in position["boxes"][k]]
    return dict(options=len(options), slot=slot, pose=index, region_seed=shape["seed"])


def grid_check(p, g, sizes, item, shape):
    row = item["assembled"]
    plan = row["plan"]
    if "columns" not in plan:
        assert "grids" not in row and row["errors"] == ["enclosure"]
        return None
    trials = row["grids"]
    assert [r["seed"] for r in trials] == [17,18,19,20]
    assert [r["extra"] for r in trials] == [None,0,1,2]
    kept = next(r for r in reversed(trials) if r.get("status") in ("FEASIBLE","OPTIMAL"))
    pitch = plan["reference_pitch"]
    # Last failed attempt did not replace the most recent solved post grid.
    base = {k:v for k,v in plan.items() if k not in ("columns","grid","bays","shift_limit")}
    protected = support_plan(base, item["placement"] | dict(gate_anchor_tolerance=pitch), g, sizes)
    replay_grid = posts(protected, pitch, kept["seed"], kept["extra"], {}, budget=kept["budget"])
    assert all(plan[k] == v for k,v in replay_grid.items())
    errors = []
    report = check_posts(plan, shape, errors)
    assert report == item["posts"] and not errors and not report["door_hits"]
    assert not passage_errors(plan,g,sizes)
    assert all(domain(p).covers(box(x-.18,y-.18,x+.18,y+.18)) for x,y in plan["columns"])
    building = audit(p,g,sizes,plan)
    assert Counter(building["errors"]) == Counter(kept["errors"]) and "program" in building["errors"]
    return dict(kept_seed=kept["seed"], extra=kept["extra"], posts=report,
                full_errors=Counter(x.split()[0] for x in building["errors"]),
                trials=[dict(seed=r["seed"], status=r.get("status"), errors=len(r["errors"])) for r in trials],
                last_alternative_errors=trials[-1]["errors"])


def reach(p, g, plan, check, rooms, motif):
    """Trace every role/room from an allowed building door, and every cut between its endpoints."""
    nets = {}
    transit = {k for k,v in g["nodes"].items() if v.get("transit")}
    supported = bool(plan.get("columns"))
    obstacles = union_all([box(x-.18,y-.18,x+.18,y+.18) for x,y in plan.get("columns", [])])

    def path(cells, doors):
        record = dict(via=cells, cuts=[d["id"] for d in doors], centres=[d["point"] for d in doors])
        if supported:
            steps = _trace(plan, cells, doors)
            line = LineString(steps["polyline"])
            assert not line.intersects(obstacles) and all(v in steps["polyline"] for v in record["centres"])
            assert union_all([box(*plan["boxes"][k]) for k in cells if k in plan["boxes"]]).buffer(1e-7).covers(line)
            record.update(steps)
        return record

    crossings = {}
    for door in plan["doors"]:
        assert door["kind"] in ("door", "open", "interface") and door["id"] in check["verified"]
        a, b = door["a"], door["b"]
        crossings[door["id"]] = path([b,a] if b.startswith("@") else [a,b], [door])
        for role in door["roles"]:
            net = nets.setdefault(role, nx.Graph())
            assert not net.has_edge(a,b)
            net.add_edge(a,b,door=door)

    contract = p["source_contract"]
    rows, totals = {}, Counter()
    problems = role_errors(p,g,plan,check)
    assert not any(set(text.split()) & set(rooms) for text in problems)
    for k in rooms:
        r = contract["destination_obligations"][k]
        rows[k] = {}
        for role in r["roles"]:
            gates = ["@"+a for a in r["anchor_ids"][role]]
            net = nets[role].subgraph(transit | set(gates) | {k})
            gate = next(a for a in gates if nx.has_path(net,a,k))
            cells = nx.shortest_path(net,gate,k)
            assert set(cells[1:-1]) <= transit
            steps = path(cells, [net[u][v]["door"] for u,v in pairwise(cells)])
            assert not supported or steps["polyline"][0] == steps["centres"][0]
            rows[k][role] = steps
            totals[role] += 1
    assert totals == {"staff":15,"patient":12}
    # The additional ordered clinical test explicitly visits the office/waiting point.
    record = dict(graph=g, rooms=[motif["wait"], motif["office"], *motif["clinics"]])
    via = walks(record, plan, check)
    assert not via["exposed"]
    assert all(not any(r["local_rooms"].values()) for r in via["gates"].values()
               if r["role"] in ("logistics","waste"))
    assert all(not supported or rec["own_receiver"]["polyline"] for rec in via["gates"].values())
    for e in g["relations"]:
        if "clinical_route" not in e:
            continue
        witness = clinical_witness(g, e, set(check["verified"]))
        clinic = via["clinics"][e["b"]]
        for role, key in (("patient","patient"),("staff","no_wait")):
            assert witness[role] == clinic[key]["via"]
            if supported:
                assert via["arrivals"][role]["polyline"][-1] == clinic[key]["polyline"][0]
    assert via["counts"]["no_wait_post"] == (8 if supported else 0)
    return dict(permissions=totals, ordered_clinic_counts=via["counts"], roles=rows,
                openings=crossings, gate_hosts={k:v["own_receiver"] for k,v in via["gates"].items()})


def verify(p,d,number,label,shape):
    name = f"{label}/{number}.json"
    item, digest = load(name)
    assert item["building_pass"] is False
    pos, entry = item["placement"], item["entry"]
    assert pos["seed"] == item["seed"] == entry["seed"] == 17
    assert item["budget"] == 1.1 and pos["budget"] == item["budget"] - entry["deterministic"]
    assert pos["deterministic"] + entry["deterministic"] == item["total_cp"] <= item["budget"]
    picked = pose(shape,d,pos)
    graph = d["graph"]
    hosts = {e["a"] for e in graph["relations"] if e["type"] == "interface"}
    keys = hosts | set(shape["region"]["members"]) | set(shape["region"]["receivers"])
    g = subgraph(graph, keys, gates=True)
    sizes = {k:d["sizes"][k] for k in keys}
    assert replay.digest([g,sizes]) == replay.digest([item["graph"],item["sizes"]])
    rooms = sorted(keys & set(p["rooms"]))
    assert len(rooms) == 15 and len(p["rooms"]) == 193
    row = item["assembled"]
    plan = row["plan"]
    assert plan["boxes"] == pos["boxes"] and set(plan["boxes"]) == keys
    assert cuts(g,pos) == [{k:v for k,v in rec.items() if k!="path"} for rec in plan["doors"]]
    footprint = union_all([box(*v) for v in plan["boxes"].values()])
    assert footprint.geom_type == "Polygon" and domain(p).covers(footprint.buffer(.16,join_style="mitre"))
    env = envelope(plan)
    assert env == row["enclosure"] and not plan["courts"]
    assert env["shell_m2"] < p["gross"][0]
    grid = grid_check(p,g,sizes,item,footprint)
    aligned = label == "gates4"
    assert bool(grid) == aligned == (env["axis_holes"] == 0 and env["unassigned_m2"] == 0)
    gates = entries(plan)
    assert {e["b"][1:] for e in gates} == set(anchors(p)) and len(gates) == 5
    columns = plan.get("columns", [])
    assert not exterior_errors(p, plan | dict(doors=gates, columns=columns))
    offsets = {e["b"]:round(abs(e["point"][1-e["axis"]]-anchors(p)[e["b"][1:]][1-e["axis"]]),5)
               for e in gates}
    assert offsets == item["summary"]["entry_offsets"] and max(offsets.values()) <= d["concept"]["pitch"]
    check = review(g,sizes,dict(size=domain(p).bounds[2:],building=True,holes={},columns=columns),plan)
    assert check["areas"] == item["review"]["areas"]
    assert all(e.startswith("unassigned void") for e in check["errors"]) and bool(check["errors"]) != aligned
    needed = {e["id"] for e in g["relations"] if e["level"]=="must" and e["type"] in OPENINGS}
    assert len(needed) == len(plan["doors"]) == 31 and needed <= set(check["verified"])
    for k, area in check["areas"].items():
        assert sizes[k]["area"] - .001 <= area <= sizes[k]["cap"] + .001
    widths = {k:clear_strip(plan["boxes"][k], columns) for k,v in g["nodes"].items() if v.get("transit")}
    assert widths == item["widths"] and all(w+1e-6 >= sizes[k]["short"] for k,w in widths.items())
    walks_all = reach(p, g, plan, check, rooms, shape["motif"])
    print(name, picked, "grid", grid and grid["kept_seed"], "post count",len(columns),
          "gap", env["unassigned_m2"], "post strip", min(widths.values()) if grid else None,
          "31 openings, 5 gates", walks_all["permissions"],
          "with post traces" if grid else "graph only, no post verification", flush=True)
    return dict(source=name, sha256=digest, pick=picked, seed=item["seed"], placement_budget=item["budget"],
                placement_deterministic=item["total_cp"], graph_and_sizes_sha256=replay.digest([g,sizes]),
                anchors=offsets, openings=len(needed), areas_m2=check["areas"], widths_m=widths,
                with_posts=aligned, grid=grid, post_strip_min_m=min(widths.values()) if grid else None,
                shell_m2=env["shell_m2"], unassigned_m2=env["unassigned_m2"], axis_holes=env["axis_holes"],
                assembly_errors=row["errors"], rooms=rooms, missing_whole_floor=len(p["rooms"])-len(rooms),
                full_pass=False, access=walks_all)


def main():
    p,d = inputs(193)
    result = dict(scope="Independent partial readback. Use indoor door centres only. Free cases stopped before "
                        "post search: permissions and pre-post dimensions only. Each case omits 178 rooms. "
                        "The aligned arm changes both trunk alignment and face hints. No full-floor pass.",
                  gross=p["gross"], cases={})
    for n in (24,25):
        shape, source_hash = load(f"shape7/{n}.json")
        assert shape["graph"] == replay.digest(d["graph"])
        arms = {label:verify(p,d,n,label,shape) for label in ("free","gates4")}
        for field in ("rooms","graph_and_sizes_sha256","seed","placement_budget"):
            assert arms["free"][field] == arms["gates4"][field]
        result["cases"][str(n)] = dict(shape7_sha256=source_hash, **arms)
    name = "gates-check.json"
    if (ROOT/name).exists():
        assert load(name)[0] == result
    else:
        save(name,result)
    print("VERIFIED", name,load(name)[1],flush=True)


if __name__ == "__main__":
    main()
