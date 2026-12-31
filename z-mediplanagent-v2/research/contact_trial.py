"""Optional offline contact study. Emit measured trials only, never LangGraph artifacts."""
import argparse
from collections import defaultdict
from itertools import pairwise
import json
from math import ceil, floor
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from research.trial_geometry import trial_geometry
from services.geometry.circulation import routes
from services.geometry.fabric import build, opening_lengths, DOOR_WIDTH
from services.geometry.inputs import read, require, DOORS


def _rectangles(model, problem, step, extent):
    boxes, areas = {}, []
    axes = [[], []]
    for key, room in problem.rooms.items():
        side = max(1, ceil(room.min_side / step))
        lo, hi = ceil(room.minimum / step**2), floor(room.maximum / step**2)
        if lo > hi or side**2 > hi or side > min(extent):
            return {}, []
        lengths, starts, ends = [], [], []
        for k, n in enumerate(extent):
            a = model.new_int_var(0, n - side, "")
            b = model.new_int_var(side, n, "")
            length = model.new_int_var(side, min(n, hi // side), "")
            axes[k].append(model.new_interval_var(a, length, b, ""))
            lengths.append(length)
            starts.append(a)
            ends.append(b)
        area = model.new_int_var(lo, hi, "")
        model.add_multiplication_equality(area, lengths)
        areas.append(area)
        boxes[key] = starts + ends
    model.add_no_overlap_2d(*axes)
    return boxes, areas


def _approach(model, entry, boxes, lower, upper, origin, extent, step, column):
    # Sample an exposed interval on the approach side. Its position may slide.
    # Fabric independently checks exact visibility and determines the actual opening.
    source, room = entry["source"], entry["room"]
    box = boxes[room]
    k = max(range(2), key=lambda i: max(lower[i] - source[i], source[i] - upper[i]))
    c = 1 - k
    positive = source[k] > upper[k]
    anchor = box[k + 2 * int(positive)]
    gate = model.new_int_var(0, extent[c], "")
    width = ceil((DOOR_WIDTH + 2 * ((column + 1) // 2 + 1)) / step)
    model.add(gate >= box[c])
    model.add(gate + width <= box[c + 2])
    cross = (source[c] - origin[c]) / step
    along = (source[k] - origin[k]) / step
    depth = floor(along) - anchor if positive else anchor - ceil(along)
    model.add(gate - ceil(cross) <= depth)
    model.add(floor(cross) - gate - width <= depth)
    for other, t in boxes.items():
        if other == room:
            continue
        left, right, inside = [model.new_bool_var("") for _ in range(3)]
        model.add(t[c + 2] <= gate).only_enforce_if(left)
        model.add(t[c + 2] <= floor(cross - 1)).only_enforce_if(left)
        model.add(t[c] >= gate + width).only_enforce_if(right)
        model.add(t[c] >= ceil(cross + 1)).only_enforce_if(right)
        model.add(t[k + 2] <= anchor if positive else t[k] >= anchor).only_enforce_if(inside)
        model.add_bool_or([left, right, inside])


def _contacts(model, problem, boxes, step):
    pairs = defaultdict(list)
    for link in problem.links:
        if link["kind"] != "indirect":
            pairs[tuple(sorted((link["a"], link["b"])))].append(link)
    widths = opening_lengths(problem)
    neighbors, checked = defaultdict(list), {}
    for (u, v), links in pairs.items():
        a, b = boxes[u], boxes[v]
        width = max(1, ceil(widths.get(frozenset((u, v)), 1) / step))
        choices = []
        for k in (0, 1):
            c = 1 - k
            for x, y in ((a, b), (b, a)):
                yes = model.new_bool_var("")
                choices.append(yes)
                model.add(x[k + 2] == y[k]).only_enforce_if(yes)
                model.add(x[c + 2] >= y[c] + width).only_enforce_if(yes)
                model.add(y[c + 2] >= x[c] + width).only_enforce_if(yes)
        match = checked[u, v] = model.new_bool_var("")
        model.add(sum(choices) == match)
        if any(row["kind"] in DOORS for row in links):
            neighbors[u].append(match)
            neighbors[v].append(match)
    for trip in problem.journeys.values():
        for item in trip.get("windows", []):
            model.add(checked[tuple(sorted((item["room"], item["peer"])))] == 1)
    for items in neighbors.values():
        model.add(sum(items) >= 1)

    # Keep one connected door graph. The arbitrary root sets no physical location.
    depth = {key: model.new_int_var(0, len(boxes) - 1, "") for key in boxes}
    root = next(iter(depth))
    model.add(depth[root] == 0)
    for room in depth:
        if room == root:
            continue
        incoming = []
        for pair, links in pairs.items():
            if room not in pair or not any(link["kind"] in DOORS for link in links):
                continue
            other = next(v for v in pair if v != room)
            flag = model.new_bool_var("")
            model.add_implication(flag, checked[pair])
            model.add(depth[other] < depth[room]).only_enforce_if(flag)
            incoming.append(flag)
        model.add_bool_or(incoming)
    return checked


def _study(model, boxes, areas, extent, checked, paths):
    limits = []
    for k, n in enumerate(extent):
        lo = model.new_int_var(0, n, "")
        hi = model.new_int_var(0, n, "")
        model.add_min_equality(lo, [t[k] for t in boxes.values()])
        model.add_max_equality(hi, [t[k + 2] for t in boxes.values()])
        span = model.new_int_var(0, n, "")
        model.add(span == hi - lo)
        limits.append(span)
    cover = extent[0] * extent[1]
    volume = model.new_int_var(0, cover, "")
    model.add_multiplication_equality(volume, limits)
    for path in paths.values():
        model.add_bool_and([checked[tuple(sorted(edge))] for edge in pairwise(path)])
    # Among equal interface counts, reduce unallocated area in the occupied bounds.
    model.maximize((cover + 1) * sum(checked.values()) - volume + sum(areas))


def probe(problem, record, *, step=None, work=44):
    """Sample complete room allocations. Failure on a mesh cannot establish infeasibility."""
    import ortools
    from ortools.sat.python import cp_model as cp

    step = problem.column_size if step is None else step
    require(type(step) is int and step > 0 and work > 0, "trial_parameters")
    paths, _, conflict = routes(problem, problem.links, problem.entries)
    require(not conflict and not problem.outdoor, "unsupported_trial_input")
    lower = [min(p[i] for p in problem.buildable) for i in range(2)]
    upper = [max(p[i] for p in problem.buildable) for i in range(2)]
    pad = (problem.column_size + 1) // 2
    origin = [ceil(v + pad) for v in lower]
    extent = [floor((upper[i] - pad - origin[i]) / step) for i in range(2)]
    result = dict(status="no_sample", trial=None, input_digest=problem.revision, seed=0,
                  step_mm=step, ortools=ortools.__version__, work_limit=work, samples=0)
    model = cp.CpModel()
    boxes, areas = _rectangles(model, problem, step, extent)
    if not boxes:
        return result
    for entry in problem.entries:
        _approach(model, entry, boxes, lower, upper, origin, extent, step, problem.column_size)
    checked = _contacts(model, problem, boxes, step)
    _study(model, boxes, areas, extent, checked, paths)
    require(not model.validate(), "unsupported_trial_model")

    class Capture(cp.CpSolverSolutionCallback):
        def on_solution_callback(self):
            result["samples"] += 1
            bounds = {r: tuple(self.value(x) * step + origin[i % 2] for i, x in enumerate(box))
                      for r, box in boxes.items()}
            _, original_error = build(problem, bounds)
            row = dict(index=result["samples"], bounds_mm=bounds, input_digest=problem.revision,
                       strict_error=original_error, objective=self.objective_value)
            try:
                geo, gaps = trial_geometry(problem, row)
            except ValueError as exc:
                record(dict(row, rejected=str(exc)))
                return
            actual, _, issue = routes(problem, geo["openings"], geo["entrances"])
            row.update(missing=gaps, journeys=len(actual), route_error=issue)
            record(row)
            if issue:
                return
            best = result["trial"]
            if best is None or (len(gaps), -row["objective"]) < (len(best["missing"]), -best["objective"]):
                result.update(status="diagnostic_only", trial=row)

    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = 90
    solver.parameters.max_deterministic_time = work
    status = solver.solve(model, Capture())
    result.update(mesh_status=solver.status_name(status), seconds=solver.wall_time,
                  branches=solver.num_branches, conflicts=solver.num_conflicts)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--step-mm", type=int)
    args = parser.parse_args()
    state = json.loads(args.result.read_bytes())
    problem = read(state["site"], state["brief"], state["topology"])
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (args.output / "attempts.jsonl").open("x", encoding="utf-8") as log:
        report = probe(problem, lambda row: print(json.dumps(row, ensure_ascii=False), file=log),
                       step=args.step_mm)
    (args.output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report["trial"]:
        (args.output / "trial.json").write_text(json.dumps(report["trial"], ensure_ascii=False), encoding="utf-8")
    print(report["status"], report["samples"])


if __name__ == "__main__":
    main()
