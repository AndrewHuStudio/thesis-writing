"""Door frames use the oriented face of the host, including after mirroring."""

from math import cos, pi, sin

from shapely import LineString, Polygon, STRtree, box
from shapely.geometry import shape

STAFF = {
    "office",
    "storage",
    "sterile_supply",
    "waste_handling",
    "staff_support",
    "pharmacy",
    "pharmacy_counter",
    "registration",
    "equipment_room",
    "building_services",
}
COUNTERS = {"registration", "pharmacy_counter"}


def coordinates(w, room_id):
    x, y = w["axis"][0]
    dx, dy = w["normal"]
    if room_id != w["spaces"][0]:
        dx, dy = -dx, -dy

    def point(s, n):
        return [round(x + abs(dy) * s + dx * n, 8), round(y + abs(dx) * s + dy * n, 8)]

    return point


def opening(w, spaces, kind, offset, width, role, key, reverse=False):
    if offset < 0.18 or offset + width > w["length"] - 0.18 + 1e-6:
        raise ValueError("Insufficient jamb " + w["id"])
    pt = coordinates(w, spaces[0])
    face = w["inset"]
    back = face - w["thickness"]
    a, b = offset, offset + width
    segment = [pt(a, 0), pt(b, 0)]
    frame = (
        []
        if kind == "open"
        else [
            [pt(s, face), pt(s + r, face), pt(s + r, back), pt(s, back)] for s, r in ((a, 0.05), (b, -0.05))
        ]
    )
    leaves = []
    sliders = []
    w0 = width - 0.1
    clear = w0
    if kind in ("single", "double", "unequal"):
        lengths = {"single": [w0], "double": [w0 / 2, w0 / 2], "unequal": [w0 * 0.67, w0 * 0.33]}[kind]
        for i, r in enumerate(lengths):
            right = bool(i) ^ reverse
            x = b - 0.05 if right else a + 0.05
            step = -1 if right else 1
            # The swing starts just beyond the finished face.
            hinge = pt(x, face)
            arc = [pt(x + step * r * cos(pi * j / 72), face + r * sin(pi * j / 72)) for j in range(37)]
            u, v = (arc[0][k] - hinge[k] for k in (0, 1))
            s, t = (arc[-1][k] - hinge[k] for k in (0, 1))
            direction = 1 if u * t - v * s > 0 else -1
            leaves.append(
                {
                    "hinge": hinge,
                    "tip": arc[-1],
                    "radius": r,
                    "angle": 90 * direction,
                    "arc": arc,
                    "sweep": [hinge, *arc],
                }
            )
        clear -= 0.04 * len(lengths)
    elif kind in ("sliding", "automatic"):
        for sign in (-1, 1) if kind == "automatic" else ((-1,) if reverse else (1,)):
            l = w0 / (2 if kind == "automatic" else 1)
            jamb = b if sign > 0 else a
            end = jamb + sign * l
            if not 0.09 <= end <= w["length"] - 0.09:
                raise ValueError("No track return " + w["id"])
            sliders.append(
                {
                    "panel": [pt(jamb, face + 0.06), pt(end, face + 0.06)],
                    "travel": [pt(jamb - sign * l, face + 0.06), pt(end, face + 0.06)],
                }
            )
    elif kind == "window":
        clear = 0
    elif kind == "open":
        clear = width
    else:
        raise ValueError(kind)
    return {
        "id": key,
        "wall_id": w["id"],
        "spaces": spaces,
        "kind": kind,
        "role": role,
        "segment": segment,
        "frame": frame,
        "leaves": leaves,
        "sliders": sliders,
        "width": round(width, 6),
        "clear_width": round(clear, 6),
        "offset": offset,
        "reverse": reverse,
    }


def room_doors(room, wall, change=None):
    role = "staff" if room["kind"] in STAFF else "all"
    kind = room["kind"]
    span = wall["length"]
    spaces = [room["id"], next(k for k in wall["spaces"] if k != room["id"])]
    key = "D-" + room["id"]
    typ, width = "single", 1.2
    if kind == "hall":
        typ, width = "open", min(3.6, span - 0.6)
    elif kind in ("examination", "imaging", "laboratory", "treatment"):
        typ, width = ("unequal", 1.7) if span >= 2.35 else ("double", 1.5)
    elif kind in ("storage", "sterile_supply", "waste_handling"):
        typ, width = "double", 1.5
    elif kind == "toilet" and span >= 2.65:
        typ, width = "sliding", 1.2
    if change == "sliding":
        typ = "sliding"
    if change == "widen":
        width += 0.1
    offset = (span - width) / 2 if typ == "open" else 0.32
    result = [opening(wall, spaces, typ, offset, width, role, key, change == "reverse")]
    if kind in COUNTERS:
        size = min(1.5, span - 2.12)
        if size < 0.8:
            raise ValueError("Counter needs a separate staff entrance and window " + key)
        gap = span - 0.25 - size - offset - width
        if gap < 0.3:
            # Preserve the service slot. Only slide the jamb within its available pier.
            offset = round(span - 0.25 - size - 0.31 - width, 7)
            result[0] = opening(wall, spaces, typ, offset, width, role, key, change == "reverse")
        result.append(opening(wall, spaces, "window", span - 0.25 - size, size, "patient", "S-" + room["id"]))
    return result


def conflicts(doors, solid, furniture):
    barriers = [shape(solid), *(box(*f["box"]) for f in furniture)]
    names = ["wall", *(f["room_id"] + "/" + f["kind"] for f in furniture)]
    sweeps = []
    owners = []
    issues = []
    for d in doors:
        if d["kind"] != "window" and d["clear_width"] < 0.9:
            issues.append("clear width " + d["id"])
        for leaf in d["leaves"]:
            sweeps.append(Polygon(leaf["sweep"]))
            owners.append(d["id"])
        for slider in d["sliders"]:
            sweeps.append(LineString(slider["travel"]).buffer(0.025, cap_style="flat"))
            owners.append(d["id"])
    targets = [*sweeps, *barriers]
    owners.extend(names)
    tree = STRtree(targets)
    for i, g in enumerate(sweeps):
        for j in tree.query(g):
            if j <= i or owners[i] == owners[j]:
                continue
            if g.intersection(targets[j]).area > 1e-6:
                issues.append("collision " + owners[i] + " / " + owners[j])
    openings = [LineString(d["segment"]) for d in doors]
    tree = STRtree(openings)
    for i, line in enumerate(openings):
        for j in tree.query(line.buffer(0.3)):
            if j > i and line.distance(openings[j]) < 0.3 - 1e-6:
                issues.append("door spacing " + doors[i]["id"] + " / " + doors[j]["id"])
    return issues
