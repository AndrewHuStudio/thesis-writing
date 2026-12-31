"""A3 monochrome study sheet from existing rectangular geometry, without a room schedule."""
from itertools import pairwise
from math import ceil
from unicodedata import east_asian_width
from xml.etree.ElementTree import Element, SubElement, tostring

from services.geometry.inputs import mm, point, require
from .plan import label, line, num, rect, segments


BLACK = "#000"
WHITE = "#fff"
SANS = "Arial, PingFang SC, Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif"
SONG = "Songti SC, SimSun, Noto Serif CJK SC, " + SANS


def _text(group, x, y, value, size, *, vertical=False, anchor="middle", song=False):
    """Centre by the approximate optical midline, including for rotated dimensions."""
    item = label(group, x, y + .34 * size, value, size, BLACK, anchor)
    if song:
        item.set("font-family", SONG)
    if vertical:
        item.set("transform", f"rotate(-90 {num(x)} {num(y)})")
    return item


def _width(text):
    return sum(1 if east_asian_width(c) in "WF" else .65 for c in text)


def _spread(positions, widths, gap):
    """Keep order and pool adjacent overlapping labels around their mean offset."""
    # Subtract required spacings, then fit nondecreasing offsets by pooling neighbours.
    offsets = [0]
    for a, b in pairwise(widths):
        offsets.append(offsets[-1] + gap + (a + b) / 2)
    pools = []
    for p, offset in zip(positions, offsets):
        centre, count = p - offset, 1
        while pools and pools[-1][0] > centre:
            prev, n = pools.pop()
            centre = (centre * count + prev * n) / (count + n)
            count += n
        pools.append((centre, count))
    shifts = (v for v, count in pools for _ in range(count))
    return [x + d for x, d in zip(shifts, offsets)]


def _axis_name(index):
    letters = "ABCDEFGHJKLMNPQRSTUVWXY"
    result = ""
    while index:
        index, remainder = divmod(index - 1, len(letters))
        result = letters[remainder] + result
    return result


def _grid(root, axis, ticks, positions, limits):
    """All coordinates are on paper. Offset only the labels, never the measured ticks."""
    g = SubElement(root, "g", id="grid-" + axis)
    vertical = axis == "y"
    names = [(_axis_name(i) if vertical else str(i)) for i in range(1, len(ticks) + 1)]
    if vertical:
        ticks, positions, names = ticks[::-1], positions[::-1], names[::-1]
    bubbles = _spread(positions, [7.2] * len(ticks), .9)
    spans = [str(abs(b - a)) for a, b in pairwise(ticks)]
    mids = [(a + b) / 2 for a, b in pairwise(positions)]
    widths = [_width(s) * 2.7 for s in spans]
    labels = _spread(mids, widths, 1.1)

    def coord(x, y):
        return (y, x) if vertical else (x, y)

    def rule(a, b, weight=.16):
        return line(g, coord(*a), coord(*b), weight, BLACK)

    for x in positions:
        rule((x, limits[0]), (x, limits[1]), .095).set("stroke-dasharray", "7 1.4 .7 1.4")
    for edge, sign in zip(limits, (-1, 1)):
        rail, total, end = [edge + sign * d for d in (13, 21, 33)]
        left, right = positions[0], positions[-1]
        for y in (rail, total):
            rule((left - 1.5, y), (right + 1.5, y), .2)
        for x, bx, name in zip(positions, bubbles, names):
            rule((x, edge), (x, total + sign * 5), .13)
            rule((x, total + sign * 5), (bx, end), .13)
            for y in ((rail, total) if x in (left, right) else (rail,)):
                rule((x - .78, y + .78), (x + .78, y - .78), .36)
            cx, cy = coord(bx, end)
            SubElement(g, "circle", cx=num(cx), cy=num(cy), r="3.6", fill=WHITE,
                       stroke=BLACK, **{"stroke-width": ".2"})
            _text(g, cx, cy, name, 3.2)
        for y, centres, values in ((rail, labels, spans),
                                    (total, [(left + right) / 2], [str(abs(ticks[-1] - ticks[0]))])):
            for x, value in zip(centres, values):
                cy = y + 2.7 * sign
                w = _width(value) * 2.7 + .55
                px, py = coord(x - w / 2, cy - 1.65)
                rect(g, px, py, *coord(w, 3.3), WHITE)
                _text(g, *coord(x, cy), value, 2.7, vertical=vertical)


