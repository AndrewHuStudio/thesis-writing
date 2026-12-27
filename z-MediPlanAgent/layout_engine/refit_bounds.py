"""Conditional movement limits at a reserved exterior face, in decimetres."""
from math import ceil
from shapely import Polygon, box

from .floor_concept import owner
from .openings import common
from .traffic import OPENINGS


def _backing(g, fixed, unit, face, extents):
    """Only claim support from equalities that edge_refit actually enforces."""
    support = {}
    group = owner(g, unit)
    a = fixed[unit]
    j = face % 2
    for other, r in extents.items():
        if group == other or a[face] != extents[group][face]:
            continue
        wall = common(extents[group], r)
        if wall and wall[:2] == (j, a[face]):
            support[other] = []
    for rel in g["relations"]:
        if rel["type"] not in OPENINGS or rel["type"] == "interface" or rel["level"] != "must":
            continue
        if unit not in (rel["a"], rel["b"]):
            continue
        peer = rel["b"] if unit == rel["a"] else rel["a"]
        wall = common(a, fixed[peer])
        if wall and wall[:2] == (j, a[face]) and owner(g, peer) != group:
            support.setdefault(owner(g, peer), []).append(rel["id"])
    return support


def boundary_move(g, sizes, base, gaps, observation, radius):
    """One local alternative. Keep the protected carrier, move the facing wall.

    Calculate a necessary interval with the incident groups frozen. A feasible
    interval alone says nothing about area, contacts or a complete layout.
    """
    if not observation.get("protected_gap_m2"):
        return None
    fixed = {k: [round(10*x) for x in r] for k, r in base["boxes"].items()}
    members = {}
    for k, r in fixed.items():
        members.setdefault(owner(g, k), []).append(r)
    extents = {u: [(min if i < 2 else max)(r[i] for r in rs) for i in range(4)]
               for u, rs in members.items()}
    incident = {owner(g, k) for gap in gaps for k in gap["spaces"]}
    choices = []
    for index, (gap, part) in enumerate(zip(gaps, observation["pockets"], strict=True)):
        if gap["bounds"] != part["bounds"]:
            raise ValueError("refit gap does not match measured pose")
        if not part["protected_m2"] or not part["residual_m2"]:
            continue
        region = Polygon(gap["outline"], gap["holes"])
        for use in observation["outdoor"]:
            carrier, face = use["node"], use["side"]
            if not use["clear"] or carrier not in gap["spaces"]:
                continue
            j = face % 2
            k = 1 - j
            strip = [round(x * 10) for x in use["extent_m"]]
            depth = strip[j+2] - strip[j]
            for other in gap["spaces"]:
                if owner(g, other) == owner(g, carrier):
                    continue
                low, high = (other, carrier) if face < 2 else (carrier, other)
                a, b = fixed[low], fixed[high]
                distance = b[j] - a[j+2]
                left, right = max(a[k], b[k]), min(a[k+2], b[k+2])
                if not 0 < distance - depth <= radius or right <= left:
                    continue
                rect = [a[j+2], left, b[j], right] if j == 0 else [left, a[j+2], right, b[j]]
                area = box(*(x / 10 for x in rect))
                if area.difference(region).area > 1e-6:
                    continue
                # Do not push a wall into an overlapping reservation from another carrier.
                available = sum(Polygon(v["outline"], v["holes"]).intersection(area).area
                                for v in part["residual"])
                if available + 1e-6 < (right - left) * (distance - depth) / 100:
                    continue
                anchors = {}
                upper = distance
                for name, rear in ((low, j), (high, j+2)):
                    spans = _backing(g, fixed, name, rear, extents)
                    anchors[name] = spans
                    minimum = ceil(sizes[name]["short"] * 10 - 1e-7) + 2
                    free = fixed[name][j+2] - fixed[name][j] - minimum
                    upper += min(radius, free) if set(spans) - incident else radius
                # Preserve both passage widths. Release only the supports of
                # the opposite face for this move, leaving the carrier fixed.
                moving = sorted({owner(g, other), *anchors[other]})
                if owner(g, carrier) in moving:
                    continue
                choices.append(dict(pocket=index, carrier=carrier, opposite=other,
                                    low=low, high=high, axis=j, overlap_dm=right-left,
                                    source=observation["pose"], anchors=anchors,
                                    frozen_supports=sorted((set(anchors[low]) | set(anchors[high])) - incident),
                                    interval_dm=[depth, upper], current_dm=distance, target_dm=depth,
                                    moving=moving, residual_m2=round(available, 4)))
    return max(choices, key=lambda v: v["residual_m2"], default=None)


def align(m, bounds, fixed, move):
    """Only the targeted proposal fixes the opposing face to the reserved edge."""
    a, b, j = move["low"], move["high"], move["axis"]
    k = 1 - j
    m.add(bounds[b][j] - bounds[a][j+2] == move["target_dm"])
    for x, y in ((a, b), (b, a)):
        m.add(bounds[x][k+2] - bounds[y][k] >= move["overlap_dm"])
    r = move["opposite"]
    m.add(bounds[r][j+2] - bounds[r][j] >= fixed[r][j+2] - fixed[r][j])
