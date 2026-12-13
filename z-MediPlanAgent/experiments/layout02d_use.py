"""Read-only checks on original plans plus an explicitly separate paired door intervention."""
from copy import deepcopy
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

from shapely import LineString, Point, box, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import TEMP
from experiments.layout02c import copy_db, candidate_receipt
from experiments.layout_evidence import C, cases, diagnose, read, save, shape
from tools.layout_geometry.audit import fingerprint
from tools.layout_geometry.routes import RouteTracer


def dual_room(poly, doors, rooms, identifier, shift):
    """Sufficient witness for two activity zones and a continuous clear access strip."""
    if len(doors) != 2 or not poly.equals(poly.envelope):
        return None
    segments = [LineString(d["segment"]) for d in doors]
    if any(abs(g.length - 1.2) > 1e-6 for g in segments):
        return None
    cross = 0 if segments[0].bounds[1] == segments[0].bounds[3] else 1
    along = 1 - cross
    sides = [s.bounds[along] for s in segments]
    if any(g.bounds[along] != g.bounds[along+2] for g in segments):
        return None
    if sorted(sides) != [poly.bounds[along], poly.bounds[along+2]]:
        return None
    lo, hi = poly.bounds[cross], poly.bounds[cross+2]
    start, end = poly.bounds[along], poly.bounds[along+2]
    common = []
    for door in doors:
        peer = door["to_id"] if door["from_id"] == identifier else door["from_id"]
        common.append((poly.boundary & rooms[peer].boundary).bounds)
    u = max(b[cross] for b in common) + .05
    v = min(b[cross+2] for b in common) - .05 - 1.2
    if not shift:
        u = max(s.bounds[cross] for s in segments)
        v = min(s.bounds[cross] for s in segments)
    if u > v + 1e-6:
        return None

    def xy(x, y):
        return [round(t, 4) for t in ((x, y) if cross == 0 else (y, x))]

    def rectangle(a, b, c, d):
        return [*xy(a, b), *xy(c, d)]

    for left in (u, v):
        for low in (True, False):
            clear = left-lo if low else hi-left-1.2
            for dw, dh in ((1.65, 1.85), (1.85, 1.65)):
                if clear < max(1.55, dw)-1e-6 or end-start < 2.8+dh-1e-6:
                    continue
                a, b = (lo, lo) if low else (hi-1.55, hi-dw)
                return dict(bed=rectangle(a, start, a+1.55, start+2.8),
                            desk=rectangle(b, end-dh, b+dw, end),
                            lane=rectangle(left, start, left+1.2, end),
                            openings={d["id"]: [xy(left, y), xy(left+1.2, y)]
                                      for d, y in zip(doors, sides)})
    return None


def waiting_test(key, poly, audit):
    lines = [LineString(part["points_m"]) for flow in audit["circulation"] if flow["kind"] == "patient"
             for part in flow["parts"] if part["space_id"] == key and len(part["points_m"]) > 1]
    doors = [LineString(d["segment_m"]) for d in audit["openings"] if key in (d["from_id"], d["to_id"])]
    paths = union_all(lines)
    reserve = union_all([paths.buffer(.6)] + [d.buffer(.9) for d in doors])
    x, y, u, v = poly.bounds
    alternatives = []
    for axis in (0, 1):
        for side in (0, 1):
            start, stop = (x, u) if not axis else (y, v)
            at = ((y, v-1.2) if not axis else (x, u-1.2))[side]
            choices = []
            for i in range(int((stop-start)/.6)):
                t = start + .6*i
                seat = box(t, at, t+.6, at+1.2) if not axis else box(at, t, at+1.2, t+.6)
                if poly.buffer(1e-6).covers(seat) and (seat & reserve).area < 1e-8:
                    choices.append(seat.bounds)
            alternatives.append(choices)
    return dict(seats=max(alternatives, key=len), outside_band=poly.area-(paths.buffer(.6) & poly).area)


