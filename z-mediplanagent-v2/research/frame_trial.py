"""Offline simultaneous frame and room study. All declared contacts are mandatory."""
from collections import Counter
from itertools import pairwise
from math import ceil, floor

from research.contact_trial import _approach, _rectangles, contact_choice
from services.geometry.circulation import routes
from services.geometry.fabric import DOOR_WIDTH, WINDOW_WIDTH, fit_regions, metres
from services.geometry.geometry import corners, has_void
from services.geometry.inputs import DOORS, require
from services.geometry.regions import partition
from services.geometry.verification import inspect


def frame_axes(model, extent, bays, lo, hi, variation):
    """Variable origin, pitch and local adjustment on each transverse axis."""
    axes = []
    for n, count in zip(extent, bays):
        ticks = [model.new_int_var(0, n, "") for _ in range(count + 1)]
        pitch = model.new_int_var(lo, hi, "")
        for a, b in pairwise(ticks):
            model.add_linear_constraint(b - a, lo, hi)
            model.add_linear_constraint(b - a - pitch, -variation, variation)
        axes.append(ticks)
    return axes


def coordinate(model, axes, boxes):
    """A room may span bays in either direction. No unreviewed interior posts."""
    for k, ticks in enumerate(axes):
        model.add_min_equality(ticks[0], [b[k] for b in boxes.values()])
        model.add_max_equality(ticks[-1], [b[k + 2] for b in boxes.values()])
    for box in boxes.values():
        strips = []
        # An interior intersection exists iff the room straddles axes in BOTH directions.
        for k, ticks in enumerate(axes):
            for low, high in pairwise(ticks):
                within = model.new_bool_var("")
                model.add(box[k] >= low).only_enforce_if(within)
                model.add(box[k + 2] <= high).only_enforce_if(within)
                strips.append(within)
        model.add_bool_or(strips)


def interfaces(model, problem, boxes, step, decisions):
    """Reserve clear widths. Actual piers and slots are checked by fit_regions."""
    widths = Counter()
    for row in problem.links:
        if row["kind"] == "indirect":
            continue
        pair = tuple(sorted((row["a"], row["b"])))
        widths[pair] += (DOOR_WIDTH if row["kind"] in DOORS else
                         WINDOW_WIDTH if row["kind"] == "window" else 0)
    chosen = {tuple(sorted((a, b))) for a, b, k in decisions}
    require(len(chosen) == len(decisions) and chosen <= widths.keys()
            and all(k in (0, 1) for a, b, k in decisions), "trial_direction")
    for (u, v), mm in widths.items():
        width = max(1, ceil(mm / step))
        match = contact_choice(model, boxes, u, v, width, decisions)
        model.add(match == 1)


def construct(problem, bounds, axes):
    """Use the existing partition, pier, opening and independent audit for orthogonal layouts."""
    if has_void(bounds.values()):
        raise ValueError("unassigned_void")
    frame = dict(x=metres(axes[0]), y=metres(axes[1]), open_spaces=[])
    rooms = [dict(id=rid, polygon=[metres(p) for p in corners(box)]) for rid, box in bounds.items()]
    geometry = dict(units="m", representation="orthogonal", outdoor=[], rooms=rooms, frame=frame)
    regions, _ = partition(problem, geometry)
    fittings, issue = fit_regions(problem, regions, frame=frame)
    require(not issue, issue)
    geometry.update(fittings)
    receipt, measures = inspect(problem, geometry)
    return geometry, receipt, measures


def exposure(model, problem, boxes, origin, extent, step):
    """Any approach face seeing the source may have an outside door. Test the ray at replay."""
    width = ceil((DOOR_WIDTH + 2) / step)
    for entry in problem.entries:
        source, room = entry["source"], entry["room"]
        box = boxes[room]
        faces = []
        for side, wall in enumerate(box):
            k, c = side % 2, 1 - side % 2
            offset = (source[k] - origin[k]) / step
            positive = side >= 2
            face = model.new_bool_var("")
            faces.append(face)
            model.add(wall < ceil(offset) if positive else wall > floor(offset)).only_enforce_if(face)
            start = model.new_int_var(0, extent[c], "")
            model.add(start >= box[c]).only_enforce_if(face)
            model.add(start + width <= box[c + 2]).only_enforce_if(face)
            for key, other in boxes.items():
                if key == room:
                    continue
                before, after, clear = [model.new_bool_var("") for _ in range(3)]
                model.add(other[c + 2] <= start).only_enforce_if(before)
                model.add(other[c] >= start + width).only_enforce_if(after)
                model.add(other[k] != wall if positive else other[k + 2] != wall).only_enforce_if(clear)
                model.add_bool_or([before, after, clear, ~face])
        model.add_exactly_one(faces)


