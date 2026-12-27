"""Offline geometric comparison. Input order, room numbers and dimensions do not vote."""
from collections import Counter
from itertools import combinations, product
from math import dist

import networkx as nx

from layout_engine.openings import common


def _center(rect):
    x, y, u, v = rect
    return (x + u) / 2, (y + v) / 2


def _walls(boxes):
    graph = nx.Graph()
    graph.add_nodes_from(boxes)
    for a, b in combinations(boxes, 2):
        wall = common(boxes[a], boxes[b])
        if wall:
            graph.add_edge(a, b, length=round(wall[3] - wall[2], 8))
    return graph


def _public(row):
    """Public network from cut doors, ignoring the submitted graph's unbuilt links."""
    graph = nx.Graph()
    nodes, rooms = row["graph"]["nodes"], row["rooms"]
    for d in row["plan"]["doors"]:
        if "patient" not in d["roles"] or d["kind"] not in {"interface", "door", "open"}:
            continue
        a, b = d["a"], d["b"]
        graph.add_edge(a, b, point=d["point"])
    for k in graph:
        if k.startswith("@"):
            use = "entry"
        elif k in rooms:
            use = {"consultation": "consult", "hall": "waiting"}.get(rooms[k]["kind"], "destination")
        elif any(q.startswith("@") for q in graph[k]):
            use = "arrival"
        else:
            use = "traffic" if nodes[k].get("transit") else "destination"
        graph.nodes[k]["use"] = use
    return graph


def _skeleton(graph, trunk=False):
    """Suppress serial subdivision. MultiGraph keeps loops and parallel routes."""
    g = nx.MultiGraph(graph)
    if trunk:
        g.remove_nodes_from([k for k in g if g.nodes[k]["use"] in {"consult", "destination"}])
    # Remove public cul-de-sacs without a destination, then join ordinary through segments.
    while True:
        k = next((k for k in g if g.nodes[k]["use"] == "traffic" and g.degree(k) <= 2
                  and not g.has_edge(k, k)), None)
        if k is None:
            return g
        ends = [v for _, v in g.edges(k)]
        g.remove_node(k)
        if len(ends) == 2:
            g.add_edge(*ends)


def _describe(g):
    # Omit identity and metric information. Isomorphism is exact, not a hash match.
    order = {k: i for i, k in enumerate(g)}
    return dict(nodes=len(g), edges=g.number_of_edges(), degrees=sorted(dict(g.degree()).values()),
                cycle_rank=g.number_of_edges() - len(g) + nx.number_connected_components(g),
                uses=[g.nodes[k].get("use", "*") for k in g],
                links=sorted(sorted((order[a], order[b])) for a, b in g.edges()))


def _waiting(row, walls, public, skeleton):
    """Classify by separating axes, independent of the scale of the two rooms."""
    rooms, boxes = row["rooms"], row["plan"]["boxes"]
    records = []
    for k, clinical in rooms.items():
        if clinical["kind"] != "consultation":
            continue
        waits = [w for w, r in rooms.items() if r["kind"] == "hall"
                 and r["service"] == clinical["service"]]
        if not waits:
            raise ValueError("No same-service waiting room for " + k)
        for w in waits:
            valid = {w, k} | {v for v in public if public.nodes[v]["use"] in {"arrival", "traffic"}}
            if not nx.has_path(public.subgraph(valid), w, k):
                raise ValueError(f"No patient route from {w} to {k} without crossing another room")
            # Equal-length alternatives must not introduce an insertion-order vote.
            path = min(nx.all_shortest_paths(skeleton.subgraph(valid), w, k),
                       key=lambda p: ([skeleton.degree(v) for v in p[1:-1]], p))
            a, b = boxes[w], boxes[k]
            relative = [int(b[i] >= a[i + 2] - 1e-8) - int(b[i + 2] <= a[i] + 1e-8) for i in range(2)]
            records.append(dict(waiting=w, consult=k, relative_xy=relative,
                                wall_m=walls.get_edge_data(w, k, {}).get("length", 0),
                                centre_distance_m=round(dist(_center(a), _center(b)), 2),
                                reduced_access_path=path, reduced_hops=len(path) - 1,
                                branch_degrees=[skeleton.degree(v) for v in path[1:-1]]))
    if not records:
        raise ValueError("Missing consultation and waiting relation")
    return records


