"""Generate and independently audit three outpatient scales and archived formal inputs."""

import argparse
from contextlib import closing
from dataclasses import asdict
from itertools import combinations
import json
from math import sqrt
from pathlib import Path
import platform
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.store import Store
from core.tools import ToolError
from core.workspace import ACCEPTANCE, TEMP, prepare_workspace
from experiments.layout_scale_cases import publish_case, region
from experiments.layout_scale_metrics import design_metrics, displacement
from tools.layout_contract import BRIEF_KEY, TOPOLOGY_KEY, prepare_layout_input
from tools.layout_generation import Strategy, generate_candidate
from tools.layout_geometry import audit_layout, render_svg
from tools.layout_geometry.audit import fingerprint


METHODS = (
    Strategy("compact", 4200, 0, 0),
    Strategy("courts", 4600, 4400, 1300, True, True),
    Strategy("deep_rooms", 6500, 2400, 1200, True, True),
)
SMALL_ADAPT = (
    Strategy("shallow_frontage", 5000, 0, 0, main_width_mm=3700, back_width_mm=2900,
             branch_width_mm=2600, frontage_depth_mm=2800),
    Strategy("shallow_courts", 5200, 2100, 850, True, True, main_width_mm=3600, back_width_mm=2800,
             branch_width_mm=2500, frontage_depth_mm=2700),
)
FORMAL = (
    ("formal17", "topology04-supplement-20261208/tool_choice", ("topology:arrival:1", "topology:work_link:1")),
    ("formal21", "topology04-20261208/multi", ("brief:hallway:1", "brief:staff_hall:1")),
    ("formal35", "joint-stability-20261210/change", ("topology:public_spine:1", "topology:work_spine:1")),
)
SCALES = ("small", "departments", "general")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def formal_fixture(store):
    values = store.describe([BRIEF_KEY, TOPOLOGY_KEY])
    brief_revision, brief, _ = values[BRIEF_KEY]
    topology_revision, topology, _ = values[TOPOLOGY_KEY]
    dimensions = brief["site"]
    size = dimensions["site_m2"]["value"] or dimensions["target_gross_floor_m2"]["value"] * 3
    width = round(sqrt(size * 1.2), 6)
    depth = size / width
    available = min(dimensions["buildable_footprint_m2"]["value"] or size * .7, size)
    inset_x, inset_y = width * (1 - sqrt(available / size)) / 2, depth * (1 - sqrt(available / size)) / 2
    def rectangle(a, b, c, d):
        return [[a, b], [c, b], [c, d], [a, d]]

    site = {"units": "m", "frame": "离线假设 XY", "project_revision": None,
            "boundary": region(rectangle(0, 0, width, depth), "保持正式面积尺度的假设矩形用地"),
            "buildable_areas": [region(rectangle(inset_x, inset_y, width - inset_x, depth - inset_y),
                                       "正式可建面积或缺值时的 70% 测试假设")], "entrance_anchors": []}
    entries = sorted(row["id"] for row in topology["instances"] if row["semantics"]["type"] == "entrance")
    for index, key in enumerate(entries):
        site["entrance_anchors"].append({"id": key, "point": [0 if index % 2 == 0 else width, (index + 1) * depth /
                                                               (len(entries) + 1)],
                                         "origin": {"kind": "test_assumption", "reference": "试验接驳点，未提议正式修改"}})
    return {"brief_revision": brief_revision, "topology_revision": topology_revision, "site": site}


