"""Fit furniture in local coordinates relative to the actual main door face."""

from itertools import combinations

from shapely import box

from .doors import COUNTERS, coordinates


def furnish(room, host):
    key, typ = room["id"], room["kind"]
    point = coordinates(host, key)
    b = host["inset"]
    x, y, u, v = room["clear"]
    width = host["length"] - 2 * b
    depth = u - x if host["normal"][0] else v - y
    fixtures = []
    issues = []

    def rect(i, j, w, h):
        a, c = point(i + b, j + b)
        d, e = point(i + b + w, j + b + h)
        return [min(a, d), min(c, e), max(a, d), max(c, e)]

    def place(kind, i, j, w, h):
        fixtures.append({"room_id": key, "kind": kind, "box": rect(i, j, w, h)})

    if room.get("through"):
        if width < 3.2:
            issues.append("through hall width " + key)
        for j in range(max(0, int((depth - 3.0) / 0.68))):
            place("seat", width * 0.5 - 0.275, 1.5 + 0.68 * j, 0.55, 0.55)
        reserve = rect(width * 0.5 - 0.75, 0, 1.5, 1.35)
    elif typ == "hall":
        for j in range(int((depth - 0.6) / 0.63)):
            for i in (0.12, width - 0.67):
                place("seat", i, 0.3 + j * 0.63, 0.55, 0.55)
        if width > 5:
            for j in range(int((width - 2.6) / 0.63)):
                place("seat", 1.3 + 0.63 * j, depth - 0.7, 0.55, 0.55)
        if len(fixtures) < room.get("minimum_seats", 0):
            issues.append("seat minimum " + key)
        reserve = rect(width / 2 - 0.75, 0, 1.5, depth - 0.9)
    else:
        # Door side kept free, including the patient approach beyond the sweep.
        reserve = rect(0.2, 0, 1.2, max(1.4, depth - 0.92))
        if typ == "consultation":
            place("desk", width - 1.32, depth - 1.43, 1.22, 0.64)
            place("chair", width - 1.0, depth - 0.67, 0.5, 0.5)
            place("chair", width - 1.0, depth - 2.08, 0.5, 0.5)
            place("cabinet", 0.08, depth - 0.62, 1.0, 0.54)
        elif typ == "toilet":
            place("fixture", width - 0.85, depth - 0.93, 0.72, 0.85)
            place("basin", 0.1, depth - 0.62, 0.6, 0.5)
        elif typ in ("examination", "treatment", "imaging", "laboratory"):
            place("equipment", width - 1.03, depth - 2.2, 0.9, 2.05)
            place("cabinet", 0.1, depth - 0.66, 1.1, 0.58)
        elif typ in COUNTERS:
            place("counter", width - 1.23, 0.15, 1.1, 0.55)
            place("chair", width - 1.0, 0.87, 0.5, 0.5)
        elif typ == "office":
            place("desk", width - 1.53, depth - 0.78, 1.4, 0.68)
            place("chair", width - 0.9, depth - 1.48, 0.5, 0.5)
        else:
            place("cabinet", 0.12, depth - 0.76, min(width - 0.24, 2.25), 0.65)

    actual = [box(*f["box"]) for f in fixtures]
    if any(not box(x, y, u, v).buffer(1e-6).covers(g) for g in actual):
        issues.append("fixture outside " + key)
    if any((a & b).area > 1e-6 for a, b in combinations(actual + [box(*reserve)], 2)):
        issues.append("fixture clearance " + key)
    room["seats"] = sum(f["kind"] == "seat" for f in fixtures)
    room["approach"] = reserve
    return fixtures, issues