def probe(layout, audit):
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    adjusted = deepcopy(layout)
    current, shifted, waits = {}, {}, {}
    for s in audit["spaces"]:
        k = s["id"]
        if s["type"] == "hall":
            waits[k] = waiting_test(k, rooms[k], audit)
        if s["type"] != "consultation":
            continue
        doors = [d for d in adjusted["openings"] if k in (d["from_id"], d["to_id"])]
        current[k] = dual_room(rooms[k], doors, rooms, k, False)
        shifted[k] = dual_room(rooms[k], doors, rooms, k, True)
        if shifted[k]:
            for door in doors:
                door["segment"] = shifted[k]["openings"][door["id"]]
    tracer = RouteTracer(rooms, {d["id"]: d for d in audit["openings"]})
    failed = [p["route"] for p in audit["circulation"]
              if tracer.trace(p["route"], minimum_width=1.2)["status"] != "realized"]
    return adjusted, dict(as_drawn=current, movable=shifted, waiting=waits, clearance_failures=failed)


def score(path, store, root, retest):
    result = read(path/"result.json")
    row = dict(run=path.relative_to(root).as_posix(), status=result["status"], seconds=result["generation_wall_s"])
    if result.get("geometry") != "passed":
        return row
    layout, audit = read(path/"floor_layout.json"), read(path/"audit.json")
    detail = diagnose(path)
    moved, use = probe(layout, audit)
    save(path/"use.json", use | {"measurement": detail})
    m = result["metrics"]
    exams = [s for s in audit["spaces"] if s["type"] == "consultation"]
    if retest and moved != layout:
        dest = path/"offset"
        dest.mkdir(exist_ok=True)
        receipt = dict(source=fingerprint(layout), status="door_test", strategy=result["strategy"])
        candidate_receipt(dest, store, moved, receipt)
        assert receipt["geometry"] == "passed" and layout["spaces"] == moved["spaces"]
        after = read(dest/"audit.json")
        _, measured = probe(moved, after)
        assert all(measured["as_drawn"][k] for k, w in use["movable"].items() if w)
        save(dest/"use.json", measured)
        row.update(shift_mean=receipt["metrics"]["flows"]["patient"]["mean_m"],
                   shift_p90=receipt["metrics"]["flows"]["patient"]["p90_m"])
    assert all(p["status"] == "realized" for p in audit["circulation"])
    assert all(p["status"] == "realized" for p in audit["access"] if p["kind"] == "access")
    assert all(not p["missing_ids"] for p in audit["entrances"]["assignments"])
    return row | dict(hash=fingerprint(layout), selected=result.get("selected"), area=detail["occupied"],
                      E=sum(abs(s.get("area_deviation_m2", 0)) for s in audit["spaces"]),
                      gap=detail["enclosed"], outer=detail["outside_open"], notch=detail["recess"]["2"],
                      perimeter=detail["perimeter"], groups=sum(n==1 for n in detail["groups"].values()),
                      clinical_facade=detail["facade"][1], corridor=detail["corridors"], hall=detail["waiting"],
                      min_exam=min(s["enclosing_short_m"] for s in exams),
                      aspect=median(s["enclosing_long_m"]/s["enclosing_short_m"] for s in exams),
                      mean=detail["patient"]["mean_m"], p90=detail["patient"]["p90_m"],
                      staff=m["flows"]["staff"]["mean_m"], direct=m["approved_access_realized"],
                      targets=m["assigned_target_pairs_reached"], paths=len(audit["circulation"]),
                      shared=next((f["shared_path_m"] for f in detail["flow_contacts"]
                                   if set(f["kinds"])=={"clean_supply", "soiled_material"}), None),
                      blocked=len(use["clearance_failures"]), trial=sum(map(bool, use["as_drawn"].values())),
                      offset=sum(map(bool, use["movable"].values())),
                      seats=sum(len(w["seats"]) for w in use["waiting"].values()),
                      outside_band=sum(w["outside_band"] for w in use["waiting"].values()))


def main(root):
    save(root/"samples.json", cases())
    rows, branches = [], []
    for n in (17, 21):
        src = C / f"optimization-{n}" / f"formal{n}"
        digest = fingerprint(read(src/"inputs.json"))
        with TemporaryDirectory(dir=TEMP) as tmp:
            db = Path(tmp)/"copy.sqlite3"
            copy_db(src/"source.sqlite3", db)
            store = Store(db)
            for batch in ("main", "eight"):
                folder = root/batch/f"formal{n}"
                for path in sorted(folder.glob("*/*/result.json")):
                    assert read(path)["input_hash"] == digest
                    rows.append(score(path.parent, store, root, True))
                    for variant in sorted(path.parent.glob("v*/result.json")):
                        branches.append(score(variant.parent, store, root, False))
    save(root/"summary.json", rows)
    save(root/"branches.json", branches)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
