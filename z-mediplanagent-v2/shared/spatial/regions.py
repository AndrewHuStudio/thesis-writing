"""Measure orthogonal regions in integer millimetres. No placement or search state."""
from dataclasses import dataclass
from itertools import combinations, pairwise

from .geometry import contains, edges, has_void, overlap, simple, twice_area
from .inputs import digest, keyed, point, records, require, Unsupported


def slices(polygon, axis):
    """Split at every vertex ordinate. Intersections inside a band have constant order."""
    c = 1 - axis
    for lo, hi in pairwise(sorted({p[c] for p in polygon})):
        hits = sorted(a[axis] for a, b in edges(polygon) if min(a[c], b[c]) <= lo < max(a[c], b[c]))
        for left, right in zip(hits[::2], hits[1::2]):
            yield (left, lo, right, hi) if axis == 0 else (lo, left, hi, right)


@dataclass(frozen=True)
class Region:
    polygon: tuple
    pieces: tuple
    sides: tuple
    area: int
    width: int

    @classmethod
    def parse(cls, vertices):
        require(type(vertices) is list and len(vertices) >= 4, "polygon")
        if len(vertices) > 256:
            raise Unsupported("ring_vertex_budget")
        ring = tuple(point(p) for p in vertices)
        require(simple(ring), "polygon")
        signed = twice_area(ring)
        sides = []
        for i, (a, b) in enumerate(edges(ring)):
            require((a[0] == b[0]) != (a[1] == b[1]), "orthogonal")
            k = int(a[0] == b[0])
            require(ring[i-1][1-k] != a[1-k], "redundant_vertex")
            wall = k, a[1-k], min(a[k], b[k]), max(a[k], b[k])
            # For a CCW ring the interior lies to the left of the directed edge.
            sign = 1 if (b[k] - a[k]) * signed > 0 else -1
            sides.append((wall, sign if k else -sign))
        pieces = tuple(slices(ring, 0))
        area = sum((r-x)*(t-y) for x, y, r, t in pieces)
        require(2 * area == abs(signed), "polygon_area")
        width = min(min(r-x for x, y, r, t in pieces),
                    min(t-y for x, y, r, t in slices(ring, 1)))
        return cls(ring, pieces, tuple(sides), area, width)

    def interfaces(self, other):
        for (k, c, a, b), sign in self.sides:
            for (axis, value, lo, hi), outward in other.sides:
                if k == axis and c == value and sign != outward and max(a, lo) < min(b, hi):
                    yield k, c, max(a, lo), min(b, hi)

    def perimeter(self):
        return sum(b-a for (_, _, a, b), _ in self.sides)


def outdoor_record(problem, key, polygon):
    i, j = key
    spec = problem.outdoor[i]
    return dict(requirement=i, instance=j, kind=spec["kind"], uses=list(spec["uses"]),
                sources=list(spec["sources"]), polygon=polygon)


def outdoor_regions(problem, geometry):
    rows = records(geometry, "outdoor", empty=True)
    require(len(rows) == sum(s["count"] for s in problem.outdoor), "outdoor_count")
    areas = {}
    for row in rows:
        i, j = row.get("requirement"), row.get("instance")
        require(type(i) is int and type(j) is int and 0 <= i < len(problem.outdoor)
                and 0 <= j < problem.outdoor[i]["count"] and (i, j) not in areas, "outdoor_identity")
        expected = outdoor_record(problem, (i, j), row.get("polygon"))
        require(expected["kind"] in ("courtyard", "rear_yard", "landscape")
                and digest(row) == digest(expected), "outdoor_purpose")
        area = Region.parse(row["polygon"])
        require(contains(problem.redline, area.polygon), "outdoor_boundary")
        areas[i, j] = area
    return areas


def partition(problem, geometry):
    """Recompute the floor union and account for every enclosed component exactly once."""
    rows = keyed(geometry, "rooms")
    require(rows.keys() == problem.rooms.keys(), "room_set")
    rooms = {}
    for rid, row in rows.items():
        require(row.keys() == {"id", "polygon"}, "room_geometry")
        area = Region.parse(row["polygon"])
        target = problem.rooms[rid]
        require(target.minimum <= area.area <= target.maximum, "area_bounds")
        require(area.width >= target.min_side, "min_side")
        require(contains(problem.buildable, area.polygon), "site_boundary")
        rooms[rid] = area

    outside = outdoor_regions(problem, geometry)
    all_regions = [*rooms.values(), *outside.values()]
    for a, b in combinations(all_regions, 2):
        require(not any(overlap(p, q) for p in a.pieces for q in b.pieces), "no_overlap")

    occupied = [p for room in rooms.values() for p in room.pieces]
    courts = 0
    measured = []
    for (i, j), region in outside.items():
        spec = problem.outdoor[i]
        walls = {r: [b-a for _, _, a, b in region.interfaces(room)] for r, room in rooms.items()}
        faces = {r: sum(spans) for r, spans in walls.items()}
        if spec["kind"] == "courtyard":
            require(sum(faces.values()) == region.perimeter(), "courtyard_enclosure")
            occupied.extend(region.pieces)
            courts += region.area
        measured.append(dict(requirement=i, instance=j, kind=spec["kind"], area_m2=region.area/1e6,
                             longest_face_mm={r: max(spans) for r, spans in walls.items() if spans},
                             faces_m={r: n/1000 for r, n in faces.items() if n}))
    # Exterior functions never seal a leak. Only fully surrounded, distinct courts may fill holes.
    xs, ys = ({p[k] for region in all_regions for p in region.polygon} for k in (0, 1))
    if len(xs) * len(ys) > 1_000_000:
        raise Unsupported("partition_budget")
    require(not has_void(occupied), "unassigned_void")
    indoor = sum(room.area for room in rooms.values())
    comparisons = []
    for ref in problem.outdoor_references:
        actual = sum(row["area_m2"] for row in measured if row["kind"] in ref["kinds"])
        comparisons.append(dict(reference=ref, measured_m2=actual, delta_m2=actual-ref["area_m2"]))
    areas = dict(indoor_union_m2=indoor/1e6, courtyard_m2=courts/1e6,
                 enclosed_outline_m2=(indoor+courts)/1e6, outdoor=measured, references=comparisons,
                 gross_area_m2=None, gross_targets=list(problem.gross_targets))
    return rooms, areas