def study(problem, *, bays, span_mm, step=100, variation_mm=0, seconds=45, work=44,
          decisions=(), record=None, directional=False):
    """Grid failure applies only to this sample. No graph writes or publication."""
    import ortools
    from ortools.sat.python import cp_model as cp

    require(len(bays) == len(span_mm) == 2 and all(type(x) is int and x > 0
            for x in (*bays, *span_mm, step)) and max(bays) < 256 and span_mm[0] <= span_mm[1]
            and type(variation_mm) is int and variation_mm >= 0 and seconds > 0 and work > 0, "frame_parameters")
    require(not problem.outdoor, "unsupported_trial_input")
    result = dict(status="no_sample", input_digest=problem.revision, geometry=None, outcomes=Counter(),
                  step_mm=step, bays=bays, span_mm=span_mm, variation_mm=variation_mm, decisions=list(decisions), directional=directional,
                  ortools=ortools.__version__, seed=0, seconds_limit=seconds, work_limit=work, samples=0)
    _, _, conflict = routes(problem, problem.links, problem.entries)
    if conflict:
        result.update(status="upstream_conflict", conflict=conflict)
        return result
    pad = (problem.column_size + 1) // 2
    origin = [ceil(min(p[k] for p in problem.buildable)) + pad for k in (0, 1)]
    extent = [floor((max(p[k] for p in problem.buildable) - pad - origin[k]) / step) for k in (0, 1)]
    lo = ceil(max(problem.column_size, span_mm[0]) / step)
    hi = min(span_mm[1], problem.max_span or span_mm[1]) // step
    if lo > hi or any(n * lo > size for n, size in zip(bays, extent)):
        result["outcomes"]["span_domain"] += 1
        return result
    model = cp.CpModel()
    axes = frame_axes(model, extent, bays, lo, hi, variation_mm // step)
    boxes, areas = _rectangles(model, problem, step, extent)
    if not boxes:
        result["outcomes"]["area_domain"] += 1
        return result
    if directional:
        lower = [min(p[k] for p in problem.buildable) for k in (0, 1)]
        upper = [max(p[k] for p in problem.buildable) for k in (0, 1)]
        for entry in problem.entries:
            _approach(model, entry, boxes, lower, upper, origin, extent, step, problem.column_size)
    else:
        exposure(model, problem, boxes, origin, extent, step)
    coordinate(model, axes, boxes)
    interfaces(model, problem, boxes, step, decisions)
    cover = model.new_int_var(0, extent[0] * extent[1], "")
    model.add_multiplication_equality(cover, [ticks[-1] - ticks[0] for ticks in axes])
    model.add(sum(areas) <= cover)
    model.minimize(cover - sum(areas))
    require(not model.validate(), "unsupported_frame_model")

    class Capture(cp.CpSolverSolutionCallback):
        def on_solution_callback(self):
            result["samples"] += 1
            bounds = {rid: tuple(origin[i % 2] + self.value(v) * step for i, v in enumerate(b))
                      for rid, b in boxes.items()}
            lines = [[origin[k] + self.value(v) * step for v in ticks] for k, ticks in enumerate(axes)]
            row = dict(bounds_mm=bounds, axes_mm=lines, index=result["samples"], input_digest=problem.revision)
            try:
                geometry, receipt, measures = construct(problem, bounds, lines)
            except ValueError as exc:
                row["outcome"] = str(exc)
            else:
                row["outcome"] = "verified_geometry"
                result.update(status="verified_geometry", geometry=geometry, checks=receipt["checks"],
                              measures=measures)
                self.stop_search()
            result["outcomes"][row["outcome"]] += 1
            if record is not None:
                record(row)

    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = result["seed"]
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.max_deterministic_time = work
    status = solver.solve(model, Capture())
    result.update(mesh_status=solver.status_name(status), seconds=solver.wall_time,
                  branches=solver.num_branches, conflicts=solver.num_conflicts)
    return result
