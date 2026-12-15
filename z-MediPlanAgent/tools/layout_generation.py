"""Construct bounded single-storey candidates from hierarchical instance graphs."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from math import sqrt

from shapely import Polygon, box, union_all
from shapely.affinity import translate

from core.tools import ToolError
from tools.layout_contract import BRIEF_KEY, INPUT_FIELDS, TOPOLOGY_KEY, prepare_layout_input


@dataclass(frozen=True)
class Strategy:
    name: str
    room_depth_mm: int
    court_gap_mm: int
    gate_neck_mm: int
    center_clusters: bool = False
    reverse_clusters: bool = False
    main_width_mm: int = 4200
    back_width_mm: int = 3200
    branch_width_mm: int = 2800
    door_mm: int = 1200
    frontage_depth_mm: int | None = None

    def __post_init__(self):
        positive = [self.room_depth_mm, self.main_width_mm, self.back_width_mm, self.branch_width_mm, self.door_mm]
        if self.frontage_depth_mm is not None:
            positive.append(self.frontage_depth_mm)
        if any(type(value) is not int or value <= 0 for value in positive) or any(
                type(value) is not int or value < 0 for value in (self.court_gap_mm, self.gate_neck_mm)):
            raise ValueError("Set positive integer millimetre dimensions and nonnegative gap and neck dimensions")


def fail(message, ids=()):
    raise ToolError("unsupported_layout_graph", message, affected_entities=sorted(ids))


def connected_components(graph, ids):
    pending = set(ids)
    while pending:
        start = min(pending)
        pending.remove(start)
        component, queue = {start}, [start]
        while queue:
            neighbours = graph[queue.pop()] & pending
            pending -= neighbours
            component.update(neighbours)
            queue.extend(sorted(neighbours))
        yield component


def rectangle(left, bottom, right, top):
    return [(left, bottom), (right, bottom), (right, top), (left, top)]


@dataclass
class Cluster:
    zone: str
    branch: str | None
    gate: str | None
    bundles: list


def classify(graph, spaces, hubs, entry_ids):
    clusters = []
    for component in connected_components(graph, spaces.keys() - set(hubs) - entry_ids):
        attached = {hub for hub in hubs if graph[hub] & component}
        zone = "through" if len(attached) == 2 else "front" if hubs[0] in attached else "back"
        local = [key for key in component if spaces[key]["semantics"]["type"] == "corridor"]
        if len(component) == 1 and len(attached) == 1:
            clusters.append(Cluster(zone, None, None, [sorted(component)]))
            continue
        if not attached or len(local) != 1:
            fail("Each compound group needs one local circulation instance and a primary interface", component)
        branch = local[0]
        primary = hubs[0] if zone in ("front", "through") else hubs[1]
        gates = (graph[primary] & component) - {branch}
        if len(gates) > 1 or (branch in graph[primary] and gates):
            fail("The prototype supports one public interface per group", component)
        gate = next(iter(gates), None)
        if gate and (spaces[gate]["semantics"]["type"] != "hall" or graph[gate] != {branch, primary}):
            fail("A group threshold must be a hall linked to its spine and local corridor", [gate, branch])
        if zone == "through" and graph[hubs[1]] & component != {branch}:
            fail("A dual-interface group needs one branch connection to the rear spine", component)
        leaves = component - {branch, gate}
        if not leaves or leaves - graph[branch]:
            fail("A local corridor needs direct access to each room it serves", component)
        bundles = [sorted(cluster) for cluster in connected_components(graph, leaves)]
        if any(len(bundle) > 2 for bundle in bundles):
            fail("The prototype embeds local room-to-room connections only within pairs", component)
        clusters.append(Cluster(zone, branch, gate, bundles))
    return clusters


@dataclass
class Placement:
    width: int
    depth: int
    shapes: dict


def target(area_targets, identifier):
    if (area := area_targets.get(identifier)) is None:
        fail("A placed room or waiting hall needs a numeric net-area target", [identifier])
    return area


def dimensions(areas, bundles, strategy):
    largest = max(target(areas, room) for bundle in bundles for room in bundle)
    depth = max(strategy.room_depth_mm, round(sqrt(largest) * 0.8))
    room_lengths = {room: max(strategy.door_mm + 100, round(target(areas, room) / depth))
                    for bundle in bundles for room in bundle}
    return depth, room_lengths


def group_plan(cluster, areas, strategy):
    depth, lengths = dimensions(areas, cluster.bundles, strategy)
    if cluster.branch is None:
        identifier, = cluster.bundles[0]
        if strategy.frontage_depth_mm is not None:
            depth = max(strategy.frontage_depth_mm, round(sqrt(target(areas, identifier)) * .65))
            lengths[identifier] = max(strategy.door_mm + 100, round(target(areas, identifier) / depth))
        return Placement(lengths[identifier], depth, {identifier: rectangle(0, 0, lengths[identifier], depth)})

    hall = 0
    branch_width = strategy.branch_width_mm
    width = 2 * depth + branch_width
    shapes = {}
    if cluster.gate:
        area = target(areas, cluster.gate)
        neck = min(strategy.gate_neck_mm, round(area / (3 * branch_width)))
        band = max(1500, round((area - neck * branch_width) / width))
        hall = band + neck
        shapes[cluster.gate] = (rectangle(0, 0, width, band) if not neck else
                                [(0, 0), (width, 0), (width, band), (depth + branch_width, band),
                                 (depth + branch_width, hall), (depth, hall), (depth, band), (0, band)])
    ends = [hall, hall]
    for bundle in sorted(cluster.bundles, key=lambda group: (-sum(lengths[key] for key in group), group)):
        lane = min(range(2), key=ends.__getitem__)
        x = 0 if lane == 0 else depth + branch_width
        for room in bundle:
            y = ends[lane]
            ends[lane] += lengths[room]
            shapes[room] = rectangle(x, y, x + depth, ends[lane])
    outer_depth = max(ends)
    shapes[cluster.branch] = rectangle(depth, hall, depth + branch_width, outer_depth)
    return Placement(width, outer_depth, shapes)


def coordinate_set(clusters, hubs, areas, strategy):
    bands = defaultdict(list)
    for cluster in clusters:
        bands[cluster.zone].append((cluster, group_plan(cluster, areas, strategy)))
    def band_width(rows):
        return sum(row.width for _, row in rows) + max(0, len(rows) - 1) * strategy.court_gap_mm

    length = max(map(band_width, bands.values()), default=5000)
    gap = max((row.depth for _, row in bands["through"]), default=0)
    main_top = strategy.main_width_mm
    rear_base, rear_top = main_top + gap, main_top + gap + strategy.back_width_mm
    plans = {hubs[0]: rectangle(0, 0, length, main_top)}
    if len(hubs) == 2:
        if gap == 0:
            fail("The two primary corridors need at least one group with both interfaces", hubs)
        plans[hubs[1]] = rectangle(0, rear_base, length, rear_top)
    for zone, base, sign in (("through", main_top, 1), ("front", 0, -1), ("back", rear_top, 1)):
        rows = bands[zone]
        if strategy.reverse_clusters:
            rows = sorted(rows, key=lambda pair: (-pair[1].depth, pair[0].branch or pair[0].bundles[0][0]))
        start = (length - band_width(rows)) // 2 if strategy.center_clusters else 0
        for cluster, row in rows:
            for identifier, ring in row.shapes.items():
                new_ring = ([(x, gap if y == row.depth else y) for x, y in ring]
                            if zone == "through" and identifier == cluster.branch else ring)
                plans[identifier] = [(start + x, base + sign * y) for x, y in new_ring]
            start += row.width + strategy.court_gap_mm
    return plans, length


def balanced_plan(clusters, hubs, areas, strategy, spaces, log):
    """Adapt measured wing allocation to typed brief frontages, without survey coordinates."""
    from tools.layout_network.banks import balance_components
    from tools.layout_network.program import Unsupported

    if len(hubs) != 1 or any(c.branch for c in clusters):
        fail("Two-sided frontage needs one main corridor with directly served spaces", hubs)
    rows = {c.bundles[0][0]: group_plan(c, areas, strategy) for c in clusters}
    if not rows:
        fail("No room frontages", hubs)
    keys = sorted(rows, key=lambda k: (-rows[k].width, k))
    total = sum(row.width for row in rows.values())
    try:
        # A one-millimetre unit strip turns the area allocator into a frontage allocator.
        banks = balance_components(keys, [rows[k].width for k in keys], [(total, 1)] * 2, log)
    except Unsupported as error:
        fail(str(error), hubs)
    length = max(sum(rows[key].width for key in bank) for bank in banks)
    top = strategy.main_width_mm
    plans = {hubs[0]: rectangle(0, 0, length, top)}
    for bank, base, sign in zip(banks, (0,top), (-1,1)):
        def order(k):
            return {"hall":0, "consultation":1}.get(spaces[k]["semantics"]["type"],2), k
        start = 0
        for key in sorted(bank, key=order, reverse=strategy.reverse_clusters):
            plans[key] = [(start+x,base+sign*y) for x,y in rows[key].shapes[key]]
            start += rows[key].width
    log.append(dict(operation="frontage_mm", banks=banks, length=length))
    return plans, length


def mm_polygon(row):
    return Polygon([(round(x * 1000), round(y * 1000)) for x, y in row["exterior"]],
                   holes=[[(round(x * 1000), round(y * 1000)) for x, y in ring] for ring in row["holes"]])


def add_entries(plans, length, graph, hubs, anchors, envelope, areas):
    west, _, east, _ = envelope.bounds
    used = set()
    outer_walls = {}
    for key, (x, _) in sorted(anchors.items()):
        adjacent = graph[key]
        if len(adjacent) != 1 or not adjacent <= set(hubs):
            fail("An entrance must face exactly one primary circulation instance", {key, *adjacent})
        spine, = adjacent
        left = x <= (west + east) / 2
        if (spine, left) in used:
            fail("Two entrances request the same end of one primary corridor", [key, spine])
        used.add((spine, left))
        bottom, top = min(y for _, y in plans[spine]), max(y for _, y in plans[spine])
        depth = max(2400, round(areas.get(key, 10_000_000) / (top - bottom)))
        inner = 0 if left else length
        outer = inner + (-depth if left else depth)
        plans[key] = rectangle(min(inner, outer), bottom, max(inner, outer), top)
        outer_walls[key] = [(outer, bottom), (outer, top)]
    return outer_walls


def choose_origin(plans, outer_walls, anchors, envelope):
    footprint = union_all([Polygon(ring) for ring in plans.values()])
    a, b, c, d = map(round, footprint.bounds)
    west, south, east, north = map(round, envelope.bounds)
    xs = sorted({round(west - a + t * max(0, east - west - c + a) / 4) for t in range(5)})
    ys = sorted({round(south - b + t * max(0, north - south - d + b) / 4) for t in range(5)})
    ranked = []
    for x in xs:
        for y in ys:
            # A translated rectangular envelope is sufficient, and exact polygons decide ambiguous placements.
            moved_bounds = box(a + x, b + y, c + x, d + y)
            if envelope.covers(moved_bounds):
                outside = 0
            elif moved_bounds.intersects(envelope):
                outside = translate(footprint, x, y).difference(envelope).area
            else:
                outside = footprint.area
            distance = sum((wall[0][0] + x - anchors[key][0]) ** 2 +
                           ((wall[0][1] + wall[1][1]) / 2 + y - anchors[key][1]) ** 2
                           for key, wall in outer_walls.items())
            ranked.append((outside, distance, x, y))
    outside, _, x, y = min(ranked)
    return (x, y), len(ranked), outside / 1_000_000


def straight_segments(shape):
    if shape.geom_type == "LineString":
        yield from pairwise(shape.coords)
    for part in getattr(shape, "geoms", ()):
        yield from straight_segments(part)


def place_door(segments, width):
    options = []
    for start, end in segments:
        start, end = sorted((tuple(map(round, start)), tuple(map(round, end))))
        axis = 0 if start[1] == end[1] else 1
        span = end[axis] - start[axis]
        if span >= width + 100:
            a, b = list(start), list(start)
            a[axis] += (span - width) // 2
            b[axis] = a[axis] + width
            options.append((-span, a, b))
    if options:
        _, start, end = min(options)
        return [start, end]
    return None


def generate_candidate(store, request, primary_ids, strategy):
    prepared = prepare_layout_input(store, request)
    brief, topology = prepared[BRIEF_KEY], prepared[TOPOLOGY_KEY]
    spaces = {row["id"]: row for row in topology["instances"]}
    hubs = tuple(primary_ids)
    if not 1 <= len(hubs) <= 2 or len(set(hubs)) != len(hubs) or any(
            key not in spaces or spaces[key]["semantics"]["type"] != "corridor" for key in hubs):
        fail("Select one or two distinct formal primary circulation instances", hubs)
    edges = [(row["from_id"], row["to_id"]) for row in topology["instance_plan"]["relations"] if row["kind"] == "access"]
    graph = {key: set() for key in spaces}
    for start, end in edges:
        graph[start].add(end)
        graph[end].add(start)
    if len(hubs) == 2 and hubs[1] in graph[hubs[0]]:
        fail("Direct connection between the primary spines requires a different embedding", hubs)
    site = prepared["site"]
    anchors = {row["id"]: tuple(round(value * 1000) for value in row["point"]) for row in site["entrance_anchors"]}
    areas = {row["id"]: round(row["unit_net_m2"]["value"] * 1_000_000) for row in brief["rooms"]
             if row["unit_net_m2"]["value"] is not None}
    targets = {key: areas[space["room_id"]] for key, space in spaces.items() if space["room_id"] in areas}
    clusters = classify(graph, spaces, hubs, set(anchors))
    allocation = []
    if strategy.name == "balanced":
        plans, length = balanced_plan(clusters,hubs,targets,strategy,spaces,allocation)
    else:
        plans, length = coordinate_set(clusters, hubs, targets, strategy)
    envelope = union_all([mm_polygon(row["polygon"]) for row in site["buildable_areas"]])
    outside_walls = add_entries(plans, length, graph, hubs, anchors, envelope, targets)
    (dx, dy), placements, outside = choose_origin(plans, outside_walls, anchors, envelope)

    def to_metres(points):
        return [[(x + dx) / 1000, (y + dy) / 1000] for x, y in points]

    rooms = [{"id": key, "room_id": spaces[key]["room_id"],
              "polygon": {"exterior": to_metres(plans[key]), "holes": []}} for key in sorted(spaces)]
    shapes = {key: Polygon(ring) for key, ring in plans.items()}
    openings, missing = [], []
    for index, (start, end) in enumerate([*edges, *((key, None) for key in sorted(anchors))], 1):
        segments = ([outside_walls[start]] if end is None else
                    straight_segments(shapes[start].boundary.intersection(shapes[end].boundary)))
        if segment := place_door(segments, strategy.door_mm):
            openings.append({"id": f"opening_{index:03d}", "from_id": start, "to_id": end,
                             "segment": to_metres(segment)})
        else:
            missing.append([start, end])
    layout = {key: prepared[key] for key in INPUT_FIELDS}
    layout.update(schema_version=1, geometry_review="unverified", spaces=rooms, openings=openings)
    return layout, {**({"allocation":allocation} if allocation else {}), "group_components": len(clusters), "translation_probes": placements,
                    "outside_area_estimate_m2": outside, "unplaced_openings": missing,
                    "primary_ids": list(hubs), "branch_instances": sum(cluster.branch is not None for cluster in clusters)}
