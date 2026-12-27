"""Draw an orthogonal/1 trial from its own metric positions, cuts and supports."""

from functools import lru_cache
from math import ceil
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageDraw, ImageFont
from shapely import Point, Polygon, box, get_parts, union_all

INK = "#182E3C"
GATE = "#BE402C"
PAPER = "#FFFFFF"
ROOMS = ("#D7E7F5", "#D0EAE0", "#F6DDD0", "#E4DEF6", "#F4E8C9", "#D5E9F0")
GATES = {"main": "主入口", "staff": "医护", "logistics": "后勤", "waste": "污物"}
COLORS = {"waiting": "#FAD28D", "court": "#D5EAC1"}
CORRIDORS = {"public": "#9EDCD5", "back": "#CDC6E2"}


@lru_cache(None)
def _font(size, bold=False):
    path = "msyhbd.ttc" if bold else "msyh.ttc"
    return ImageFont.truetype(str(Path("C:/Windows/Fonts") / path), size)


def _label(pen, bounds, text, size, bold=False):
    """Fit the complete name within the visible room, using vertical type for slim corridors."""
    x, y, u, v = bounds
    width, height = u - x, v - y
    if min(width, height) <= 9:
        return
    count = len(text)
    layouts = []
    for lines in range(1, min(count, 3) + 1):
        step = ceil(count / lines)
        layouts.append([text[i : i + step] for i in range(0, count, step)])
    if height > width * 1.6:
        layouts.append(list(text))
    candidates = []
    for parts in layouts:
        f = min(size, int(height / (len(parts) * 1.16)))
        if f < 8:
            continue
        length = max(_font(f, bold).getlength(line) for line in parts)
        if length > width:
            f = int(f * width / length)
        if f >= 8:
            candidates.append((f, -len(parts), parts))
    if candidates:
        f, _, parts = max(candidates)
        for i, part in enumerate(parts):
            baseline = (y + v) / 2 + (i - (len(parts) - 1) / 2) * f * 1.16
            pen.text(((x + u) / 2, baseline), part, INK, font=_font(f, bold), anchor="mm")


def _entry(pen, door, shape, xy, scale, available):
    """Put the arrow on the actual exterior side, with no off-site route."""
    x, y = door["point"]
    a, b = xy(x, y)
    axis = door["axis"]
    probe = Point(x + 0.01 * (1 - axis), y + 0.01 * axis)
    outward = -1 if shape.contains(probe) else 1
    dx, dy = (outward, 0) if axis == 0 else (0, -outward)
    color = GATE
    arrow = min(0.85, 0.43 * door["width"]) * scale
    end = (a + dx * arrow, b + dy * arrow)
    pen.polygon(
        [(a, b), *[(end[0] + s * dy * arrow, end[1] - s * dx * arrow) for s in (-0.58, 0.58)]],
        color,
    )
    name = door.get("anchor") or door["b"].lstrip("@")
    name = GATES.get(name, name)
    font = _font(round(scale * 0.68), True)
    w = font.getlength(name) / 2 + 5
    h = font.size * 0.65
    cx = end[0] + dx * (w + 5)
    cy = end[1] + dy * (h + 5)
    label = box(cx - w, cy - h, cx + w, cy + h)
    if available.covers(label):
        pen.text((cx, cy), name, color, font=font, anchor="mm")
        return available.difference(label)
    return available


