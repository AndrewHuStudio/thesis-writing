"""Reconcile sheets, hashes and spatial invariants independently of branch selection."""
from collections import Counter
from functools import cache
from math import dist
from pathlib import Path
from statistics import mean
import sys

from shapely import LineString, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.layout_evidence import C, formal, read, save, shape
from tools.layout_embedding import formal_graph, mask_cells, room_sizes
from tools.layout_geometry.audit import fingerprint


@cache
def reference(n):
    src = C / ("topology-proof" if n == 35 else f"optimization-{n}") / f"formal{n}"
    inp, check = read(src/"inputs.json"), formal(src)
    graph = formal_graph(inp["spatial_topology"])
    _, w, h, _, _ = mask_cells(inp["site"], 500)
    domains = {}
    for item in inp["spatial_topology"]["instances"]:
        k = item["id"]
        choices = room_sizes(check["domains"][k][0], item["semantics"]["type"], graph.degree[k], 500, w, h)
        domains[k] = {(x/2, y/2) for x, y, _ in choices}
    return inp, check | {"input_hash": fingerprint(inp)}, graph, domains


def verify(path, totals):
    layout, audit = read(path/"floor_layout.json"), read(path/"audit.json")
    info = read(path/"result.json")
    n = len(layout["spaces"])
    inp, ref, graph, domains = reference(n)
    assert audit["status"] == info["geometry"] == "passed"
    assert fingerprint(layout) == audit["layout"]["sha256"] == info["geometry_sha256"]
    assert all(layout[k] == inp[k] for k in ("site", "brief_revision", "topology_revision"))
    edges = {frozenset(pair) for pair in graph.edges}
    openings = layout["openings"]
    assert {frozenset((d["from_id"], d["to_id"])) for d in openings if d["to_id"]} == edges
    assert len(openings) == len(edges)+len(inp["site"]["entrance_anchors"])
    assert all(abs(LineString(d["segment"]).length-1.2) < 1e-6 for d in openings)
    assert all(x["status"] == "realized" for x in audit["via"]+audit["circulation"])
    assert all(x["status"] == ("realized" if x["kind"] == "access" else "no_valid_opening")
               for x in audit["access"])
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    assert set(rooms) == set(graph)
    for k, p in rooms.items():
        x, y, a, b = p.bounds
        assert (a-x, b-y) in domains[k] and p.equals(p.envelope)
    union = union_all(list(rooms.values()))
    assert abs(union.area-sum(p.area for p in rooms.values())) < 1e-6
    for d in audit["openings"]:
        if d["to_id"] is None:
            approach = LineString(d["approach"]["points_m"])
            assert (approach & union).length < 1e-6
            totals["clear_outdoor_lines"] += 1
    if path.name == "offset":
        initial = read(path.parent/"floor_layout.json")
        assert info["source"] == fingerprint(initial)
        assert initial["spaces"] == layout["spaces"]
        assert [(d["id"], d["from_id"], d["to_id"]) for d in initial["openings"]] == [
            (d["id"], d["from_id"], d["to_id"]) for d in openings]
        totals["offsets"] += 1
    else:
        assert info["input_hash"] == ref["input_hash"]
        if "zones" in info:
            zones = info["zones"]
        elif "selected" in info:
            zones = info["attempts"][info["selected"]]["zones"]
        else:
            zones = []
        for group in zones:
            if group["name"].startswith("between "):
                part = union_all([rooms[k] for k in group["members"]])
                assert part.equals(part.envelope)
                totals["complete_parent_rectangles"] += 1
        if zones:
            assert not union.interiors
    totals["audits"] += 1


def site_routes(path):
    """Use the actual exterior opening instead of the entrance room's label point."""
    audit = read(path/"audit.json")
    external = {op["from_id"]: op["approach"] for op in audit["openings"] if op["to_id"] is None}
    lengths = {"patient": [], "staff": [], "W_exit": []}
    for route in audit["circulation"]:
        key = "W_exit" if route["flow_id"] == "W_exit" else route["kind"]
        if key not in lengths:
            continue
        which, other = (-1, 0) if key == "W_exit" else (0, -1)
        part = route["parts"][which]
        approach = external[part["space_id"]]
        leg = dist(approach["points_m"][-1], part["points_m"][other])
        lengths[key].append(route["length_m"]-part["length_m"]+leg+approach["length_m"])
    assert [len(v) for v in lengths.values()] == [10, 10, 1]
    waste = next(x for x in audit["circulation"] if x["flow_id"] == "W_exit")
    return dict(approach={k: t["length_m"] for k, t in external.items()},
                means_from_anchor={k: mean(v) for k, v in lengths.items()},
                transfer_in_corridor=waste["parts"][1]["length_m"])


def main(root):
    totals, branches, results = Counter(), Counter(), {}
    for n in (17, 21, 35):
        inp, check, _, _ = reference(n)
        assert len(check["K33"]) == (4 if n == 35 else 0)
        for batch in ("main", "eight"):
            for m in "ABC":
                p = root/batch/f"formal{n}"/m
                assert read(p/"inputs.json") == inp
                assert fingerprint(read(p/"preflight.json")) == fingerprint(check)
                records = sorted(p.glob("*/result.json"))
                if n == 35:
                    assert not records
                    continue
                assert [int(f.parent.name) for f in records] == list(range(2026, 2031))
                for f in records:
                    value = read(f)
                    assert value["input_hash"] == check["input_hash"]
                    assert value["strategy"]["workers"] == (1 if batch == "main" else 8)
                    assert value["strategy"]["seconds"] == 30
                    branches.update(t["status"] for t in value.get("attempts", []))
                    results[f.parent.relative_to(root).as_posix()] = value["status"]
    assert results == {v["run"]: v["status"] for v in read(root/"summary.json")}
    for name in ("main", "eight", "return", "budget", "guard"):
        for file in sorted((root/name).rglob("floor_layout.json")):
            verify(file.parent, totals)
    actual = [row for row in read(root/"samples.json")["samples"]]
    assert len(actual) == 110 and all(not row["hashes_differ"] for row in actual)
    summary = dict(geometry=totals, primary_and_sensitivity=Counter(results.values()),
                   branch_status=branches, filesets=len(actual), input_hashes={
                       n: reference(n)[1]["input_hash"] for n in (17, 21, 35)})
    summary["outdoor_comparison"] = {p.parent.name: site_routes(p.parent)
                                     for p in sorted((root/"return").glob("*/audit.json"))}
    summary["guard"] = {p.parent.name: site_routes(p.parent)
                        for p in sorted((root/"guard").glob("*/audit.json"))}
    print(summary)
    save(root/"verification.json", summary)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
