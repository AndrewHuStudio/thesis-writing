"""Recompute geometric diagnostics and audit the local sample pool without changing source files."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from math import dist
from pathlib import Path
import sys

import networkx as nx
import numpy as np
from shapely import LineString, Polygon, get_parts, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.medigraph import DATASETS
from core.workspace import ACCEPTANCE, ROOT
from experiments.layout_scale_metrics import shape
from tools.layout_embedding import formal_graph, mask_cells, room_sizes
from tools.layout_geometry.audit import fingerprint

B = ACCEPTANCE / "layout-multiscale-20261212"
C = ACCEPTANCE / "layout02c-20261212"
DATA = DATASETS


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def cases():
    manifest = read(DATA / "manifest.json")
    reviewed = {x["sample_id"]: x for x in map(json.loads, (DATA / "access_review/direct_access.jsonl")
                                                .read_text(encoding="utf-8").splitlines())}
    features = np.load(DATA / "features/node_features.npy", allow_pickle=False)
    rows, counts, levels, relations = [], Counter(), Counter(), Counter()
    for sample in manifest["samples"]:
        files = sample["files"]
        key = sample["sample_id"]
        mismatches = [k for k, file in files.items() if
                      sha256((ROOT.parent / file["path"]).read_bytes()).hexdigest() != file["sha256"]]
        raw = read(ROOT.parent / files["annotation"]["path"])
        spaces = {s["id"]: s for s in raw["spaces"]}
        levels.update(s["level"] for s in spaces.values())
        counts.update(s["type"] for s in spaces.values())
        relations.update(r["type"] for r in raw["relations"])
        graph = nx.Graph()
        graph.add_nodes_from(reviewed[key]["space_ids"])
        graph.add_edges_from(reviewed[key]["access"])
        assert set(graph) <= set(spaces)
        invalid, consult = [], []
        for sid, s in spaces.items():
            p = Polygon(s["polygon_px"])
            if not p.is_valid or not p.area:
                invalid.append(sid)
                continue
            if s["level"] == "room" and s["type"] == "consultation" and sid in graph:
                rect = p.minimum_rotated_rectangle
                a, b, c = list(rect.exterior.coords)[:3]
                dims = sorted([dist(a, b), dist(b, c)])
                links = sorted(spaces[other]["type"] for other in graph[sid])
                consult.append(dict(id=sid, aspect=dims[1]/dims[0], fill=p.area/rect.area, links=links))
        rows.append(dict(sample=key, project=sample["project"], grade=sample["sample_class"],
                         classification=sample["classification_status"], hashes_differ=mismatches,
                         n=len(spaces), invalid=invalid, with_area=sum("area_ratio" in s for s in spaces.values()),
                         openings=sum(len(r.get("openings", [])) for r in raw["relations"]),
                         courtyard=sum(s["type"] == "courtyard" for s in spaces.values()),
                         hall=sum(s["type"] == "hall" for s in spaces.values()),
                         corridor=sum(s["type"] == "corridor" for s in spaces.values()),
                         reviewed_nodes=len(graph), reviewed_edges=graph.number_of_edges(),
                         planar=nx.check_planarity(graph)[0], consult=consult))
    stats = {}
    for grade in ("all", "A", "B", "C", "C_15_25"):
        subset = [r for r in rows if grade == "all" or grade == r["grade"] or
                  (grade == "C_15_25" and r["grade"] == "C" and 15 <= r["n"] <= 25)]
        rooms = [v for r in subset for v in r["consult"]]
        stats[grade] = dict(sheets=len(subset), with_court=sum(bool(r["courtyard"]) for r in subset),
                            with_hall_and_corridor=sum(bool(r["hall"] and r["corridor"]) for r in subset),
                            nonplanar=sum(not r["planar"] for r in subset),
                            rooms=len(rooms), consulted_sheets=sum(bool(r["consult"]) for r in subset),
                            aspect_quartiles=np.percentile([v["aspect"] for v in rooms], [25, 50, 75]).tolist(),
                            aspect_above_2_5=sum(v["aspect"] > 2.5 for v in rooms),
                            multi=sum(len(v["links"]) >= 2 for v in rooms),
                            two_corridors=sum(v["links"].count("corridor") >= 2 for v in rooms),
                            hall_and_corridor=sum({"hall", "corridor"} <= set(v["links"]) for v in rooms))
    return dict(matrix=features.shape, levels=levels, counts=counts, relations=relations, stats=stats, samples=rows)


def diagnose(path):
    layout = read(path / "floor_layout.json")
    audit = read(path / "audit.json")
    assert audit["layout"]["sha256"] == fingerprint(layout)
    data = {s["id"]: s for s in audit["spaces"]}
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    site = union_all([shape(s) for s in layout["site"]["buildable_areas"]])
    union = union_all(list(rooms.values()))
    assert abs(union.area - audit["site"]["occupied_union_m2"]) < 1e-6
    shell = union_all([Polygon(s.exterior) for s in get_parts(union)])
    gaps = shell - union
    open_area = (union.convex_hull - shell) & site
    # Mitred buffer closing is a sensitivity probe for orthogonal exterior recesses.
    recess = {str(w): (union.buffer(w/2, join_style="mitre").buffer(-w/2, join_style="mitre")
                       & open_area).area for w in (1, 2, 3)}
    groups = defaultdict(list)
    walls, waits, ledger = {}, {}, {}
    for key, s in data.items():
        poly = rooms[key]
        groups[s["group_id"]].append(poly)
        ledger[key] = [s["type"], s["area_m2"], s.get("area_deviation_m2")]
        if s["type"] in {"consultation", "examination", "treatment"}:
            walls[key] = [(poly.boundary & g.boundary).length for g in (union, shell)]
        if s["type"] == "hall":
            lines = [LineString(t["points_m"]) for flow in audit["circulation"] if flow["kind"] == "patient"
                     for t in flow.get("parts", []) if t["space_id"] == key and len(t["points_m"]) >= 2]
            waits[key] = {str(w): (union_all([l.buffer(w/2) for l in lines]) & poly).area for w in (1.2, 1.8)}
    result = read(path / "result.json")
    m = result["metrics"]
    return dict(status=audit["status"], occupied=union.area, buildable=site.area, perimeter=union.length,
                enclosed=gaps.area, excluded=(gaps - site).area, outside_open=open_area.area, recess=recess,
                holes=[dict(area=g.area, bounds=g.bounds, borders=[k for k, r in rooms.items()
                       if (r.boundary & g.boundary).length > 0]) for g in get_parts(gaps) if g.area],
                contacts=walls, facade=[sum(a[i] > .5 for a in walls.values()) for i in (0, 1)],
                groups={k: len(get_parts(union_all(v))) for k, v in groups.items()},
                ledger=ledger, patient_bands=waits, patient=m["flows"].get("patient"),
                seconds=result["generation_wall_s"], strategy=result["strategy"],
                corridors=m["corridor_m2"], waiting=m["waiting_area_m2"], flow_contacts=m["flow_contacts"])


def formal(path):
    inp = read(path / "inputs.json")
    topo = inp["spatial_topology"]
    graph = formal_graph(topo)
    areas = {r["id"]: r["unit_net_m2"]["value"] for r in inp["design_brief"]["rooms"]}
    _, width, height, _, _ = mask_cells(inp["site"], 500)
    domains = {}
    for r in topo["instances"]:
        target = areas.get(r["room_id"])
        domain = room_sizes(target, r["semantics"]["type"], graph.degree[r["id"]], 500, width, height)
        values = [w*h/4 for w, h, _ in domain]
        domains[r["id"]] = [target, min(values), max(values)]
    triples = []
    for left in combinations(sorted(graph), 3):
        common = set.intersection(*(set(graph[v]) for v in left))
        triples.extend([left, right] for right in combinations(sorted(common), 3) if left < right)
    return dict(planar=nx.check_planarity(graph)[0], edges=graph.number_of_edges(), K33=triples,
                brief=fingerprint(inp["design_brief"]), topology=fingerprint(topo), domains=domains,
                totals=[sum(v[i] or 0 for v in domains.values()) for i in range(3)])


def strip_bound():
    """Minimum common front for one aligned row with access to two parallel spaces."""
    case = read(C/"optimization-21/formal21/inputs.json")
    graph = formal_graph(case["spatial_topology"])
    front, back = "brief:wait:1", "brief:staff_hall:1"
    ids = sorted(set(graph[front]) & set(graph[back]))
    rooms = {r["id"]: r["unit_net_m2"]["value"] for r in case["design_brief"]["rooms"]}
    info = {s["id"]: s for s in case["spatial_topology"]["instances"]}
    _, width, height, _, _ = mask_cells(case["site"], 500)

    def sizes(key):
        s = info[key]
        return room_sizes(rooms[s["room_id"]], s["semantics"]["type"], graph.degree[key],
                          500, width, height, .05)

    choices = {k: sizes(k) for k in ids}
    options = {}
    for ratio in (3, 2.5, 2, 1.8):
        by_depth = {}
        for depth in range(1, height + 1):
            widths = [min((w for w, h, _ in choices[k] if h == depth and
                           max(w, h) <= ratio * min(w, h)), default=None) for k in ids]
            if None not in widths:
                # The two widest can be end rooms touching only the minimum 3 cells each.
                by_depth[depth/2] = (sum(sorted(widths)[:-2]) + 6)/2
        options[ratio] = by_depth
    return dict(ids=ids, max_wait_m=max(w for w, _, _ in sizes(front))/2, lower_bounds_m=options)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    save(out / "samples.json", cases())
    save(out / "strip.json", strip_bound())
    save(out / "graphs.json", {p.name: formal(p) for p in (C/"optimization-17/formal17",
         C/"optimization-21/formal21", C/"topology-proof/formal35")})
    results, geometry = {}, {}
    for root in (B, C, out/"patch"):
        for file in sorted(root.rglob("result.json")):
            folder = file.parent
            key = folder.relative_to(root.parent if root != out/"patch" else out).as_posix()
            result = read(file)
            results[key] = {k: v for k, v in result.items() if k != "metrics"}
            if (folder/"audit.json").exists():
                geometry[key] = diagnose(folder)
    save(out / "runs.json", results)
    save(out / "measurements.json", geometry)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
