"""Solve independent space geometry and required contacts inside a site mask."""

from collections import defaultdict
from dataclasses import dataclass
from math import ceil, floor

import networkx as nx
from ortools.sat.python import cp_model
from shapely import Polygon, box, union_all
from shapely.affinity import scale

from core.tools import ToolError
from tools.layout_contract import BRIEF_KEY, INPUT_FIELDS, TOPOLOGY_KEY, prepare_layout_input
from tools.layout_generation import place_door, straight_segments


SITE_SIDES = ("west", "east", "south", "north")


@dataclass(frozen=True)
class Search:
    objective: str
    seconds: float
    grid_mm: int = 500
    seed: int = 2026
    workers: int = 6
    first: bool = False
    approach_band_m: float = 8
    area_tolerance: float | None = None
    bend_busiest: bool = False
    entry_recess_m: float = 0

    def __post_init__(self):
        if self.objective not in {"compact", "frontage"} or min(
                self.seconds, self.grid_mm, self.workers, self.approach_band_m) <= 0:
            raise ValueError("Invalid embedding search configuration")
        if self.area_tolerance is not None and not 0 <= self.area_tolerance <= .5:
            raise ValueError("Area tolerance must be between zero and one half")
        if self.entry_recess_m < 0:
            raise ValueError("Entry recess must be nonnegative")


def formal_graph(topology):
    graph = nx.Graph()
    graph.add_nodes_from(sorted(row["id"] for row in topology["instances"]))
    graph.add_edges_from(sorted(tuple(sorted((row["from_id"], row["to_id"])))
                                for row in topology["instance_plan"]["relations"] if row["kind"] == "access"))
    return graph


def nonplanar_witness(graph):
    planar, obstruction = nx.check_planarity(graph, counterexample=True)
    if planar:
        return None
    reduced = obstruction.copy()
    for vertex in list(reduced):
        if reduced.degree(vertex) == 2:
            left, right = tuple(reduced[vertex])
            reduced.remove_node(vertex)
            reduced.add_edge(left, right)
    name = ("K3,3" if nx.is_isomorphic(reduced, nx.complete_bipartite_graph(3, 3)) else
            "K5" if nx.is_isomorphic(reduced, nx.complete_graph(5)) else None)
    return {"type": name, "instance_ids": sorted(obstruction),
            "edges": sorted(sorted((a, b)) for a, b in obstruction.edges)}


def in_millimetres(row):
    return scale(Polygon(row["exterior"], holes=row["holes"]), 1000, 1000, origin=(0, 0))


def mask_cells(site, grid):
    envelope = union_all([in_millimetres(row["polygon"]) for row in site["buildable_areas"]])
    west, south, east, north = envelope.bounds
    x0, y0 = ceil(west / grid) * grid, ceil(south / grid) * grid
    width, height = floor((east - x0) / grid), floor((north - y0) / grid)
    if min(width, height) < 1 or width * height > 100_000:
        raise ToolError("embedding_grid_domain", "Use a grid with 1 to 100,000 possible site cells")
    rectangles, active, usable = [], {}, 0
    for y in range(height):
        unavailable = []
        for x in range(width):
            left, bottom = x0 + x * grid, y0 + y * grid
            if envelope.covers(box(left, bottom, left + grid, bottom + grid)):
                usable += 1
            else:
                unavailable.append(x)
        runs = {}
        for index, x in enumerate(unavailable):
            if index == 0 or x != unavailable[index - 1] + 1:
                start = x
            if index == len(unavailable) - 1 or x + 1 != unavailable[index + 1]:
                runs[start, x + 1] = active.get((start, x + 1), y)
        rectangles.extend((a, start_y, b, y) for (a, b), start_y in active.items() if (a, b) not in runs)
        active = runs
    rectangles.extend((a, start_y, b, height) for (a, b), start_y in active.items())
    return (x0, y0), width, height, rectangles, usable


@dataclass
class RoomVars:
    x: object
    y: object
    right: object
    top: object
    width: object
    height: object
    penalty: object


def room_sizes(area, space_type, degree, grid, width, height, area_tolerance=None):
    cell_area = (grid / 1000) ** 2
    circulation = space_type in {"corridor", "hall"}
    aim = area if area is not None else max(12, 4.5 * degree)
    low, high = ((.66, 1.75) if circulation else (.86, 1.14))
    if area is not None and area_tolerance is not None:
        low, high = 1 - area_tolerance, 1 + area_tolerance
    span = ceil((1.75 if circulation else 2.0) * 1000 / grid)
    ratio = 18 if space_type == "corridor" else 4 if circulation else 3
    return [(w, h, round(abs(w * h * cell_area - aim) * 100 / aim))
            for w in range(span, min(width, floor(aim * high / cell_area / span)) + 1)
            for h in range(span, min(height, floor(aim * high / cell_area / w)) + 1)
            if w * h * cell_area >= aim * low and max(w, h) <= ratio * min(w, h)]


