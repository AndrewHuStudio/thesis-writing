"""Local counterfactual. Retain the derived outer shell, entries and contact directions."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from ortools.sat.python import cp_model
from shapely import Polygon, box, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.store import Store
from core.workspace import ACCEPTANCE, TEMP
from experiments.layout02c import copy_db, candidate_receipt, write_json
from experiments.layout_scale_metrics import shape
from tools.layout_contract import INPUT_FIELDS, prepare_layout_input
from tools.layout_embedding import (SITE_SIDES, assemble_layout, contact_options, create_room,
                                    formal_graph, mask_cells, room_sizes)
from tools.layout_geometry.audit import fingerprint

SOURCE = ACCEPTANCE / "layout02c-20261212"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def solve(inputs, layout, result, keep_loss):
    original = {s["id"]: shape(s) for s in layout["spaces"]}
    footprint = union_all(list(original.values()))
    shell = Polygon(footprint.exterior)
    assert union_all([shape(x) for x in layout["site"]["buildable_areas"]]).covers(shell)
    assert all(s.equals(s.envelope) for s in original.values())
    grid = 500
    mask = {"buildable_areas": [{"polygon": {"exterior": list(shell.exterior.coords), "holes": []}}]}
    (ox, oy), w, h, obstacles, capacity = mask_cells(mask, grid)
    assert capacity == shell.area * 4
    topo = inputs["spatial_topology"]
    graph = formal_graph(topo)
    info = {s["id"]: s for s in topo["instances"]}
    targets = {r["id"]: r["unit_net_m2"]["value"] for r in inputs["design_brief"]["rooms"]}
    entries = {key: SITE_SIDES.index(side) for key, side in result["entry_faces"].items()}
    model = cp_model.CpModel()
    rooms, xi, yi, cells, loss = {}, [], [], [], []
    initial_loss = 0
    for key, poly in original.items():
        target = targets.get(info[key]["room_id"])
        sizes = room_sizes(target, info[key]["semantics"]["type"], graph.degree[key],
                           grid, w, h, result["strategy"].get("area_tolerance"))
        x, y, right, top = [round((v * 1000 - o) / grid) for v, o in zip(poly.bounds, (ox, oy, ox, oy))]
        radius = 0 if key in entries else 2
        sizes = [(a, b, p) for a, b, p in sizes
                 if abs(a - right + x) <= 2 * radius and abs(b - top + y) <= 2 * radius]
        assert (right - x, top - y) in {(a, b) for a, b, _ in sizes}
        r = rooms[key] = create_room(model, key, sizes, w, h)
        xi.append(model.new_interval_var(r.x, r.width, r.right, key + "_X"))
        yi.append(model.new_interval_var(r.y, r.height, r.top, key + "_Y"))
        for var, val in zip((r.x, r.y, r.right, r.top), (x, y, right, top)):
            model.add_linear_constraint(var, val - radius, val + radius)
            model.add_hint(var, val)
        count = model.new_int_var(1, capacity, key + "_cells")
        model.add_allowed_assignments((r.width, r.height, count), [(a, b, a*b) for a, b, _ in sizes])
        cells.append(count)
        if target is not None:
            delta = model.new_int_var(0, capacity, key + "_loss")
            model.add_abs_equality(delta, count - int(target * 4))
            loss.append(delta)
            initial_loss += round(abs(poly.area - target) * 4)
    for k, (x, y, u, v) in enumerate(obstacles):
        xi.append(model.new_fixed_size_interval_var(x, u-x, f"block_X{k}"))
        yi.append(model.new_fixed_size_interval_var(y, v-y, f"block_Y{k}"))
    model.add_no_overlap_2d(xi, yi)
    for pair, direction in result["contact_sides"].items():
        a, b = pair.split("|")
        opts = contact_options(model, rooms[a], rooms[b], 3, pair)
        model.add_exactly_one(opts)
        model.add(opts[direction] == 1)
    if keep_loss:
        model.add(sum(loss) <= initial_loss)
    # One cell of uncovered shell dominates any possible sum of absolute area deviations.
    bound = capacity * len(loss) + 1
    model.add(sum(cells) <= capacity)
    model.minimize((capacity - sum(cells)) * bound + sum(loss))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 2026
    solver.parameters.max_time_in_seconds = 10
    status = solver.solve(model)
    rec = dict(status=solver.status_name(status).lower(), wall_s=solver.wall_time,
               initial_gap=shell.area - footprint.area, initial_loss=initial_loss / 4,
               keep_loss=keep_loss, shell_area=shell.area, bound=solver.best_objective_bound,
               strategy=dict(seed=2026, workers=1, seconds=10, grid_mm=grid, wall_shift_m=1))
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, rec
    shapes = {key: box(ox + solver.value(r.x)*grid, oy + solver.value(r.y)*grid,
                       ox + solver.value(r.right)*grid, oy + solver.value(r.top)*grid)
              for key, r in rooms.items()}
    new, missing = assemble_layout(inputs, info, graph, shapes, entries, 1200)
    gap = (capacity - solver.value(sum(cells))) / 4
    updated = {s["id"]: shape(s) for s in new["spaces"]}
    occupied = union_all(list(updated.values()))
    assert shell.covers(occupied) and shell.area - occupied.area == gap
    assert all(updated[key].equals(original[key]) for key in entries)
    rec.update(gap=gap, loss=solver.value(sum(loss))/4, objective=solver.objective_value,
               unplaced_openings=missing, changed=[k for k in original if not original[k].equals(updated[k])])
    return new, rec


def main(root):
    root.mkdir(parents=True, exist_ok=False)
    table = []
    for batch in ("formal-17", "repeat-17", "optimization-17", "area-17", "formal-21", "optimization-21"):
        case = SOURCE / batch / ("formal" + batch[-2:])
        inputs = read(case / "inputs.json")
        with TemporaryDirectory(dir=TEMP) as tmp:
            db = Path(tmp) / "source.sqlite3"
            copy_db(case / "source.sqlite3", db)
            store = Store(db)
            assert prepare_layout_input(store, {k: inputs[k] for k in INPUT_FIELDS}) == inputs
            for mode in ("compact", "frontage"):
                old = case / mode
                layout, result = read(old / "floor_layout.json"), read(old / "result.json")
                assert fingerprint(layout) == read(old / "audit.json")["layout"]["sha256"]
                folder = root / batch / mode
                folder.mkdir(parents=True)
                write_json(folder / "inputs.json", inputs)
                write_json(folder / "original.json", layout)
                for flag in (True, False):
                    start = perf_counter()
                    new, rec = solve(inputs, layout, result, flag)
                    rec.update(source=old.relative_to(ACCEPTANCE).as_posix(), generation_wall_s=perf_counter()-start)
                    dest = folder / ("capped" if flag else "free")
                    dest.mkdir()
                    candidate_receipt(dest, store, new, rec)
                    table.append({k: v for k, v in rec.items() if k != "metrics"})
                    print(batch, mode, flag, rec["status"], rec["initial_gap"], rec.get("gap"),
                          rec["initial_loss"], rec.get("loss"), rec.get("geometry"), flush=True)
                    write_json(root / "results.json", table)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
