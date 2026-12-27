"""Offline replay and inspection of conditional receiver geometry, never a floor publication."""
import json
import sys
from itertools import pairwise
from pathlib import Path

import networkx as nx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent / "codex-layout-independent-1226"))
import replay
from inventory import inputs
from render import GATES, draw
from routes import _trace
from layout_engine.concept_grid import anchored
from layout_engine.floor_check import assemble, passage_errors
from layout_engine.layer_search import assess
from layout_engine.packing import Conflict
from layout_engine.post_grid import posts
from layout_engine.site import domain, anchors
from layout_engine.traffic_review import review

OUT = replay.ACCEPTANCE / HERE.name


def read(file):
    return json.loads(file.read_bytes())


def run(n, label):
    baseline = read(replay.OUT / "10" / f"{n}.json")["metadata"]
    replay.OUT = OUT / label
    replay.replay(n, "registered")
    record = read(replay.OUT / "registered" / f"{n}.json")["metadata"]
    assert all(record[k] == baseline[k] for k in ("model", "seed", "topology", "input_sha256"))


def supports(plan, graph, specs, pitch, seed):
    # Diagnostic only. A successful support check never waives enclosure.
    widths = {k: specs[k]["short"] for k, v in graph["nodes"].items() if v.get("transit")}
    attempts = []
    variants = [(extra, None) for extra in (None, 0, 1, 2)]
    variants.extend((None, grid) for grid in anchored(plan, pitch)[:6])
    for i, (extra, grid) in enumerate(variants):
        rec = dict(extra=extra, reference=grid)
        attempts.append(rec)
        try:
            result = posts(plan | dict(_strip_widths=widths), pitch, seed+i if grid is None else seed,
                           extra, rec, reference=grid)
        except Conflict as exc:
            rec["reason"] = str(exc)
            continue
        plan.update(result)
        rec["strip_errors"] = passage_errors(plan, graph, specs)
        break
    return attempts


def walks(p, g, plan, check, pair):
    waiting, office = pair
    service = p["rooms"][waiting]["service"]
    clinics = [k for k, r in p["rooms"].items() if k in g["nodes"] and r["service"] == service
               and (r["kind"] == "consultation" or (r["kind"] == "clinical" and "诊室" in r["name"]))]
    transit = {k for k, v in g["nodes"].items() if v.get("transit")}
    routes = []
    for role, origin, via in (("patient", "@main", waiting), ("staff", "@staff", office)):
        net = nx.Graph()
        for d in plan["doors"]:
            if role in d["roles"] and d["id"] in check["verified"] and d["kind"] != "window":
                net.add_edge(d["a"], d["b"], cut=d)
        for a, b in [(origin, via), *((via, k) for k in clinics)]:
            sub = net.subgraph(transit | {a, b})
            if a not in sub or b not in sub or not nx.has_path(sub, a, b):
                routes.append(dict(role=role, start=a, end=b, connected=False))
                continue
            cells = nx.shortest_path(sub, a, b)
            doors = [net[u][v]["cut"] for u, v in pairwise(cells)]
            entry = dict(role=role, cells=cells, connected=True, ids=[d["id"] for d in doors],
                         centres=[d["point"] for d in doors], before_columns=not bool(plan.get("columns")))
            if plan.get("columns"):
                entry.update(_trace(plan, cells, doors))
            routes.append(entry)
    return routes


def inspect(n, *, refit=False):
    p, d = inputs(n)
    saved = read(OUT / "06/registered" / f"{n}.json")
    study = saved["study"]
    event = (study["geometry_trial"]["search"] if n == 193 else study["search"][0]["solver"])["events"][0]
    joint = event["position"]["partition"]["joint_macro"]["capacity_refinement"]["joint_receivers"]
    pos = joint["witness"] | dict(partition={"joint_macro": {"capacity_refinement": {}}})
    keys = pos["boxes"].keys()
    g = d["graph"]
    group = g | dict(nodes={k: v for k, v in g["nodes"].items() if k in keys},
                     relations=[e for e in g["relations"] if e["a"] in keys
                                and (e["b"] in keys or e["b"].startswith("@"))])
    sizes = {k: d["sizes"][k] for k in keys}
    seed = saved["metadata"]["seed"]
    pitch = d["concept"]["pitch"]
    rooms = {k: v for k, v in p["rooms"].items() if k in keys}
    if refit:
        row, trace = assess(p | dict(rooms=rooms), group, sizes, d["concept"], pos,
                            study["trials"][0]["control"], seed)
    else:
        row, trace = assemble(p, group, sizes, pos, pitch, seed), []
    plan = row["plan"]
    checks = supports(plan, group, sizes, pitch, seed)
    site = dict(size=domain(p).bounds[2:], building=True, holes={}, columns=plan.get("columns", []))
    check = review(group, sizes, site, plan)
    routes = walks(p, group, plan, check, joint["service_pair"])
    gate_offsets = {}
    for door in plan["doors"]:
        if door["kind"] == "interface":
            j = 1-door["axis"]
            gate_offsets[door["id"]] = round(abs(door["point"][j]-anchors(p)[door["b"][1:]][j]), 4)
    assert max(gate_offsets.values()) <= pitch + 1e-6
    cuts = {door["id"] for door in plan["doors"]}
    summary = dict(input_rooms=n, present=len(rooms), spaces=len(keys), openings=len(cuts),
                   verified_cuts=len(cuts.intersection(check["verified"])), gate_offsets_m=gate_offsets,
                   column_count=len(plan.get("columns", [])), void_m2=row["enclosure"]["unassigned_m2"],
                   unassigned_count=len(row["gaps"]), review_errors=check["errors"],
                   all_reported_legs_connected=all(v["connected"] for v in routes), scope="partial only")
    label = f"{n}-refit" if refit else f"{n}-joint"
    replay.save(OUT / (label + ".json"), dict(summary=summary, steps=trace, geometry=row, cuts=check,
                                             grid_attempts=checks, routes=routes))
    # Display names only. IDs, coordinates and verified door points remain unchanged.
    names = dict(hall="公共大厅", east="东侧通道", staff_node="医护通道", supply_node="清洁后勤通道",
                 dirty_node="污物通道", local1_staff="内科工作廊")
    names.update({k: "内科通道" + str(int(k.split("_")[-1])+1) for k in keys if k.startswith("local1_public_")})
    nodes = {k: v | dict(name=names.get(k, v["name"]) if v["name"] == k else v["name"])
             for k, v in group["nodes"].items()}
    GATES.update({"in": "清洁", "out": "污物", "side": "侧入口"})
    title = f"{n} 房任务  ·  局部 {len(rooms)} 房  /  未通过" if not refit else "46 房任务  ·  局部回修  /  未通过"
    draw(plan, group | dict(nodes=nodes), HERE / "images" / (label + ".png"), title)
    print(label, summary, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        run(int(sys.argv[1]), sys.argv[2])
    else:
        for number in (46, 80, 193):
            inspect(number)
        inspect(46, refit=True)