def _canonical(records):
    # Minimise over one common D4 transform, then compare multisets without room names.
    def transformed(swap, x, y):
        rows = []
        for rec in records:
            a, b = rec["relative_xy"]
            if swap:
                a, b = b, a
            rows.append((a * x, b * y, rec["wall_m"] > 0,
                         rec["reduced_hops"], tuple(rec["branch_degrees"])))
        return sorted(rows)
    return min(transformed(*action) for action in product((False, True), (-1, 1), (-1, 1)))


def _profile(row):
    boxes, rooms = row["plan"]["boxes"], row["rooms"]
    walls, public = _walls(boxes), _public(row)
    if not public or not nx.is_connected(public) or not any(k.startswith("@") for k in public):
        raise ValueError("Missing or disconnected public access")
    if not rooms.keys() <= boxes.keys():
        raise ValueError("Missing scheduled geometry")
    long_walls = nx.Graph()
    long_walls.add_nodes_from(boxes)
    long_walls.add_edges_from((a, b) for a, b, length in walls.edges(data="length") if length >= 1.2)
    graphs = dict(walls=walls, walls_ge_1_2m=long_walls, rooms=walls.subgraph(rooms),
                  public=_skeleton(public), trunk=_skeleton(public, trunk=True))
    records = _waiting(row, walls, public, graphs["public"])
    metrics = {}
    for k in rooms:
        x, y, u, v = boxes[k]
        w, h = u - x, v - y
        faces = []
        for d in row["plan"]["doors"]:
            if k in (d["a"], d["b"]) and d["kind"] != "window":
                i = d["axis"]
                faces.append("WSEN"[i + 2 * int(d["point"][i] > _center(boxes[k])[i])])
        metrics[k] = dict(kind=rooms[k]["kind"], width_m=round(w, 3), depth_m=round(h, 3),
                          aspect=round(max(w, h) / min(w, h), 3),
                          opening_faces=sorted(faces),
                          long_axis="EW" if w > h + 1e-8 else "NS" if h > w + 1e-8 else "square")
    facts = dict(label=row["label"], graphs={k: _describe(g) for k, g in graphs.items()},
                 waiting_to_consult=records, rooms=metrics,
                 long_axes=dict(Counter(v["long_axis"] for v in metrics.values())),
                 consult_axes=dict(Counter(v["long_axis"] for v in metrics.values()
                                           if v["kind"] == "consultation")))
    from shapely import box, union_all
    from shapely.affinity import translate
    shell = union_all([box(*r) for r in boxes.values()])
    facts.update(footprint_m2=round(shell.area, 2), perimeter_m=round(shell.length, 2))
    return graphs, facts, _canonical(records), translate(shell, -shell.centroid.x, -shell.centroid.y)


def _overlap(a, b):
    """Maximum centred footprint IoU over D4. Descriptive only."""
    from shapely.affinity import rotate, scale
    area = max(a.intersection(rotate(shape, angle, origin=(0, 0))).area
               for shape in [b, scale(b, -1, 1, origin=(0, 0))]
               for angle in (0, 90, 180, 270))
    return round(area / (a.area + b.area - area), 5)