def _wrap(name, width):
    """Balance stacked names and keep parenthesized qualifications together when possible."""
    pieces = []
    while _width(name) > width and len(name) > 1:
        n = ceil(_width(name) / width)
        target = _width(name) / n
        split = min(range(1, len(name)), key=lambda i: abs(_width(name[:i]) - target))
        bracket = name.find("（")
        if bracket > 0 and max(_width(name[:bracket]), _width(name[bracket:])) <= width:
            split = bracket
        if name[split - 1] == "（" and split > 1:
            split -= 1
        pieces.append(name[:split])
        name = name[split:]
    return [*pieces, name]


def _room(root, rid, name, box, paper):
    """Stack the original ID under the unabridged room name on a clear patch of grid."""
    x, y, u, v = box
    left, top = paper(x, v)
    right, bottom = paper(u, y)
    w, h = right - left - 3.5, bottom - top - 3.5
    require(w > 0 and h > 0, "room_label_too_small")
    prefer_single = _width(name) * 3 <= w
    for size in (3.5, 3.25, 3, 2.8, 2.6, 2.4, 2.2, 2):
        if prefer_single and _width(name) * size > w:
            continue
        small = min(2.65, size)
        words = _wrap(name, w / size)
        height = len(words) * size * 1.22 + small + .9
        width = max(max(map(_width, words)) * size, _width(rid) * small)
        if height <= h and width <= w:
            break
    else:
        raise ValueError("room_label_too_small")
    group = SubElement(root, "g", **{"data-room": rid})
    cx, cy = (left + right) / 2, (top + bottom) / 2
    rect(group, cx - width / 2 - .5, cy - height / 2, width + 1, height, WHITE)
    start = cy - height / 2
    for i, word in enumerate(words):
        _text(group, cx, start + (i + .5) * size * 1.22, word, size, song=True)
    _text(group, cx, cy + height / 2 - small / 2, rid, small)


def _opening(parent, item, boxes, paper):
    kind = item.get("kind", "entrance")
    group = SubElement(parent, "g", **{"data-opening": kind})
    a, b = map(point, item["segment"])
    x, y = paper(*a)
    u, v = paper(*b)
    dx, dy = u - x, v - y
    horizontal = a[1] == b[1]

    def pos(t, offset=0):
        if horizontal:
            return x + t * dx, y + offset
        return x + offset, y + t * dy

    # Cap the two cut faces. Do not assign an unknown hinge or swing direction.
    line(group, pos(0), pos(1), .55, WHITE)
    half = .95 if kind == "entrance" else .73
    for t in (0, 1):
        line(group, pos(t, -half), pos(t, half), .33, BLACK)
    if kind == "window":
        for d in (-.37, 0, .37):
            line(group, pos(0, d), pos(1, d), .16, BLACK)
    elif kind == "controlled_door":
        line(group, pos(0), pos(1), .22, BLACK).set("stroke-dasharray", "1.1 .75")
    elif kind == "entrance":
        group.set("data-entry", item["id"])
        box = boxes[item["room"]]
        # Model y increases northward, paper y increases downward.
        if horizontal:
            outward = 1 if a[1] == box[1] else -1
        else:
            outward = -1 if a[0] == box[0] else 1
        arrow = [pos(.5, outward * .65), pos(.28, outward * 4.7), pos(.72, outward * 4.7)]
        SubElement(group, "polygon", fill=BLACK,
                   points=" ".join(f"{num(i)},{num(j)}" for i, j in arrow))
        line(group, pos(.5, outward * 4), pos(.5, outward * 8), .44, BLACK)
        size = min(2.7, (abs(dx) + abs(dy)) / _width(item["id"]))
        _text(group, *pos(.5, outward * 10.2), item["id"], size, vertical=not horizontal)
    else:
        require(kind == "door", "opening_kind")