def draw(plan, graph, output, title, *, focus=None):
    """Write a PNG. Optional focus is [west, south, east, north] in project metres."""
    cells = plan.get("boxes", {})
    if not cells or not plan.get("doors"):
        raise ValueError("A metric plan with its actual cuts is required")
    parts = plan.get("parts") or {key: [key] for key in cells}
    if set(cells) != {k for keys in parts.values() for k in keys}:
        raise ValueError("Incomplete room geometry")
    nodes = graph["nodes"]
    shapes = {key: union_all([box(*cells[k]) for k in keys]) for key, keys in parts.items()}
    footprint = union_all(list(shapes.values()))
    l, b, r, t = focus if focus is not None else footprint.bounds
    if l >= r or b >= t or not footprint.intersection(box(l, b, r, t)).area:
        raise ValueError("Empty view")
    scale = min(80, 4000 / max(r - l + 7, t - b + 7))
    has_entry = any(d["kind"] in ("interface","entry") for d in plan["doors"])
    pad = (3.5 if has_entry else 1.15) * scale if focus is None else 0
    w, h = (round(extent * scale + 2 * pad) for extent in (r - l, t - b))
    body = Image.new("RGB", (w, h), PAPER)
    pen = ImageDraw.Draw(body)

    def xy(x, y):
        return pad + (x - l) * scale, pad + (t - y) * scale

    def rect(bounds):
        left, bottom, right, top = bounds
        return (*xy(left, top), *xy(right, bottom))

    labels = []
    palette = sorted({nodes[k]["group"] for k in parts if nodes[k]["kind"] == "room"})
    for court in plan.get("courts", []):
        polygon = Polygon(court["outline"], court.get("holes", []))
        pen.polygon([xy(*p) for p in polygon.exterior.coords], COLORS["court"])
        for ring in polygon.interiors:
            pen.polygon([xy(*p) for p in ring.coords], PAPER)
        if polygon.equals(polygon.envelope):
            labels.append((rect(polygon.bounds), "庭院", False))
    viewport = box(l, b, r, t)
    for key in shapes:
        node = nodes[key]
        kind, group, name = node["kind"], node["group"], node["name"]
        if kind == "traffic":
            color = CORRIDORS.get(group, "#DEE4EC")
            name = name.split("：")[0].split("（")[0]
        elif kind == "room":
            color = ROOMS[palette.index(group) % len(ROOMS)]
        else:
            color = COLORS[kind]
        for piece in parts[key]:
            pen.rectangle(rect(cells[piece]), color)
        visible = [box(*cells[k]).intersection(viewport) for k in parts[key]]
        largest = max(visible, key=lambda s: s.area)
        if largest.area:
            labels.append((rect(largest.bounds), name, kind == "waiting" or group == "public"))

    for i, axis in enumerate(plan.get("grid", [])):
        for value in axis:
            coord = xy(value, value)[i]
            for start in range(0, h if i == 0 else w, 23):
                line = [(coord, start), (coord, start + 12)]
                pen.line([p if i == 0 else p[::-1] for p in line], "#A6B5BE", width=2)
    wall = max(3, round(0.095 * scale))
    def outline(geometry, width):
        for polygon in get_parts(geometry):
            for ring in [polygon.exterior, *polygon.interiors]:
                pen.line([xy(*p) for p in ring.coords], INK, width=width, joint="curve")

    for shape in shapes.values():
        outline(shape, wall)
    outline(footprint, wall * 2)
    inset = 0.32 * scale
    for (x, y, u, v), label, bold in labels:
        bounds = (x + inset, y + inset, u - inset, v - inset)
        _label(pen, bounds, label, round(scale * (0.84 if bold else 0.76)), bold)

    available = box(0, 0, w, h).difference(union_all([box(*rect(a)) for a in cells.values()]))
    for door in plan["doors"]:
        x, y = xy(*door["point"])
        axis = door["axis"]
        half = door["width"] * scale / 2
        dx, dy = axis * half, (1 - axis) * half
        line = [(x - dx, y - dy), (x + dx, y + dy)]
        kind = door["kind"]
        pen.line(line, PAPER, width=wall * 2 + 2)
        if kind in ("interface", "entry"):
            pen.line(line, GATE, width=wall)
            available = _entry(pen, door, shapes[door["a"]], xy, scale, available)
        elif kind == "window":
            for shift in (-wall / 2, wall / 2):
                ticks = [(a + shift * (1 - axis), d + shift * axis) for a, d in line]
                pen.line(ticks, "#B46912", width=max(2, wall // 2))
        elif kind != "open":
            color = "#007571" if "patient" in door["roles"] else "#7053A6"
            pen.line(line, color, width=wall)
    for x, y in plan.get("columns", []):
        pen.rectangle(rect((x - 0.18, y - 0.18, x + 0.18, y + 0.18)), "#111820")

    header = max(96, round(w * 0.058))
    page = Image.new("RGB", (w, h + header), PAPER)
    page.paste(body, (0, header))
    pen = ImageDraw.Draw(page)
    margin = header * 0.36
    distance = next((n for n in (10, 5, 2, 1) if n * scale <= w * 0.28), 0.5)
    length = distance * scale
    x = w - margin - length
    y = header * 0.64
    _label(pen, (margin, 0, x - margin, header), title, round(header * 0.47), True)
    pen.text((x + length / 2, y - 12), f"{distance} m", INK, font=_font(round(header * 0.26)), anchor="mb")
    pen.rectangle((x, y, x + length, y + header * 0.06), PAPER, outline=INK, width=2)
    pen.rectangle((x, y, x + length / 2, y + header * 0.06), INK)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        page.save(temp, format="PNG")
    Path(temp.name).replace(output)
    return output
