"""Testable equipment footprints with an individual unobstructed use point."""

from math import floor

from .compose import DESK


def fit(room, wall, door):
    key, kind = room["id"], room["kind"]
    x, y, u, v = room["clear"]
    normal = wall["normal"]
    axis = int(bool(normal[0]))
    sign = normal[1 - axis] * (1 if wall["spaces"][0] == key else -1)
    w, h = (v - y, u - x) if axis else (u - x, v - y)
    pos = sum(p[axis] for p in door["segment"]) / 2 - (y if axis else x)
    flip = pos > w / 2 and kind not in {"registration", "pharmacy_counter"}
    if flip:
        pos = w - pos

    def local(i, j, a, b):
        start = w - i - a if flip else i
        depth = j if sign == 1 else h - j - b
        if axis:
            return [x + depth, y + start, x + depth + b, y + start + a]
        return [x + start, y + depth, x + start + a, y + depth + b]

    items = []

    def put(what, i, j, a, b):
        items.append({"kind": what, "room_id": key, "box": [round(c, 6) for c in local(i, j, a, b)]})

    room["approach"] = local(max(0.05, pos - 0.46), 0.27, 0.92, 0.92)
    if kind in DESK:
        put("desk", w - 1.12, 0.15, 1.02, 0.63)
        put("chair", w - 0.97, 0.95, 0.49, 0.49)
        put("cabinet", 0.06, h - 0.56, min(1.62, w - 0.12), 0.5)
    elif kind == "consultation":
        put("desk", w - 1.37, h - 1.45, 1.25, 0.62)
        put("chair", w - 0.95, h - 0.7, 0.5, 0.5)
        put("chair", w - 0.95, h - 2.12, 0.5, 0.5)
        if h > 4.55 and w > 3.35:
            put("bed", w - 0.85, 0.15, 0.72, 1.98)
        else:
            put("cabinet", w - 0.52, 0.04, 0.46, 0.78)
    elif kind == "vertical_core":
        what = "lift" if "梯厅" in room["name"] or "电梯" in room["name"] else "stair"
        put(what, 0.18, 1.58, w - 0.36, h - 1.75)
    elif kind in {"imaging", "examination", "treatment", "operating_room", "observation", "laboratory"}:
        iw = 1.85 if kind == "imaging" else 0.9
        put(
            "equipment" if kind not in {"treatment", "observation"} else "bed",
            w - iw - 0.25,
            h - 2.55,
            iw,
            2.15,
        )
        put("console" if kind == "imaging" else "cabinet", 0.08, h - 0.75, min(1.65, w - iw - 0.53), 0.61)
    elif kind in {"registration", "pharmacy_counter"}:
        put("counter", w - 1.21, 0.12, 1.15, 0.57)
        put("chair", w - 1, 0.91, 0.52, 0.52)
    elif kind == "toilet":
        put("fixture", w - 0.84, h - 0.95, 0.74, 0.86)
        put("basin", 0.1, h - 0.63, 0.57, 0.51)
    elif kind in {"office", "staff_support"}:
        put("desk", w - 1.5, h - 0.78, 1.38, 0.67)
        put("chair", w - 0.94, h - 1.39, 0.48, 0.48)
    elif kind == "pharmacy":
        put("counter", w - 1.15, max(1.55, h - 2.84), 0.9, min(2.4, h - 1.70))
        for i in range(max(1, floor((w - 1.4) / 1.9))):
            put("cabinet", 0.2 + i * 1.8, max(1.55, h - 2.35), 0.54, min(2.2, h - 1.70))
    else:
        put("cabinet", 0.1, h - 0.69, min(2.3, w - 0.21), 0.56)
    return items


def commons(r):
    x, y, u, v = r["clear"]
    along = r["axis"]
    length, width = (u - x, v - y) if along == 0 else (v - y, u - x)
    items = []

    def put(kind, d, c, a, b):
        if r["sign"] < 0:
            d = length - d - a
        rect = [x + d, y + c, x + d + a, y + c + b] if along == 0 else [x + c, y + d, x + c + b, y + d + a]
        if kind == "stop":
            r["approach"] = rect
        else:
            items.append({"kind": kind, "room_id": r["id"], "box": rect})

    if r["kind"] == "hall":
        cols = 2 if width >= 4.28 else 1
        lines = floor((length - 3.03) / 0.67)
        for j in range(lines):
            for i in range(cols):
                put("seat", 1.51 + j * 0.67, width / 2 - 0.33 * cols + i * 0.66, 0.57, 0.54)
        r["seats"] = len(items)
        put("stop", 0.35, width / 2 - 0.46, 0.93, 0.92)
    elif r["kind"] == "lobby":
        # A staffed island between the doors and the street. Side aisles remain clear.
        put("information", length * 0.47, width / 2 - 1.08, 0.78, 2.16)
        put("chair", length * 0.47 - 0.76, width / 2 - 0.24, 0.48, 0.48)
        put("kiosk", length * 0.73, width / 2 + 0.85, 0.65, 0.5)
        if width > 9.0:
            put("bench", length * 0.67, width / 2 - 3.35, 0.58, 1.56)
        if width > 15.0:
            for side in (1, -1):
                for i in range(int((width / 2 - 4.0) / 2.15)):
                    offset = width / 2 + side * (4.0 + i * 2.15)
                    put("bench", length * 0.46, offset - 0.86, 0.63, 1.72)
        if width > 17 and length >= 8:
            put("kiosk", length * 0.73, width / 2 + 2.04, 0.65, 0.5)
        put("stop", length * 0.47 + 0.96, width / 2 - 0.45, 0.91, 0.9)
    return items
