"""Replay the protected baselines and compare site-aware planar embeddings."""

import argparse
from contextlib import closing
from copy import deepcopy
from dataclasses import asdict
from importlib.metadata import version
import json
from pathlib import Path
from platform import platform, processor, python_version
import sqlite3
import sys
from time import perf_counter, process_time

from shapely import box
from shapely.affinity import scale

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.store import Store
from core.tools import ToolError
from core.workspace import ACCEPTANCE
from experiments.layout02c_quality import compare_schemes, shape_quality
from experiments.layout_multiscale import FORMAL, METHODS, SMALL_ADAPT, formal_fixture, write_json
from experiments.layout_scale_metrics import shape
from tools.layout_contract import BRIEF_KEY, TOPOLOGY_KEY, prepare_layout_input
from tools.layout_embedding import Search, solve_embedding
from tools.layout_generation import generate_candidate
from tools.layout_geometry import audit_layout, render_svg
from tools.layout_geometry.audit import fingerprint


PREVIOUS = ACCEPTANCE / "layout-multiscale-20261212"
FORMAL_SOURCES = {key: (ACCEPTANCE / relative / "project.sqlite3", hubs) for key, relative, hubs in FORMAL}
ARTIFICIAL = ("small", "departments", "general")
SITE_VARIANTS = ("notch", "hole", "long", "south_entry")