def compare(rows):
    """Shape diversity only. Run after independent site, area, access and clinical checks."""
    profiles = [_profile(row) for row in rows]
    pairs = []
    for (graphs, facts, signature, a), (other, second, key, b) in combinations(profiles, 2):
        same = {k: nx.is_isomorphic(g, other[k], node_match=nx.algorithms.isomorphism.categorical_node_match(
            "use", "*")) for k, g in graphs.items()}
        pairs.append(dict(labels=[facts["label"], second["label"]], isomorphic=same,
                          waiting_changed=signature != key, footprint_iou_d4=_overlap(a, b),
                          passed=not same["walls"] and not same["public"] and signature != key))
    return dict(passed=bool(pairs) and all(pair["passed"] for pair in pairs), pairs=pairs,
                plans=[facts for _, facts, _, _ in profiles],
                rule="Every pair differs in unlabeled wall contacts, reduced public access including "
                     "terminal classes, and D4-invariant waiting/consult placement or branching. "
                     "Widths, lengths, room names and IDs cast no vote.")


def draw(row, path):
    """Scaled north-up plan from the actual cut table and column locations."""
    from functools import lru_cache
    from PIL import Image, ImageDraw, ImageFont
    from shapely import union_all
    from layout_engine.boundaries import INTERIOR
    from layout_engine.metric_precision import box

    plan, graph, rooms = row["plan"], row["graph"], row["rooms"]
    boxes, doors, cols = plan["boxes"], plan["doors"], plan.get("columns", [])
    relations = {e["id"]: e for e in graph["relations"]}
    entries, allowed = {}, set()
    for d in doors:
        if "patient" in d["roles"] and d["kind"] != "window":
            allowed.update((d["a"], d["b"]))
        if d["kind"] == "interface":
            edge = relations.get(d["id"], {})
            role = edge.get("entrance_role") or next(
                (r for r in ("patient", "waste", "logistics", "staff") if r in d["roles"]), None)
            label = {"waste": "污物", "staff": "医护", "logistics": "洁物"}.get(role, "入口")
            if role == "patient":
                label = "主入口" if edge.get("primary", d["width"] >= 3) else "次入口"
            entries[d["a"]] = label

    ink, muted, accent = "#213848", "#4a6470", "#066d68"
    fills = {"到达": "#b4e2dc", "候诊": "#f8dfae", "诊疗": "#e4eef7",
             "医护及后勤": "#e9e5ed", "公共通行": "#e0f3ef"}
    x0, y0, x1, y1 = (f(b[i] for b in boxes.values()) for i, f in enumerate([min, min, max, max]))
    scale = min(78, 1780 / (x1 - x0), 1700 / (y1 - y0))
    W = max(1450, round((x1 - x0) * scale) + 388)
    H = round((y1 - y0) * scale) + 496
    image = Image.new("RGB", (W, H), "white")
    pen = ImageDraw.Draw(image)

    def px(x, y):
        return round(W / 2 + (x - (x0 + x1) / 2) * scale), round(288 + (y1 - y) * scale)

    @lru_cache(None)
    def font(size, bold=False):
        file = "msyhbd.ttc" if bold else "msyh.ttc"
        return ImageFont.truetype("C:/Windows/Fonts/" + file, size)

    def text(x, y, label, size, color=ink, bold=False, anchor="mm"):
        pen.text((round(x), round(y)), label, fill=color, font=font(size, bold), anchor=anchor)

    text(60, 58, f"门诊平面   /   {row['label']}", 40, bold=True, anchor="lm")
    text(W-132, 58, f"离线试验    ·    {len(rooms)} 间    ·    单位 m", 23, muted, anchor="rm")
    text(W-80, 30, "N", 18, bold=True)
    pen.polygon([(W-80, 48), (W-93, 85), (W-80, 76), (W-67, 85)], fill=ink)
    pen.line([(60, 108), (W-60, 108)], fill="#bfd0d6", width=2)

    def marker(x, y, number, color):
        pen.ellipse((x-16, y-16, x+16, y+16), fill=color)
        text(x, y-1, str(number), 19, "white", True)

    # Put gate names and widths in a separate key, clear of recessed exterior walls.
    gates = [d for d in doors if d["kind"] == "interface"]
    gates.sort(key=lambda d: (entries[d["a"]] != "主入口", "patient" not in d["roles"], d["id"]))
    numbers = {}
    text(60, 144, "入口净宽", 22, muted, True, "lm")
    for j, d in enumerate(gates):
        numbers[d["id"]] = j + 1
        x = round(222 + j * (W-258) / len(gates))
        color = accent if "patient" in d["roles"] else muted
        marker(x, 144, j + 1, color)
        text(x+27, 144, entries[d["a"]] + f"  {d['width']:g} m", 21, color, True, "lm")
    pen.line([(60, 180), (W-60, 180)], fill="#d6e0e3", width=2)
    posts = union_all([box(x-.18, y-.18, x+.18, y+.18) for x, y in cols])
    labels = []
    for k, (x, y, u, v) in boxes.items():
        spec = rooms.get(k)
        if spec:
            category = ("候诊" if spec["kind"] == "hall" else "诊疗" if k in allowed else "医护及后勤")
            name = spec["name"]
        elif k in entries and k in allowed:
            category, name = "到达", entries[k].removesuffix("入口") + "到达厅"
        elif k in allowed:
            category, name = "公共通行", "公共通行"
        else:
            category, name = "医护及后勤", entries.get(k, "工作") + "通道"
        area = box(x, y, u, v).buffer(-INTERIOR, join_style="mitre").difference(posts).area
        pen.rectangle([px(x, v), px(u, y)], fill=fills[category])
        labels.append((px((x+u)/2, (y+v)/2), name, f"{area:.1f} m²",
                       (u-x)*scale, (v-y)*scale, category))
    wall = max(4, round(scale * .14))
    for x, y, u, v in boxes.values():
        pen.line([px(x, y), px(u, y), px(u, v), px(x, v), px(x, y)], ink, width=wall, joint="curve")

    for d in doors:
        i, p, half = d["axis"], d["point"], d["width"] / 2

        def along(delta):
            return px(p[0] + i * delta, p[1] + (1-i) * delta)

        a, b = along(-half), along(half)
        pen.line([a, b], "white", width=wall+2)
        if d["kind"] == "window":
            pen.line([a, b], muted, width=3)
        if d["kind"] != "interface":
            continue
        x, y = px(*p)
        # Arrow tangent to the building threshold. No exterior trip or anchor line.
        sign = -1 if _center(boxes[d["a"]])[i] > p[i] else 1
        dx, dy = sign * (1-i), -sign * i
        color = accent if "patient" in d["roles"] else muted
        pen.polygon([(x, y), (x+dx*18+dy*11, y+dy*18+dx*11),
                     (x+dx*18-dy*11, y+dy*18-dx*11)], color)
        marker(x+dx*40, y+dy*40, numbers[d["id"]], color)

    for x, y in cols:
        pen.rectangle([px(x-.18, y+.18), px(x+.18, y-.18)], fill=ink)
    for (x, y), name, area, width, height, category in labels:
        main = category in {"候诊", "到达"}
        size = 25 if main else 22
        while size > 11 and font(size, main).getlength(name) > width - 22:
            size -= 1
        text(x, y-14, name, size, ink, main)
        text(x, y+16, area, min(18, size), muted)

    pen.line([(60, H-108), (W-60, H-108)], fill="#bfd0d6", width=2)
    offset = 60
    for label, color in list(fills.items()) + [("柱", ink)]:
        pen.rectangle((offset, H-66, offset+24, H-42), fill=color, outline="#9eb2bb")
        text(offset+34, H-55, label, 21, anchor="lm")
        offset += 78 + 21 * len(label)
    left = W - 74 - round(5 * scale)
    for j in range(5):
        pen.rectangle((left + j*scale, H-71, left + (j+1)*scale, H-58),
                      fill=ink if j % 2 == 0 else "white", outline=ink)
    text(left, H-36, "0", 17)
    text(left + scale, H-36, "1", 17)
    text(left + 5*scale, H-36, "5 m", 17)
    image.save(path, format="PNG")
