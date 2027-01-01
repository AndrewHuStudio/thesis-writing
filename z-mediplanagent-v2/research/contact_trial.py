"""Optional offline contact study. Emit measured trials only, never LangGraph artifacts."""
import argparse
from collections import Counter, defaultdict
from itertools import pairwise
import json
from math import ceil, floor
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.layout.placements import contacts, resolve
from research.trial_geometry import trial_geometry
from services.geometry.circulation import routes
from services.geometry.fabric import build, opening_lengths, DOOR_WIDTH
from services.geometry.inputs import read, require, DOORS
from services.geometry.verification import inspect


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


def contact_choice(model, boxes, u, v, width, directions):
    """Represent the four possible common wall directions without fixing the room order."""
    a, b = boxes[u], boxes[v]
    choices = []
    for k in (0, 1):
        c = 1 - k
        for low, high, x, y in ((u, v, a, b), (v, u, b, a)):
            yes = model.new_bool_var("")
            choices.append(yes)
            if (low, high, k) in directions:
                model.add(yes == 1)
            model.add(x[k + 2] == y[k]).only_enforce_if(yes)
            model.add(x[c + 2] >= y[c] + width).only_enforce_if(yes)
            model.add(y[c + 2] >= x[c] + width).only_enforce_if(yes)
    match = model.new_bool_var("")
    model.add(sum(choices) == match)
    return match


def _contacts(model, problem, boxes, step, directions, protected):
    pairs = defaultdict(list)
    for link in problem.links:
        if link["kind"] != "indirect":
            pairs[tuple(sorted((link["a"], link["b"])))].append(link)
    widths = opening_lengths(problem)
    neighbors, checked = defaultdict(list), {}
    for (u, v), links in pairs.items():
        width = max(1, ceil(widths.get(frozenset((u, v)), 1) / step))
        match = checked[u, v] = contact_choice(model, boxes, u, v, width, directions)
        if (u, v) in protected:
            model.add(match == 1)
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


def _waiting_access(model, problem, checked):
    """Send one unit to each service via any chain of patient-authorised doors."""
    edges = {tuple(sorted((link["a"], link["b"]))) for link in problem.links
             if link["kind"] in DOORS and "patient" in link["actors"]}
    for start, targets in problem.waiting_services.items():
        n = len(targets)
        net = defaultdict(list)
        for a, b in sorted(edges):
            flow = model.new_int_var(-n, n, "")
            model.add(flow == 0).only_enforce_if(~checked[a, b])
            net[a].append(-flow)
            net[b].append(flow)
        for room in problem.rooms:
            model.add(sum(net[room]) == (-n if room == start else int(room in targets)))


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