def _walls(root, geometry, boxes, paper):
    walls = SubElement(root, "g", id="walls")
    cuts = geometry["openings"] + geometry["entrances"]
    # A broad ink stroke and a white core give a double line centred on each boundary.
    # The gap is graphic, not a wall thickness from the solver.
    for a, b, count in segments(boxes, cuts):
        p, q = paper(*a), paper(*b)
        border, core = (1.9, 1.06) if count == 1 else (1.46, .82)
        line(walls, p, q, border, BLACK)
        line(walls, p, q, core, WHITE)
    openings = SubElement(root, "g", id="openings")
    for item in cuts:
        _opening(openings, item, boxes, paper)


def _caption(root, caption, note, scale):
    group = SubElement(root, "g", id="caption")
    right = 406
    title_size = min(5.2, 345 / _width(caption))
    width = max(132, _width(caption) * title_size + 18)
    _text(group, right - 18, 268.2, caption, title_size, song=True, anchor="end")
    _text(group, right, 268.8, f"1:{num(scale)}", 3.5, anchor="end")
    for y, weight in ((272, .5), (273.1, .16)):
        line(group, (right - width, y), (right, y), weight, BLACK)
    if note:
        _text(group, right, 277.5, note, 2.8, anchor="end")
    _text(group, right, 282, "尺寸按轴线计（mm）  墙厚示意  门仅示洞口，开向待核  虚线为受控门，三线为服务窗", 2.8, anchor="end")


def render_plan(brief, geometry, *, caption, note="", scale=100) -> bytes:
    """Return a fixed-scale UTF-8 SVG. Callers identify the design stage in the caption."""
    require("representation" not in geometry, "unsupported_drawing_geometry")
    require(geometry.get("units", "m") == "m" and scale > 0, "drawing_units")
    require(caption and caption.strip(), "invalid_label")
    boxes = {r["id"]: tuple(map(mm, r["bounds"])) for r in geometry["rooms"]}
    names = {r["id"]: r["name"] for r in brief["rooms"]}
    require(boxes and boxes.keys() <= names.keys(), "room_set")
    grid = geometry["column_grid"]
    xs, ys = (list(map(mm, grid[k])) for k in ("x", "y"))
    size = mm(grid["column_size"]) / scale
    width, height = (xs[-1] - xs[0]) / scale, (ys[-1] - ys[0]) / scale
    require(0 < width <= 322 and 0 < height <= 178, "exceeds_readable_sheet")
    left, top = 210 - width / 2, 136 - height / 2

    def paper(x, y):
        return left + (x - xs[0]) / scale, top + (ys[-1] - y) / scale

    root = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                   viewBox="0 0 420 297", **{"font-family": SANS, "data-scale": num(scale)})
    SubElement(root, "title").text = caption
    rect(root, 0, 0, 420, 297, WHITE)
    _grid(root, "x", xs, [paper(x, 0)[0] for x in xs], (top, top + height))
    _grid(root, "y", ys, [paper(0, y)[1] for y in ys], (left, left + width))
    rooms = SubElement(root, "g", id="rooms")
    for rid, box in boxes.items():
        _room(rooms, rid, names[rid], box, paper)
    _walls(root, geometry, boxes, paper)
    columns = SubElement(root, "g", id="columns")
    for i, post in enumerate(grid["columns"]):
        x, y = paper(*point(post))
        rect(columns, x - size / 2, y - size / 2, size, size, BLACK).set("data-column", str(i))
    _caption(root, caption, note, scale)
    return tostring(root, encoding="utf-8", xml_declaration=True)
