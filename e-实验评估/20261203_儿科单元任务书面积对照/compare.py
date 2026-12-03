"""Generate paired B4 reports through the normal topology and generation pipe.

Run with the repository's gcn-win interpreter, passing a new output directory.
Pass --summarize to that same directory after the two Rhino readbacks.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from itertools import combinations

from shapely.geometry import LineString, Polygon


ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "e-实验评估/20261203_首层草稿儿科单元出图验证/单元出图核验记录.json"
BACKEND = ROOT / "s-门诊平面生成系统/backend/run.py"
ROOM = "ChildConsult.1"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)


def request(mode, body):
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(BACKEND), mode, "--pipe"],
                          input=json.dumps(body), capture_output=True, encoding="utf-8", timeout=240)
    if proc.returncode:
        raise RuntimeError(proc.stderr or proc.stdout[-1500:])
    response = json.loads(proc.stdout.splitlines()[-1])
    return response["topology" if mode == "topology" else "report"]


def generate(folder):
    ref = read(REFERENCE)
    edges = [pair for pair in ref["geometry_audit"][0]["realized_connections"] if "@corridor" not in pair]
    site = dict(boundary=ref["assumed_local_ring_m"], entrance_edge=ref["test_parameters"]["entrance_edge"])
    for area in (12, 18):
        case = folder / str(area)
        case.mkdir(parents=True, exist_ok=False)
        rooms = [dict(id=row["id"], name=row["name"], type=ref["room_types_used"][row["id"]],
                      target_net_m2=area if row["id"] == ROOM else row["target_net_m2"])
                 for row in ref["floor_draft_rooms"]]
        brief = dict(rooms=rooms, required_connections=edges, forbidden_connections=[], optional_connections=[],
                     corridor_width_m=ref["test_parameters"]["corridor_width_m"],
                     door_width_m=ref["test_parameters"]["door_width_m"], patient_route=["Screen", ROOM])
        graph = request("topology", dict(input=dict(site=site, brief=brief), select="central", use_gcn=True))
        result = request("run", dict(**site, program=brief, topology=graph, confirmed_topology=graph["checksum"]))
        if result["status"] != "completed" or result["prediction"]["models"] != ref["models"]:
            raise ValueError(f"Unverified geometry or different checkpoint at {area} m²")
        save(case / "report.json", result)
        save(case / "input.json", dict(site=site, program=brief, selected=graph["selected"],
                                        selected_edges=graph["edges"], confirmed_topology=graph["checksum"]))
        print(f"{area} m² geometry passed", flush=True)


def summarize(folder):
    records = {}
    cases = []
    for area in (12, 18):
        case = folder / str(area)
        report, spec, measured = (read(case / name) for name in ("report.json", "input.json", "readback.json"))
        cases.append(spec)
        predicted = report["prediction"]
        selection = predicted["candidate_selection"]
        final = {r["id"]: r["area_m2"] for r in report["evaluation"]["rooms"]}
        if not (set(final) == set(measured["room_areas_m2"]) == set(predicted["layout_boxes_local_m"])):
            raise ValueError("Room IDs differ across stages")
        rows = []
        rings = {rid: Polygon(points) for rid, points in measured["rings"].items()}
        site = Polygon(spec["site"]["boundary"])
        overlap = sum(a.intersection(b).area for a, b in combinations(rings.values(), 2))
        outside = sum(poly.difference(site).area for poly in rings.values())
        openings = [LineString(points) for points in measured["door_curves"]]
        corridor = rings["@corridor"]
        if (overlap > 1e-6 or outside > 1e-6 or len(openings) != len(final) or
                any(sum(corridor.boundary.buffer(1e-6).covers(door) and
                        rings[rid].boundary.buffer(1e-6).covers(door)
                        for door in openings) != 1 for rid in final)):
            raise ValueError("3dm geometry or door verification failed")
        for room in spec["program"]["rooms"]:
            rid = room["id"]
            box = predicted["layout_boxes_local_m"][rid]
            first = box[2] * box[3]
            back = measured["room_areas_m2"][rid]
            if not all(math.isclose(val, room["target_net_m2"], abs_tol=0.0001) for val in (first, final[rid], back)):
                raise ValueError(f"{rid} at {area} m² differs across stages")
            rows.append(dict(room_id=rid, brief_m2=room["target_net_m2"], first_gcn_box_m2=first,
                             geometry_m2=final[rid], rhino_readback_m2=back))
        records[area] = dict(rooms=rows, candidate_selection=selection, checkpoint=predicted["models"],
                             topology=spec["confirmed_topology"], decoder=predicted["area_decoder"],
                             rhino=measured["rhino"], units=measured["units"], doors=len(openings),
                             room_and_corridor_overlap_m2=overlap, outside_m2=outside,
                             file_sha256=hashlib.sha256((case / "儿科单元.3dm").read_bytes()).hexdigest())
    for spec in cases:
        next(r for r in spec["program"]["rooms"] if r["id"] == ROOM).pop("target_net_m2")
        spec.pop("confirmed_topology")
    if cases[0] != cases[1] or records[12]["candidate_selection"]["seed"] != records[18]["candidate_selection"]["seed"]:
        raise ValueError("The paired inputs or seeds differ")
    save(folder / "面积对照.json", dict(room=ROOM, reference=str(REFERENCE.relative_to(ROOT)),
                                  reference_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(),
                                  site_status="assumed_unit_boundary", cases=records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--summarize", action="store_true")
    args = parser.parse_args()
    (summarize if args.summarize else generate)(args.output)