def probe(problem, record, *, step=None, work=44, decisions=(), protect_controlled=False,
          protect_waiting=False, strict=False, seconds=90):
    """Sample complete room allocations. Failure on a mesh cannot establish infeasibility."""
    import ortools
    from ortools.sat.python import cp_model as cp

    step = problem.column_size if step is None else step
    require(type(step) is int and step > 0 and work > 0 and seconds > 0, "trial_parameters")
    pairs = {tuple(sorted((link["a"], link["b"]))) for link in problem.links if link["kind"] != "indirect"}
    selected = {tuple(sorted((a, b))) for a, b, _ in decisions}
    require(selected <= pairs and len(selected) == len(decisions)
            and all(k in (0, 1) for _, _, k in decisions), "trial_direction")
    protected = set(selected)
    gates = {tuple(sorted((link["a"], link["b"]))) for link in problem.links
             if link["kind"] == "controlled_door"}
    if protect_controlled:
        protected.update(gates)
    if strict:
        protected = pairs
    paths, _, conflict = routes(problem, problem.links, problem.entries)
    require(not conflict and not problem.outdoor, "unsupported_trial_input")
    traced = {tuple(sorted(pair)) for path in paths.values() for pair in pairwise(path)}
    physical = {tuple(sorted((link["a"], link["b"]))) for link in problem.links
                if link["kind"] in DOORS or link["kind"] == "window"}
    lower = [min(p[i] for p in problem.buildable) for i in range(2)]
    upper = [max(p[i] for p in problem.buildable) for i in range(2)]
    pad = (problem.column_size + 1) // 2
    origin = [ceil(v + pad) for v in lower]
    extent = [floor((upper[i] - pad - origin[i]) / step) for i in range(2)]
    result = dict(status="no_sample", trial=None, input_digest=problem.revision, seed=0,
                  step_mm=step, ortools=ortools.__version__, work_limit=work, samples=0,
                  seconds_limit=seconds, strict=strict, protect_waiting=protect_waiting, decisions=list(decisions),
                  controlled_outside_routes=[list(pair) for pair in sorted(gates - traced)], outcomes=Counter(),
                  protected=[list(pair) for pair in sorted(protected)])
    model = cp.CpModel()
    boxes, areas = _rectangles(model, problem, step, extent)
    if not boxes:
        return result
    for entry in problem.entries:
        _approach(model, entry, boxes, lower, upper, origin, extent, step, problem.column_size)
    checked = _contacts(model, problem, boxes, step, decisions, protected)
    if protect_waiting:
        _waiting_access(model, problem, checked)
    _study(model, boxes, areas, extent, checked, paths)
    require(not model.validate(), "unsupported_trial_model")

    class Capture(cp.CpSolverSolutionCallback):
        def log(self, row, outcome):
            result["outcomes"][outcome] += 1
            record(row)

        def on_solution_callback(self):
            result["samples"] += 1
            bounds = {r: tuple(self.value(x) * step + origin[i % 2] for i, x in enumerate(box))
                      for r, box in boxes.items()}
            _, original_error = build(problem, bounds)
            row = dict(index=result["samples"], bounds_mm=bounds, input_digest=problem.revision,
                       strict_error=original_error, objective=self.objective_value)
            try:
                geo, gaps = trial_geometry(problem, row)
                if not original_error:
                    inspect(problem, geo)
            except ValueError as exc:
                self.log(dict(row, rejected=str(exc)), str(exc))
                return
            realized = {tuple(sorted((link["a"], link["b"]))) for link in geo["openings"]}
            lengths = contacts({"geometry": geo}, decisions)
            if lengths is None or not (protected & physical) <= realized or (strict and original_error):
                self.log(dict(row, rejected="unrealized_intent"), "unrealized_intent")
                return
            row.update(contact_mm=lengths, checked=original_error is None)
            actual, _, issue = routes(problem, geo["openings"], geo["entrances"])
            row.update(missing=gaps, journeys=len(actual), route_error=issue)
            self.log(row, "route_error" if issue else original_error or "verified_geometry")
            if issue:
                return
            best = result["trial"]
            if best is None or (len(gaps), -row["objective"]) < (len(best["missing"]), -best["objective"]):
                result.update(status="diagnostic_only", trial=row)

    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = seconds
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
    parser.add_argument("--placements", type=Path, help="Layout placements JSON array")
    parser.add_argument("--protect-controlled", action="store_true")
    parser.add_argument("--protect-waiting", action="store_true", help="enforce patient access to waiting targets")
    parser.add_argument("--strict", action="store_true", help="require all interfaces during search")
    parser.add_argument("--seconds", type=float, default=90)
    args = parser.parse_args()
    state = json.loads(args.result.read_bytes())
    problem = read(state["site"], state["brief"], state["topology"])
    decisions = resolve(state["topology"], json.loads(args.placements.read_bytes())) if args.placements else ()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (args.output / "attempts.jsonl").open("x", encoding="utf-8") as log:
        report = probe(problem, lambda row: print(json.dumps(row, ensure_ascii=False), file=log),
                       step=args.step_mm, decisions=decisions, protect_controlled=args.protect_controlled,
                       protect_waiting=args.protect_waiting, strict=args.strict, seconds=args.seconds)
    (args.output / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if report["trial"]:
        (args.output / "trial.json").write_text(json.dumps(report["trial"], ensure_ascii=False), encoding="utf-8")
    print(report["status"], report["samples"])


if __name__ == "__main__":
    main()
