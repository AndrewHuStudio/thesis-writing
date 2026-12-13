"""Independent replay and consistency checks for archived 02F evidence."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from itertools import combinations
from math import dist
from pathlib import Path
from statistics import mean
import xml.etree.ElementTree as xml
from shapely import union_all, Polygon
from shapely.affinity import affine_transform

from experiments.layout02f_run import F,SOURCES,checked,read,save,audit_layout,evaluate,fingerprint
from experiments.layout_scale_metrics import shape
from tools.layout_embedding import formal_graph


def canonical_options(foot):
    for a,b,c,d in [(1,0,0,1),(0,1,1,0)]:
        for i in [-1,1]:
            for j in [-1,1]:
                x,y = foot.envelope.centroid.coords[0]
                yield affine_transform(foot,[a*i,b*i,c*j,d*j,-i*(a*x+b*y),-j*(c*x+d*y)])


def similarities(items):
    stats = []
    for a,b in combinations(sorted(items),2):
        first = next(canonical_options(items[a]))
        best = max((first & p).area/(first | p).area for p in canonical_options(items[b]))
        stats.append(dict(pair=[a,b],max_iou=best))
    return sorted(stats,key=lambda x:-x["max_iou"])


def check_sheet(folder,audit):
    root = xml.parse(folder/"plan.svg")
    entrances = {o["from_id"]:o for o in audit["openings"] if o["to_id"] is None}
    arrows = {node.get("data-entry"):node for node in root.iter() if node.get("data-entry")}
    assert set(arrows)==set(entrances)
    assert {o["id"] for o in audit["openings"]}=={n.get("data-door") for n in root.iter() if n.get("data-door")}
    assert {r["id"] for r in audit["spaces"]}=={n.get("data-space") for n in root.iter() if n.get("data-space")}
    plan = read(folder/"floor_layout.json")
    x,y = shape(plan["site"]["boundary"]).envelope.centroid.coords[0]
    scale = 10000/{17:150,21:225,23:160,63:325,154:575}[len(audit["spaces"])]
    for k,o in entrances.items():
        a,b = o["midpoint_m"]
        point = tuple(map(float,arrows[k].get("points").split()[0].split(",")))
        assert arrows[k].get("fill")=="#c32931" and dist(point,(1765+(a-x)*scale,1450-(b-y)*scale))<.01
        assert dist(o["approach"]["points_m"][-1],(a,b))<1e-7
    return len(arrows)


def verify(dest):
    data = read(dest/"metrics.json")
    assert Counter(t["phase"] for t in data)==dict(control=12,pilot=19,repeat=19,main=95,site=9)
    scores = defaultdict(list)
    for row in data:
        if row["phase"]=="main":
            scores[row["n"],row["mode"]].append(row)
    results = []
    for (n,mode),batch in sorted(scores.items()):
        assert sorted(t["seed"] for t in batch)==list(range(2027,2032))
        results.append(dict(n=n,mode=mode,generated=sum(t["geometry"] for t in batch),
                       different_hashes=len({t["sha256"] for t in batch}),
                       room_only=sum(t["used"]==t["tested"] for t in batch),
                       full=sum(t["passed"] for t in batch),
                       full_and_allowance=sum(t["passed"] and t["allowance_ok"] for t in batch),
                       patient=mean(t["patient"] for t in batch)))
    replays,arrows,drawings = 0,0,0
    morphology,continuous = {},[]
    for n,source in SOURCES.items():
        path = dest/str(n)
        with checked(source) as (store,inp):
            assert inp==read(path/"inputs.json")
            graph = formal_graph(inp["spatial_topology"])
            if n==35:
                witnesses = read(path/"preflight.json")["K33"]
                assert len(witnesses)==4 and not list(path.rglob("floor_layout.json"))
                assert all(all(graph.has_edge(u,v) for u in left for v in right) for left,right in witnesses)
                continue
            original = {v["id"]:v["room_id"] for v in inp["spatial_topology"]["instances"]}
            forms = {}
            for file in sorted(path.glob("*/*/*/result.json")):
                folder = file.parent
                rec = read(file)
                source_input = read(folder/"inputs.json") if rec["phase"]=="site" else inp
                assert all(inp[k]==source_input[k] for k in ("design_brief","spatial_topology"))
                assert fingerprint(source_input)==rec["input_hash"]
                if rec["status"]=="no_siting":
                    assert rec["phase"]=="site" and all(t[1]==0 for t in rec["trials"])
                    continue
                layout = read(folder/"floor_layout.json")
                assert layout["site"]==source_input["site"]
                assert {r["id"]:r["room_id"] for r in layout["spaces"]}==original
                audit = audit_layout(store,layout)
                assert fingerprint(audit)==fingerprint(read(folder/"audit.json")) and audit["status"]=="passed"
                assert fingerprint(evaluate(layout,audit))==fingerprint(read(folder/"usage.json"))
                assert {frozenset((o["from_id"],o["to_id"])) for o in audit["openings"]
                        if o["to_id"] is not None}==set(map(frozenset,graph.edges))
                assert abs(read(folder/"land.json")["residual"])<1e-5
                assert not read(folder/"routes.json")["blocked"]
                arrows += check_sheet(folder,audit)
                drawings += 1
                if rec["phase"]=="repeat":
                    assert layout==read(path/"pilot"/rec["strategy"]/"2026/floor_layout.json")
                    replays += 1
                if rec["phase"] in ("main","pilot"):
                    polygons = {r["id"]:shape(r) for r in layout["spaces"]}
                    graph_groups = []
                    for unit in rec["units"]:
                        branch = unit["branch"]
                        group = union_all([polygons[k] for k in [branch,*graph[branch]]
                                           if k not in rec["hubs"]])
                        graph_groups.append(isinstance(group,Polygon) and not group.interiors)
                    assert all(graph_groups)
                    continuous.extend(graph_groups)
                    if rec["phase"]=="pilot":
                        forms[rec["strategy"]] = union_all(list(polygons.values()))
            if forms:
                morphology[n] = similarities(forms)
            print(n,"checked",drawings,flush=True)
    assert drawings==152 and replays==19
    out = dict(rechecked=drawings,arrows=arrows,repeat_equal=replays,connected_units=len(continuous),
               results=results,normalized_footprints=morphology)
    save(dest/"verification.json",out)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path,nargs="?",default=F)
    verify(parser.parse_args().root)