def create_room(model, identifier, sizes, width, height):
    x = model.new_int_var(0, width, f"x_{identifier}")
    y = model.new_int_var(0, height, f"y_{identifier}")
    w = model.new_int_var_from_domain(cp_model.Domain.from_values(sorted({row[0] for row in sizes})), f"w_{identifier}")
    h = model.new_int_var_from_domain(cp_model.Domain.from_values(sorted({row[1] for row in sizes})), f"h_{identifier}")
    right = model.new_int_var(1, width, f"right_{identifier}")
    top = model.new_int_var(1, height, f"top_{identifier}")
    penalty = model.new_int_var(0, max(row[2] for row in sizes), f"area_loss_{identifier}")
    model.add_allowed_assignments((w, h, penalty), sizes)
    return RoomVars(x, y, right, top, w, h, penalty)


def contact_options(model, a, b, minimum, name):
    options = [model.new_bool_var(f"{name}_{direction}") for direction in SITE_SIDES]
    # Each variable chooses a true positive-length contact, allowing four alternatives in the model.
    args = ((a.right, b.x, a.y, b.y, a.top, b.top),
            (b.right, a.x, a.y, b.y, a.top, b.top),
            (a.top, b.y, a.x, b.x, a.right, b.right),
            (b.top, a.y, a.x, b.x, a.right, b.right))
    for choice, (end, start, low_a, low_b, high_a, high_b) in zip(options, args, strict=True):
        model.add(end == start).only_enforce_if(choice)
        for low in (low_a, low_b):
            for high in (high_a, high_b):
                model.add(low + minimum <= high).only_enforce_if(choice)
    return options


def add_compound_room(model, main, extension, area, tolerance, grid, width, height):
    join = contact_options(model, main, extension, ceil(1500 / grid), "compound_join")
    model.add_exactly_one(join)
    # A proper shoulder keeps the compound space from collapsing into a larger rectangle.
    for side, choice in enumerate(join):
        left, right, start, end = ((main.y, main.top, extension.y, extension.top) if side < 2 else
                                   (main.x, main.right, extension.x, extension.right))
        model.add(start >= left).only_enforce_if(choice)
        model.add(end <= right).only_enforce_if(choice)
        model.add(end - start < right - left).only_enforce_if(choice)
    products = []
    for index, part in enumerate((main, extension)):
        cell_count = model.new_int_var(1, width * height, f"compound_cells_{index}")
        model.add_multiplication_equality(cell_count, (part.width, part.height))
        products.append(cell_count)
    cell_area = (grid / 1000) ** 2
    low, high = ((1 - tolerance, 1 + tolerance) if tolerance is not None else (.66, 1.75))
    model.add_linear_constraint(sum(products), ceil(area * low / cell_area), floor(area * high / cell_area))


def approach(model, room, anchor, site, origin, width, height, search, identifier):
    parcel = in_millimetres(site["boundary"]["polygon"]).bounds
    ax, ay = (value * 1000 for value in anchor)
    distances = (abs(ax - parcel[0]), abs(ax - parcel[2]), abs(ay - parcel[1]), abs(ay - parcel[3]))
    side = min(range(4), key=distances.__getitem__)
    edges = (room.x, room.right, room.y, room.top)
    recess = floor(search.entry_recess_m * 1000 / search.grid_mm)
    limits = (0, width, 0, height)
    gap = edges[side] - limits[side] if side % 2 == 0 else limits[side] - edges[side]
    model.add(gap <= recess)
    longitudinal = (ay - origin[1] if side < 2 else ax - origin[0]) / search.grid_mm
    observed = (room.y + room.top) if side < 2 else (room.x + room.right)
    distance = model.new_int_var(0, 4 * (width + height) + abs(round(2 * longitudinal)), f"entry_dist_{identifier}")
    model.add_abs_equality(distance, observed - round(2 * longitudinal))
    model.add(distance <= round(2 * search.approach_band_m * 1000 / search.grid_mm))
    return side, distance, entry_apron(model, room, side, gap, search.grid_mm, width, height, identifier) if recess else None


def entry_apron(model, room, side, gap, grid, width, height, identifier):
    """Reserve an empty strip from the entrance midpoint to the selected site face."""
    span = ceil(2000 / grid)
    lower, upper = (room.y, room.top) if side < 2 else (room.x, room.right)
    at = model.new_int_var(0, max(width, height), f"apron_at_{identifier}")
    model.add(at >= lower)
    model.add(at + span <= upper)
    model.add_linear_constraint(2 * at + span - lower - upper, 0, 1)
    transverse = model.new_fixed_size_interval_var(at, span, f"apron_transverse_{identifier}")
    start, end = ((0, room.x), (room.right, width), (0, room.y), (room.top, height))[side]
    outward = model.new_interval_var(start, gap, end, f"apron_outward_{identifier}")
    return (outward, transverse) if side < 2 else (transverse, outward)