def run_candidate(folder, store, request, primary, strategy, *, synthetic):
    folder.mkdir()
    information = {"strategy": asdict(strategy), "method": "hierarchical_strip_constructive_v1",
                   "primary_instances": list(primary), "candidate": False}
    wall, cpu = perf_counter(), process_time()
    try:
        layout, details = generate_candidate(store, request, primary, strategy)
    except ToolError as error:
        information.update(status="generation_rejected", error_code=error.code, detail=str(error),
                           affected_entities=list(error.affected_entities),
                           generation_wall_s=perf_counter() - wall, generation_cpu_s=process_time() - cpu)
        write_json(folder / "result.json", information)
        return information, None
    information.update(candidate=True, generation_wall_s=perf_counter() - wall,
                       generation_cpu_s=process_time() - cpu, **details)
    write_json(folder / "floor_layout.json", layout)
    rules = ([{"id": "min_opening", "kind": "opening_min_width_m", "threshold": 1.15,
               "target_ids": [row["id"] for row in layout["openings"]],
               "source": {"kind": "brief_requirement", "id": "lab_opening",
                          "reference": "仅为离线实验的几何开口段宽度"}}] if synthetic and layout["openings"] else [])
    write_json(folder / "criteria.json", rules)
    wall, cpu = perf_counter(), process_time()
    try:
        audit = audit_layout(store, layout, criteria=rules)
    except ToolError as error:
        information.update(status="audit_error", error_code=error.code, detail=str(error),
                           affected_entities=list(error.affected_entities),
                           audit_wall_s=perf_counter() - wall, audit_cpu_s=process_time() - cpu)
        write_json(folder / "result.json", information)
        return information, layout
    information.update(status="geometry_passed" if audit["status"] == "passed" else "geometry_rejected",
                       audit_wall_s=perf_counter() - wall, audit_cpu_s=process_time() - cpu)
    write_json(folder / "audit.json", audit)
    information["metrics"] = design_metrics(layout, audit, primary)
    wall, cpu = perf_counter(), process_time()
    repeated, repeated_details = generate_candidate(store, request, primary, strategy)
    information.update(replay_same_geometry=fingerprint(repeated) == fingerprint(layout) and repeated_details == details,
                       replay_wall_s=perf_counter() - wall, replay_cpu_s=process_time() - cpu)
    canvas = 1120 if len(layout["spaces"]) < 30 else 2240 if len(layout["spaces"]) < 90 else 3650
    (folder / "plan.svg").write_text(render_svg(layout, audit, primary_ids=primary, canvas_width=canvas), encoding="utf-8")
    overlays = {}
    for row in audit["circulation"]:
        if row["status"] == "realized":
            overlays.setdefault(row["kind"], row["flow_id"])
    if overlays:
        (folder / "flows.svg").write_text(render_svg(layout, audit, flow_ids=list(overlays.values()),
                                                    primary_ids=primary, canvas_width=canvas), encoding="utf-8")
    write_json(folder / "result.json", information)
    return information, layout


def run_case(folder, store, request, hubs, profiles, origin, *, synthetic):
    prepared = prepare_layout_input(store, request)
    topology = prepared[TOPOLOGY_KEY]
    source = {"case": folder.name, "origin": origin, "request": request,
              "brief_sha256": fingerprint(prepared[BRIEF_KEY]), "topology_sha256": fingerprint(topology),
              "instance_count": len(topology["instances"]), "topology_schema_version": topology["schema_version"],
              "readiness": topology["geometry_readiness"]}
    write_json(folder / "inputs.json", prepared)
    results, layouts = {}, {}
    for strategy in profiles:
        result, layout = run_candidate(folder / strategy.name, store, request, hubs, strategy, synthetic=synthetic)
        results[strategy.name] = result
        if layout is not None:
            layouts[strategy.name] = layout
        print(folder.name, strategy.name, result["status"], flush=True)
    comparisons = [{"a": a, "b": b, **displacement(layouts[a], layouts[b])} for a, b in combinations(layouts, 2)]
    result = source | {"results": results, "comparisons": comparisons}
    write_json(folder / "case.json", result)
    return result


def run_formal(parent, name, relative, hubs):
    original = ACCEPTANCE / relative / "project.sqlite3"
    if not original.exists():
        return {"case": name, "origin": relative, "status": "source_db_unavailable"}
    folder = parent / name
    folder.mkdir()
    with TemporaryDirectory(prefix="layout-formal-", dir=TEMP) as scratch:
        path = Path(scratch) / "source.sqlite3"
        with closing(sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(path)) as dst:
                src.backup(dst)
        store = Store(path)
        return run_case(folder, store, formal_fixture(store), hubs, METHODS[:2], relative, synthetic=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the offline run and its evidence")
    args = parser.parse_args()
    prepare_workspace()
    args.output.mkdir(parents=True)
    results = [run_formal(args.output, *case) for case in FORMAL]
    for scale, name in enumerate(SCALES, 1):
        folder = args.output / name
        folder.mkdir()
        store = Store(folder / "source.sqlite3")
        request, hubs = publish_case(store, scale)
        profiles = (*METHODS, *SMALL_ADAPT) if scale == 1 else METHODS
        results.append(run_case(folder, store, request, hubs, profiles, "authored_offline_scenario", synthetic=True))
    write_json(args.output / "summary.json",
               {"platform": platform.platform(), "python": platform.python_version(), "processor": platform.processor(),
                "execution": "single-process; no seed, GPU, or model; timers per stage", "cases": results})


if __name__ == "__main__":
    main()
