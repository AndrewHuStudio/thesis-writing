"""Draw published room relations. Diagram coordinates have no architectural meaning."""
from collections import Counter, defaultdict
from math import ceil, hypot, sqrt
from xml.etree.ElementTree import Element, SubElement, tostring

import numpy as np
from scipy.sparse.csgraph import shortest_path

from services.geometry.inputs import digest, keyed, require
from .plan import label, line, num, rect

INK = "#000000"
PAPER = "#ffffff"
MISSING = "#a32719"
SONG = "Songti SC, SimSun, Noto Serif CJK SC, serif"
FONT = "Arial, PingFang SC, Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif"
KINDS = {"door": "通行门", "controlled_door": "受控门", "window": "传递窗（不通行）",
         "wall": "共墙", "indirect": "间接到达", "entrance": "出入口"}
ACTORS = {"staff": "医护", "patient": "患者", "clean": "洁物", "dirty": "污物",
          "medicine": "药品", "specimen": "标本"}


def _positions(n, pairs):
    """Fit graph distances to a lattice. Empty cells give high-degree nodes room to fan out."""
    side = ceil(sqrt(1.65 * n))
    cells = np.arange(side * side)
    grid = np.column_stack((cells % side, cells // side))
    graph = np.zeros((n, n))
    for a, b in pairs:
        graph[a, b] = graph[b, a] = 1
    distances = shortest_path(graph, directed=False)
    distances[~np.isfinite(distances)] = side
    i, j = np.triu_indices(n, 1)
    target = distances[i, j]
    a, b = np.nonzero(np.triu(graph))
    lengths = np.linalg.norm(grid[:, None] - grid, axis=2)

    def score(layouts):
        # One score per alternative. Keep nearby rooms close and reserve the rectangles
        # around all labels. Opposite signs at both pairs of endpoints mean a crossing.
        placement = layouts[:, :n]
        gap = lengths[placement[:, i], placement[:, j]]
        stress = ((gap / target - 1.2) ** 2).sum(axis=1)
        x, y = np.moveaxis(grid[placement], -1, 0)
        dx, dy = x[:, b] - x[:, a], y[:, b] - y[:, a]
        u, v = x[:, None, :] - x[:, a, None], y[:, None, :] - y[:, a, None]
        area = dx[:, :, None] * v - dy[:, :, None] * u
        splits = area[:, :, a] * area[:, :, b] < 0
        crossings = (splits & splits.transpose(0, 2, 1)).sum(axis=(1, 2))
        inside = ((u * (u - dx[:, :, None]) <= 0) & (v * (v - dy[:, :, None]) <= 0))
        near = abs(area) < (.25 * abs(dx) + .34 * abs(dy))[:, :, None]
        blocked = (inside & near).sum(axis=(1, 2)) - 2 * len(a)
        return stress + 6 * crossings + 50 * blocked

    # Parallel swap searches with a local seed keep repeated exports identical.
    rng = np.random.default_rng(0)
    trials = np.arange(max(2, min(40, 800 // n)))
    layouts = np.array([rng.permutation(cells) for _ in trials])
    scores = score(layouts)
    for temperature in np.geomspace(6, .005, 720):
        left = rng.integers(n, size=len(trials))
        right = rng.integers(len(cells), size=len(trials))
        new = layouts.copy()
        new[trials, left], new[trials, right] = layouts[trials, right], layouts[trials, left]
        costs = score(new)
        accept = costs < scores + rng.exponential(temperature, size=len(trials))
        layouts[accept], scores[accept] = new[accept], costs[accept]
    nodes = grid[layouts[scores.argmin(), :n]]
    span = np.ptp(nodes, axis=0)
    step = np.minimum([86, 53], [341, 208] / np.maximum(1, span))
    scale = min(1, step[0] / 60, step[1] / 34)
    xy = (nodes - nodes.min(axis=0) - span / 2) * step + [210, 134]
    return xy, scale


def _text(parent, x, y, text, size, width, color=INK, anchor="middle", serif=False):
    units = sum(.7 if c.isascii() else 1 for c in text)
    node = label(parent, x, y, text, min(size, width / units), color, anchor)
    if serif:
        node.set("font-family", SONG)


def _symbol(parent, start, end, kind, color=INK, offset=0):
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    length = hypot(dx, dy)
    tx, ty = -dy / length * offset, dx / length * offset
    x, y = x + tx, y + ty
    finish = (end[0] + tx, end[1] + ty)
    weight = {"wall": 1.2, "entrance": .65, "controlled_door": .6}.get(kind, .4)
    line(parent, (x, y), finish, weight + 1.2, PAPER)
    edge = line(parent, (x, y), finish, weight, color)
    if kind in ("indirect", "window"):
        edge.set("stroke-dasharray", "1 1.25" if kind == "indirect" else "3 1.1")
    cx, cy = x + dx / 2, y + dy / 2
    if kind in ("door", "controlled_door"):
        SubElement(parent, "circle", cx=num(cx), cy=num(cy), r="1.55", stroke=color,
                   fill=color if kind == "controlled_door" else PAPER, **{"stroke-width": ".45"})
    if kind == "window":
        box = rect(parent, cx - 1.8, cy - 1.8, 3.6, 3.6, PAPER)
        box.attrib.update({"stroke": color, "stroke-width": ".5"})
    if color == MISSING:
        # Remain distinguishable on a monochrome print, including window and door symbols.
        for sign in (-1, 1):
            line(parent, (cx - 2.6, cy - 2.6 * sign), (cx + 2.6, cy + 2.6 * sign), .48, color)


def _node(root, xy, scale, row, entrance):
    x, y = xy
    rid = row["id"]
    group = SubElement(root, "g", **{"data-entrance" if entrance else "data-room": rid})
    name = "、".join(ACTORS[a] for a in row["actors"]) if entrance else row["name"]
    SubElement(group, "title").text = f"{rid}  {name}"
    w, h = 44 * scale, 17 * scale
    box = rect(group, x - w / 2, y - h / 2, w, h, INK if entrance else PAPER)
    box.attrib.update({"stroke": INK, "stroke-width": ".35"})
    color = PAPER if entrance else INK
    code = "出入口   " + rid if entrance else rid
    _text(group, x, y - 1.9 * scale, code, 3.3 * scale, .9 * w, color)
    short = name.split("（", 1)[0] if len(name) > 10 else name
    _text(group, x, y + 4.8 * scale, short or name, (3.2 if entrance else 4.2) * scale,
          .9 * w, color, serif=not entrance)


def _footer(root, counts, statuses, n, caption, note):
    x = 14
    for kind, title in KINDS.items():
        if not counts[kind]:
            continue
        _symbol(root, (x, 268), (x + 12, 268), kind)
        text = f"{title}  {counts[kind]}"
        _text(root, x + 15, 269.2, text, 3.3, 32, anchor="start")
        x += 24 + 3.3 * len(title)
    summary = f"{n} 个空间    /    {sum(counts.values()) - counts['entrance']} 项室内关系"
    if statuses["matched"] or statuses["missing"]:
        summary += f"    /    已对应 {statuses['matched']} 处开口与出入口"
    if statuses["unchecked"]:
        summary += f"    /    共墙或间接到达另核 {statuses['unchecked']} 项"
    _text(root, 14, 278.5, summary, 3.1, 154, anchor="start")
    if missing := statuses["missing"]:
        _symbol(root, (174, 277.4), (186, 277.4), "entrance", MISSING)
        _text(root, 189, 278.5, f"未落实 {missing} 处", 3.2, 46, MISSING, "start")
    width = min(140, sum(.7 if c.isascii() else 1 for c in caption) * 5.2)
    _text(root, 388, 270, caption, 5.2, width, anchor="end", serif=True)
    _text(root, 406, 270, "无比例", 3.5, 16, anchor="end")
    line(root, (388 - width, 272), (406, 272), .5, INK)
    line(root, (388 - width, 273.1), (406, 273.1), .16, INK)
    if note:
        _text(root, 406, 278.5, note, 2.8, 170, anchor="end")
    _text(root, 406, 283, "节点位置仅示连接关系，实际方位以平面为准。", 2.8, 170, anchor="end")


def _status(kind, row, geometry):
    if geometry is None:
        return "planned"
    if kind in ("wall", "indirect"):
        return "unchecked"
    if kind == "entrance":
        matches = (r for r in geometry["entrances"]
                   if (r["id"], r["room"]) == (row["id"], row["room"]))
    else:
        matches = (r for r in geometry["openings"]
                   if r["kind"] == kind and {r["a"], r["b"]} == {row["a"], row["b"]})
    for actual in matches:
        if "actors" not in actual or set(actual["actors"]) == set(row["actors"]):
            return "matched"
    return "missing"


def render_topology(brief, topology, *, geometry=None, caption="空间拓扑图", note="") -> bytes:
    """Return an A3 diagram from a matching brief and published topology."""
    if "brief_digest" in topology:
        require(topology["brief_digest"] == digest(brief), "topology.brief_digest")
    if "project_version" in topology:
        require(topology["project_version"] == brief.get("project_version"), "project_version")
    rooms = keyed(brief, "rooms")
    entries = keyed(topology, "entrances", empty=True)
    nodes = [*rooms.values(), *entries.values()]
    index = {rid: i for i, rid in enumerate(rooms)}
    links = [(index[r["a"]], index[r["b"]], r["kind"], r) for r in topology["links"]]
    links.extend((i, index[e["room"]], "entrance", e)
                 for i, e in enumerate(entries.values(), len(rooms)))
    pairs = [tuple(sorted((a, b))) for a, b, _, _ in links]
    positions, scale = _positions(len(nodes), pairs)

    root = Element("svg", xmlns="http://www.w3.org/2000/svg", width="420mm", height="297mm",
                   viewBox="0 0 420 297", **{"font-family": FONT, "xml:space": "preserve"})
    SubElement(root, "title").text = caption
    rect(root, 0, 0, 420, 297, PAPER)
    totals, seen = Counter(pairs), defaultdict(int)
    counts, statuses = Counter(), Counter()
    for (a, b, kind, row), pair in zip(links, pairs):
        status = _status(kind, row, geometry)
        counts[kind] += 1
        statuses[status] += 1
        source, target = nodes[a]["id"], nodes[b]["id"]
        group = SubElement(root, "g", **{"data-kind": kind, "data-a": source,
                                        "data-b": target, "data-status": status})
        actors = "、".join(ACTORS[actor] for actor in row["actors"])
        SubElement(group, "title").text = f"{source} / {target}   {KINDS[kind]}   {actors}"
        pitch = min(5, 17 / totals[pair])
        offset = (seen[pair] - (totals[pair] - 1) / 2) * pitch * scale
        seen[pair] += 1
        color = MISSING if status == "missing" else INK
        _symbol(group, positions[pair[0]], positions[pair[1]], kind, color, offset)
    for i, row in enumerate(nodes):
        _node(root, positions[i], scale, row, i >= len(rooms))
    _footer(root, counts, statuses, len(rooms), caption, note)
    return tostring(root, encoding="utf-8", xml_declaration=True)