def bounding_perimeter(model, rooms, width, height, label):
    west, east = model.new_int_var(0, width, f"west_{label}"), model.new_int_var(0, width, f"east_{label}")
    south, north = model.new_int_var(0, height, f"south_{label}"), model.new_int_var(0, height, f"north_{label}")
    for var, attr, extremum in ((west, "x", model.add_min_equality), (east, "right", model.add_max_equality),
                                (south, "y", model.add_min_equality), (north, "top", model.add_max_equality)):
        extremum(var, [getattr(room, attr) for room in rooms])
    return east - west + north - south


def objective(model, rooms, info, entry_costs, width, height, mode, extension=None):
    base = 2 * bounding_perimeter(model, [*rooms.values(), *([extension] if extension else [])],
                                 width, height, "all") + sum(entry_costs)
    groups = defaultdict(list)
    for key, room in rooms.items():
        if info[key]["semantics"]["type"] not in {"entrance", "corridor"}:
            groups[info[key]["group_id"]].append(room)
    base += sum(bounding_perimeter(model, group, width, height, label)
                for label, group in sorted(groups.items()) if len(group) > 1)
    penalty = 2 * sum(room.penalty for room in rooms.values())
    if mode == "frontage":
        frontage = []
        uses_frontage = {"consultation", "examination", "treatment", "hall", "observation"}
        for key, room in rooms.items():
            if info[key]["semantics"]["type"] in uses_frontage:
                distance = model.new_int_var(0, max(width, height), f"frontage_{key}")
                model.add_min_equality(distance, [room.x, width - room.right, room.y, height - room.top])
                frontage.append(distance)
        base = base + 3 * sum(frontage)
    model.minimize(base + penalty)


def exterior_segments(shape, side):
    west, south, east, north = shape.bounds
    if side == 0:
        return [((west, south), (west, north))]
    if side == 1:
        return [((east, south), (east, north))]
    if side == 2:
        return [((west, south), (east, south))]
    return [((west, north), (east, north))]


def assemble_layout(prepared, information, graph, shapes, entries, door_mm):
    def metres(points):
        return [[round(x) / 1000, round(y) / 1000] for x, y in points]

    spaces = [{"id": key, "room_id": information[key]["room_id"],
               "polygon": {"exterior": metres(list(shape.exterior.coords)[:-1]), "holes": []}}
              for key, shape in sorted(shapes.items())]
    openings, missing = [], []
    for index, (a, b) in enumerate([*sorted(graph.edges), *((key, None) for key in sorted(entries))], 1):
        lines = (exterior_segments(shapes[a], entries[a]) if b is None else
                 straight_segments(shapes[a].boundary.intersection(shapes[b].boundary)))
        if segment := place_door(lines, door_mm):
            openings.append({"id": f"opening_{index:03d}", "from_id": a, "to_id": b, "segment": metres(segment)})
        else:
            missing.append([a, b])
    value = {key: prepared[key] for key in INPUT_FIELDS}
    return value | {"schema_version": 1, "geometry_review": "unverified", "spaces": spaces, "openings": openings}, missing