def copy_db(original, destination):
    with closing(sqlite3.connect(original.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(destination)) as target:
            source.backup(target)


def polygon_row(shape_, mode):
    def coords(ring):
        return [[round(x, 6), round(y, 6)] for x, y in list(ring.coords)[:-1]]

    return {"origin": {"kind": "test_assumption", "reference": f"布局 02C 场地压力条件 {mode}"},
            "polygon": {"exterior": coords(shape_.exterior), "holes": [coords(ring) for ring in shape_.interiors]}}


def site_variant(request, mode):
    edited = deepcopy(request)
    site = edited["site"]
    boundary = shape(site["boundary"])
    buildable = shape(site["buildable_areas"][0])
    west, south, east, north = buildable.bounds
    width, height = east - west, north - south
    if mode == "notch":
        buildable = buildable.difference(box(east - .34 * width, north - .38 * height, east + 1, north + 1))
    elif mode == "hole":
        x, y = west + .52 * width, south + .52 * height
        buildable = buildable.difference(box(x - 2.5, y - 2, x + 2.5, y + 2))
    elif mode == "long":
        factor = 1.62
        bbox = boundary.bounds
        origin = (bbox[0], bbox[1])
        boundary, buildable = [scale(item, xfact=factor, yfact=1 / factor, origin=origin)
                              for item in (boundary, buildable)]
        site["boundary"] = polygon_row(boundary, mode)
        for row in site["entrance_anchors"]:
            x, y = row["point"]
            row["point"] = [origin[0] + (x - origin[0]) * factor, origin[1] + (y - origin[1]) / factor]
    elif mode == "south_entry":
        bx, by, bxx, _ = boundary.bounds
        site["entrance_anchors"][0]["point"] = [(bx + bxx) * .50, by]
    for row in site["entrance_anchors"]:
        if mode in {"south_entry", "long"}:
            row["origin"] = {"kind": "test_assumption", "reference": f"布局 02C 接驳压力条件 {mode}"}
    site["buildable_areas"] = [polygon_row(buildable, mode)]
    return edited


def timed(run):
    wall, cpu = perf_counter(), process_time()
    try:
        layout, details = run()
    except ToolError as error:
        layout = None
        details = {"status": error.code, "message": str(error), "affected_entities": error.affected_entities}
    return layout, details | {"generation_wall_s": perf_counter() - wall, "generation_cpu_s": process_time() - cpu}


def candidate_receipt(path, store, layout, receipt):
    if layout is not None:
        wall, cpu = perf_counter(), process_time()
        audit = audit_layout(store, layout)
        receipt.update(geometry=audit["status"], audit_wall_s=perf_counter() - wall,
                       audit_cpu_s=process_time() - cpu, metrics=shape_quality(layout, audit),
                       geometry_sha256=fingerprint(layout))
        write_json(path / "floor_layout.json", layout)
        write_json(path / "audit.json", audit)
        traffic = [row["id"] for row in audit["spaces"] if row["type"] == "corridor"]
        canvas = 1250 if len(layout["spaces"]) < 25 else 2400
        (path / "plan.svg").write_text(render_svg(layout, audit, primary_ids=traffic, canvas_width=canvas),
                                      encoding="utf-8")
        overlays = {}
        for row in audit["circulation"]:
            if row["status"] == "realized":
                overlays.setdefault(row["kind"], row["flow_id"])
        if overlays:
            (path / "flows.svg").write_text(render_svg(layout, audit, primary_ids=traffic, canvas_width=canvas,
                                                       flow_ids=list(overlays.values())), encoding="utf-8")
    write_json(path / "result.json", receipt)
    print(path.parent.name, path.name, receipt.get("status"), receipt.get("geometry", ""), flush=True)


def load_inputs(key, folder):
    snapshot = folder / "source.sqlite3"
    if key in FORMAL_SOURCES:
        source, hubs = FORMAL_SOURCES[key]
        copy_db(source, snapshot)
        store = Store(snapshot)
        request = formal_fixture(store)
    else:
        copy_db(PREVIOUS / key / "source.sqlite3", snapshot)
        store = Store(snapshot)
        before = json.loads((PREVIOUS / key / "case.json").read_text(encoding="utf-8"))
        request = before["request"]
        hubs = next(iter(before["results"].values()))["primary_instances"]
    previous = json.loads((PREVIOUS / key / "case.json").read_text(encoding="utf-8"))
    return store, request, hubs, previous


def execute_case(root, label, key, options, site_mode=None):
    folder = root / label
    folder.mkdir()
    store, baseline_request, hubs, before = load_inputs(key, folder)
    request = site_variant(baseline_request, site_mode) if site_mode else baseline_request
    prepared = prepare_layout_input(store, request)
    brief, topology = prepared[BRIEF_KEY], prepared[TOPOLOGY_KEY]
    actual = {"brief_sha256": fingerprint(brief), "topology_sha256": fingerprint(topology)}
    if actual != {key_: before[key_] for key_ in actual}:
        raise ValueError("Archived formal input identity differs from the comparison")
    write_json(folder / "inputs.json", prepared)
    receipts, layouts = {}, {}
    base = SMALL_ADAPT[0] if key == "small" else METHODS[0]
    baseline, trace = timed(lambda: generate_candidate(store, request, hubs, base))
    if baseline is not None:
        trace["status"] = "created"
    trace["strategy"] = asdict(base)
    path = folder / "baseline"
    path.mkdir()
    candidate_receipt(path, store, baseline, trace)
    receipts["baseline"] = trace
    axes = None
    budget = options.seconds if key not in {"departments", "general"} else min(options.seconds, 8)
    for name in ("compact", "frontage") if not site_mode and key not in {"departments", "general", "formal35"} else ("compact",):
        config = Search(name, budget, workers=options.workers, first=options.first,
                        area_tolerance=options.area_tolerance, bend_busiest=options.bend_busiest,
                        entry_recess_m=options.entry_recess_m)
        layout, trace = timed(lambda: solve_embedding(store, request, config, distinct_from=axes if name == "frontage" else None))
        trace["strategy"] = asdict(config)
        path = folder / name
        path.mkdir()
        candidate_receipt(path, store, layout, trace)
        receipts[name] = trace
        if layout is not None:
            layouts[name] = layout
            if name == "compact":
                axes = trace["contact_sides"]
    result = {"case": key, "site_variant": site_mode, "instances": len(topology["instances"]),
              "source_versions": {key_: request[key_] for key_ in ("brief_revision", "topology_revision")},
              **actual, "results": receipts, "comparisons": compare_schemes(layouts, receipts)}
    write_json(folder / "comparison.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", nargs="+", choices=[*FORMAL_SOURCES, *ARTIFICIAL, *SITE_VARIANTS],
                        default=[*FORMAL_SOURCES, *SITE_VARIANTS, *ARTIFICIAL])
    parser.add_argument("--seconds", type=float, default=25)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--area-tolerance", type=float, help="Override relative bounds for spaces with a formal area target")
    parser.add_argument("--bend-busiest", action="store_true", help="Allow a compound polygon for the busiest corridor")
    parser.add_argument("--entry-recess-m", type=float, default=0, help="Permit recessed entrances with an empty approach strip")
    parser.add_argument("--first", action="store_true", help="Return the first incumbent feasible for each search")
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    runs = {}
    for label in options.cases:
        parent = "formal17" if label in SITE_VARIANTS else label
        runs[label] = execute_case(options.output, label, parent, options, label if parent != label else None)
    write_json(options.output / "summary.json",
               {"platform": platform(), "processor": processor(), "python": python_version(),
                "versions": {package: version(package) for package in ("networkx", "ortools", "shapely")},
                "cases": runs})


if __name__ == "__main__":
    main()
