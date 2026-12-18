"""Re-read the archived live deliveries with both route checkers, without rescheduling agents."""

import argparse
import importlib.util
import json
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from shapely import LineString, STRtree, box
from shapely.geometry import shape

from tools.layout10.review import audit
from tools.layout_geometry.audit import fingerprint

from . import OUT, ROOT, TMP

ORIGINAL = {
    "review": "2e30c7d3fd9431b1d487c66a03105c258594bc707337a2ee2ee996b08cd6df41",
    "routes": "98b27458a6443e3bb156a3964d5694a7a77fa33ae808d3eb5829634bb7121a87",
}


def read(path):
    return json.loads(path.read_text("utf-8"))


def write(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@contextmanager
def baseline():
    """Load only the two hash-pinned modules; leave the active review package untouched."""
    TMP.mkdir(exist_ok=True, parents=True)
    package = "_layout10_archived_route_reader"
    with TemporaryDirectory(dir=TMP) as folder, ZipFile(OUT / "live/geometry-10.0.0.zip") as archive:
        for name, expected in ORIGINAL.items():
            contents = archive.read(f"tools/layout10/{name}.py")
            if sha256(contents).hexdigest() != expected:
                raise ValueError("Archived review module failed source verification: " + name)
            (Path(folder) / (name + ".py")).write_bytes(contents)
        spec = importlib.util.spec_from_file_location(
            package, Path(folder) / "review.py", submodule_search_locations=[folder]
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        try:
            spec.loader.exec_module(module)
            yield module.audit
        finally:
            sys.modules.pop(package + ".routes", None)
            sys.modules.pop(package, None)


def barriers(plan):
    obstacles = [shape(plan["solid"])]
    names = ["wall"]
    for i, item in enumerate(plan["furniture"]):
        obstacles.append(box(*item["box"]))
        names.append(f"{item['room_id']}/{item['kind']}/{i}")
    for door in plan["doors"]:
        for i, leaf in enumerate(door["leaves"]):
            obstacles.append(LineString([leaf["hinge"], leaf["tip"]]))
            names.append(f"{door['id']}/leaf/{i}")
        for i, slider in enumerate(door["sliders"]):
            obstacles.append(LineString(slider["panel"]))
            names.append(f"{door['id']}/panel/{i}")
    return STRtree(obstacles), obstacles, names


def scan(layout, records):
    index, shapes, names = layout
    findings = []
    for role, journeys in records.items():
        for trip in journeys:
            line = LineString(trip["points"])
            if abs(line.length - trip["length_m"]) > 0.0001:
                raise ValueError("Path length disagrees with published coordinates")
            for i in sorted(index.query(line, predicate="intersects")):
                collision = line & shapes[i]
                if names[i] == "wall" and collision.length <= 1e-6:
                    continue
                findings.append(
                    {
                        "role": role,
                        "target": trip["target"],
                        "object": names[i],
                        "intersection": collision.wkt,
                    }
                )
    return findings


def remeasure(old, case, folder, destination):
    plan = read(folder / "issued.json")
    state = read(folder / "artifacts.json")
    requirements = state["organization"][1]["required"]
    if fingerprint(plan) != state["selection"][1]["digest"]:
        raise ValueError("Selection mismatch")
    layout = barriers(plan)
    result = {"id": case["id"], "source": folder.relative_to(OUT).as_posix(), "digest": plan["digest"]}
    for label, checker in (("before", old), ("after", audit)):
        metrics, errors, trails = checker(case["project"], plan, requirements)
        if label == "before":
            differences = [key for key, value in metrics.items() if plan["metrics"].get(key) != value]
            if differences:
                raise ValueError("Historical scores differ: " + ",".join(differences))
        write(destination / f"{label}.json", trails)
        result[label] = {
            "issues": errors,
            "metrics": metrics,
            "trips": sum(map(len, trails.values())),
            "contacts": scan(layout, trails),
        }
    return result


def run(destination, edits=False):
    live = OUT / "live"
    destination.mkdir(exist_ok=False, parents=True)
    source = [ROOT / "tools/layout10" / (k + ".py") for k in ORIGINAL]
    source.append(Path(__file__))
    report = {
        "original": ORIGINAL,
        "files": {p.name: sha256(p.read_bytes()).hexdigest() for p in source},
        "other_versions": [],
        "attempts": [],
        "delivered": [],
        "errors": [],
    }
    with baseline() as old:
        for run_path in sorted(live.glob("*/*/run.json")):
            folder = run_path.parent
            run = read(run_path)
            if run["pilot"] or (folder / "change.json").exists() != edits:
                continue
            path = folder.relative_to(live)
            if any(run["sources"][f"tools/layout10/{k}.py"] != v for k, v in ORIGINAL.items()):
                report["other_versions"].append(path.as_posix())
                continue
            if not (folder / "result.json").is_file():
                report["attempts"].append({"path": path.as_posix(), "status": "no_result"})
                continue
            result = read(folder / "result.json")
            issued = (folder / "issued.json").exists()
            report["attempts"].append(
                {
                    "path": path.as_posix(),
                    "status": result["status"],
                    "stop": result["stop_reason"],
                    "issued": issued,
                }
            )
            if not issued:
                continue
            target = destination / path
            target.mkdir(parents=True, exist_ok=False)
            try:
                row = remeasure(old, read(folder / "input.json"), folder, target)
                report["delivered"].append(row)
                print(
                    path,
                    row["after"]["issues"],
                    len(row["before"]["contacts"]),
                    len(row["after"]["contacts"]),
                    flush=True,
                )
            except (ValueError, OSError, KeyError, AssertionError) as exc:
                report["errors"].append({"path": path.as_posix(), "reason": str(exc)})
    write(destination / "summary.json", report)
    if report["errors"]:
        raise ValueError(report["errors"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="New subdirectory under workspace/acceptance/layout10")
    parser.add_argument("--edits", action="store_true")
    args = parser.parse_args()
    if not args.name.isalnum():
        parser.error("Use an alphanumeric directory name")
    run(OUT / args.name, args.edits)