def solve_embedding(store, request, search, *, distinct_from=None):
    prepared = prepare_layout_input(store, request)
    topology, brief = prepared[TOPOLOGY_KEY], prepared[BRIEF_KEY]
    graph = formal_graph(topology)
    if witness := nonplanar_witness(graph):
        return None, {"status": "nonplanar", "witness": witness}
    site = prepared["site"]
    grid, door_mm = search.grid_mm, 1200
    origin, width, height, obstacles, usable = mask_cells(site, grid)
    information = {row["id"]: row for row in topology["instances"]}
    targets = {row["id"]: row["unit_net_m2"]["value"] for row in brief["rooms"]}
    model, rooms, x_intervals, y_intervals = cp_model.CpModel(), {}, [], []
    eligible = [key for key, row in information.items() if row["semantics"]["type"] == "corridor"]
    compound = max(eligible, key=lambda key: (graph.degree[key], key)) if search.bend_busiest and eligible else None
    extensions = {}
    for key, instance in sorted(information.items()):
        area = targets.get(instance["room_id"])
        choices = room_sizes(area, instance["semantics"]["type"], graph.degree[key],
                             grid, width, height, search.area_tolerance)
        if key == compound:
            tolerance = search.area_tolerance if area is not None else None
            area = area or max(12, 4.5 * graph.degree[key])
            span = ceil(1750 / grid)
            upper = area * (1.75 if tolerance is None else 1 + tolerance) / (grid / 1000) ** 2
            choices = [(w, h, 0) for w in range(span, min(width, floor(upper / span)) + 1)
                       for h in range(span, min(height, floor(upper / w)) + 1) if w * h + span ** 2 <= upper]
        if not choices:
            return None, {"status": "dimension_domain_empty", "instance_id": key}
        room = rooms[key] = create_room(model, key, choices, width, height)
        x_intervals.append(model.new_interval_var(room.x, room.width, room.right, f"x_i_{key}"))
        y_intervals.append(model.new_interval_var(room.y, room.height, room.top, f"y_i_{key}"))
        if key == compound:
            extension = extensions[key] = create_room(model, "compound_extension", choices, width, height)
            x_intervals.append(model.new_interval_var(extension.x, extension.width, extension.right, "extension_x"))
            y_intervals.append(model.new_interval_var(extension.y, extension.height, extension.top, "extension_y"))
            add_compound_room(model, room, extension, area, tolerance, grid, width, height)
    room_x_intervals, room_y_intervals = tuple(x_intervals), tuple(y_intervals)
    for index, (x, y, right, top) in enumerate(obstacles):
        x_intervals.append(model.new_fixed_size_interval_var(x, right - x, f"mask_x_{index}"))
        y_intervals.append(model.new_fixed_size_interval_var(y, top - y, f"mask_y_{index}"))
    model.add_no_overlap_2d(x_intervals, y_intervals)
    interchangeable = defaultdict(list)
    for key, row in sorted(information.items()):
        if row["room_id"] is not None and row["semantics"]["type"] != "entrance":
            interchangeable[row["room_id"], frozenset(graph[key])].append(rooms[key])
    for twins in interchangeable.values():
        for first, second in zip(twins, twins[1:]):
            model.add(first.x * (height + 1) + first.y < second.x * (height + 1) + second.y)
    minimum = ceil((door_mm + 100) / grid)
    options = {}
    for index, (a, b) in enumerate(sorted(graph.edges)):
        choices = contact_options(model, rooms[a], rooms[b], minimum, f"contact{index}")
        if a in extensions or b in extensions:
            choices.extend(contact_options(model, extensions.get(a, rooms[a]), extensions.get(b, rooms[b]),
                                           minimum, f"compound_contact{index}"))
        model.add_exactly_one(choices)
        options[f"{a}|{b}"] = choices
    if distinct_from is not None:
        previous = [sum(var for index, var in enumerate(options[pair]) if index % 4 // 2 == direction // 2)
                    for pair, direction in distinct_from.items()]
        change = max(1, len(previous) // 4)
        model.add_linear_constraint(sum(previous), change, len(previous) - change)
    entry_sides, distances = {}, []
    for anchor in site["entrance_anchors"]:
        key = anchor["id"]
        entry_sides[key], distance, apron = approach(model, rooms[key], anchor["point"], site, origin, width, height,
                                                   search, key)
        if apron:
            model.add_no_overlap_2d([*room_x_intervals, apron[0]], [*room_y_intervals, apron[1]])
        distances.append(distance)
    objective(model, rooms, information, distances, width, height, search.objective, extensions.get(compound))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = search.seconds
    solver.parameters.random_seed = search.seed
    solver.parameters.num_search_workers = search.workers
    solver.parameters.stop_after_first_solution = search.first
    result = solver.solve(model)
    details = {"status": solver.status_name(result).lower(), "wall_s": solver.wall_time, "branches": solver.num_branches,
               "conflicts": solver.num_conflicts, "usable_cells": usable, "obstacle_boxes": len(obstacles),
               "entry_faces": {key: SITE_SIDES[side] for key, side in entry_sides.items()},
               "limit_reached": solver.wall_time >= search.seconds * .99, "compound_instance_id": compound}
    if result not in {cp_model.FEASIBLE, cp_model.OPTIMAL}:
        return None, details
    shapes = {}
    def rectangle(room):
        x, y, right, top = (solver.value(var) * grid for var in (room.x, room.y, room.right, room.top))
        return box(origin[0] + x, origin[1] + y, origin[0] + right, origin[1] + top)

    for key, room in rooms.items():
        shapes[key] = rectangle(room)
        if key in extensions:
            shapes[key] = shapes[key].union(rectangle(extensions[key]))
    layout, missing = assemble_layout(prepared, information, graph, shapes, entry_sides, door_mm)
    details.update(contact_sides={pair: next(i % 4 for i, var in enumerate(vars_) if solver.boolean_value(var))
                                  for pair, vars_ in options.items()},
                   objective=solver.objective_value, unplaced_openings=missing)
    return layout, details
