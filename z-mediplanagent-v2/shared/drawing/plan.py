"""Project verified metre geometry onto paper. All SVG lengths are millimetres."""
from collections import defaultdict
from itertools import pairwise
from xml.etree.ElementTree import SubElement

from core.data import require
from shared.spatial.geometry import at, walls
from shared.spatial.inputs import mm, point

INK = "#152e40"
MUTED = "#435f70"
TEAL = "#00776d"
AMBER = "#95360d"
COLORS = {"door": TEAL, "controlled_door": "#863d89", "window": "#235ba1", "entrance": AMBER}


def num(value):
    return f"{value:.5f}".rstrip("0").rstrip(".") or "0"


def label(parent, x, y, value, size=3.2, color=INK, anchor="start", bold=False):
    require(isinstance(value, str) and value.strip() and value.isprintable(), "invalid_label")
    text = SubElement(parent, "text", x=num(x), y=num(y), fill=color,
                      **{"text-anchor": anchor, "font-size": num(size),
                         "font-weight": "bold" if bold else "normal"})
    text.text = value
    return text


def line(parent, a, b, weight=.25, color=MUTED):
    return SubElement(parent, "line", x1=num(a[0]), y1=num(a[1]), x2=num(b[0]), y2=num(b[1]),
                      stroke=color, **{"stroke-width": num(weight)})


def rect(parent, x, y, w, h, color):
    return SubElement(parent, "rect", x=num(x), y=num(y), width=num(w), height=num(h), fill=color)


def segments(boxes, cuts):
    """Split collinear boundaries at every junction. Draw shared portions just once."""
    axes = defaultdict(list)
    for box in boxes.values():
        for k, c, lo, hi in walls(box):
            axes[k, c].append((lo, hi, 1))
    for item in cuts:
        a, b = map(point, item["segment"])
        k = int(a[0] == b[0])
        axes[k, a[1 - k]].append((a[k], b[k], 0))
    for (k, c), spans in sorted(axes.items()):
        points = sorted({v for lo, hi, _ in spans for v in (lo, hi)})
        for start, end in pairwise(points):
            layers = [n for lo, hi, n in spans if lo <= start and end <= hi]
            if layers and all(layers):
                yield at((k, c), start), at((k, c), end), len(layers)


def symbol(parent, kind, a, b, inward=1):
    x, y = a
    horizontal = y == b[1]
    length = abs(b[0] - x) + abs(b[1] - y)
    sign = 1 if sum(b) > sum(a) else -1

    def pos(t, offset=0):
        if horizontal:
            return x + t * sign, y + offset
        return x + offset, y + t * sign

    color = COLORS[kind]
    mid = length / 2
    r = min(1.35, length * .24)
    for t in (0, length):
        line(parent, pos(t, -.8), pos(t, .8), .38, INK)
    if kind == "window":
        for d in (-.46, .46):
            line(parent, pos(0, d), pos(length, d), .43, color)
    else:
        line(parent, a, b, .32, color).set("stroke-dasharray", "1.1 0.65")
        if kind == "controlled_door":
            points = [pos(mid - r), pos(mid, r), pos(mid + r), pos(mid, -r)]
        elif kind == "entrance":
            points = [pos(mid - r), pos(mid + r), pos(mid, inward * r * 1.6)]
        else:
            return
        SubElement(parent, "polygon", fill=color,
                   points=" ".join(f"{num(x)},{num(y)}" for x, y in points))


def draw_plan(root, geometry, boxes, names, numbers, scale, left, top):
    x0, y0 = min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values())
    x1, y1 = max(b[2] for b in boxes.values()), max(b[3] for b in boxes.values())

    def paper(x, y):
        return left + (x - x0) / scale, top + (y1 - y) / scale

    plan = SubElement(root, "g", id="plan")
    grid = geometry["column_grid"]
    size = mm(grid["column_size"]) / scale
    rooms = SubElement(plan, "g", id="rooms")
    for key, (x, y, u, v) in boxes.items():
        px, py = paper(x, v)
        w, h = (u - x) / scale, (v - y) / scale
        group = SubElement(rooms, "g", **{"data-room": key})
        SubElement(group, "title").text = key + " · " + names[key]
        rect(group, px, py, w, h, "#f3f8f8")
        # Keep all text strictly inside its own room and clear of the wall fixtures.
        margin = max(size / 2, 2.25) + 1
        width, height = w - 2 * margin, h - 2 * margin
        number = numbers[key]
        require(width >= len(number) * 3.6 and height >= 5, "room_label_too_small")
        area = f"{(u - x) * (v - y) / 1e6:.2f} m²"
        lines = [number]
        if height >= 11 and width >= len(names[key]) * 3.6:
            lines.append(names[key])
        if height >= 17 and width >= len(area) * 3.6:
            lines.append(area)
        for i, value in enumerate(lines):
            baseline = py + h / 2 + 1.1 + (i - (len(lines) - 1) / 2) * 5.5
            label(group, px + w / 2, baseline, value, 3.2,
                  TEAL if not i else INK, "middle", not i)

    boundaries = SubElement(plan, "g", id="walls")
    openings, entrances = geometry["openings"], geometry["entrances"]
    for a, b, count in segments(boxes, openings + entrances):
        line(boundaries, paper(*a), paper(*b), .73 if count == 1 else .47, INK)
    columns = SubElement(plan, "g", id="columns")
    for index, post in enumerate(grid["columns"]):
        x, y = paper(*point(post))
        rect(columns, x - size / 2, y - size / 2, size, size, INK).set("data-column", str(index))

    for row in openings + entrances:
        kind = row.get("kind", "entrance")
        group = SubElement(plan, "g", **{"data-opening": kind})
        a, b = map(point, row["segment"])
        inward = 1
        if kind == "entrance":
            box = boxes[row["room"]]
            inward = (1 if a[0] == box[0] else -1) if a[0] == b[0] else (
                -1 if a[1] == box[1] else 1)
            group.set("data-entry", row["id"])
            title = f'{row["id"]} · {row["role"]} → {row["room"]}'
        else:
            title = f'{row["a"]} / {row["b"]} · {kind}'
        SubElement(group, "title").text = title + " · " + ", ".join(row["actors"])
        symbol(group, kind, paper(*a), paper(*b), inward)

    right, bottom = paper(x1, y0)
    # Overall dimensions refer to room boundaries, excluding column projections.
    dim_y, dim_x = bottom + size / 2 + 5, left - size / 2 - 5
    line(plan, (left, dim_y), (right, dim_y))
    line(plan, (dim_x, top), (dim_x, bottom))
    for x in (left, right):
        line(plan, (x, dim_y - 1.6), (x, dim_y + 1.6))
    for y in (top, bottom):
        line(plan, (dim_x - 1.6, y), (dim_x + 1.6, y))
    label(plan, (left + right) / 2, dim_y + 5, f"{x1 - x0} mm", anchor="middle")
    x, y = dim_x - 3, (top + bottom) / 2
    label(plan, x, y, f"{y1 - y0} mm", anchor="middle").set("transform", f"rotate(-90 {x} {y})")
