"""Measured, north-aware symbols for plans. No inferred furniture or egress paths."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, dist

from experiments.layout10.draw import BASE, FONT, GREY, INK

ZONES = {
    "公共大厅": "FFD994", "诊区候诊": "FCEAC3", "综合服务": "FACFC2",
    "诊疗": "D8ECE6", "医技": "D7E7F9", "护理与分诊": "AED9D3",
    "医护工作": "E5DFF0", "辅助用房": "ECEDE8", "垂直交通": "C2D3D5",
    "公共交通": "FAF9F2", "内部交通": "E9ECF3", "门斗": "F9E9D1",
}
TYPES = {
    "公共大厅": ("lobby",),
    "诊区候诊": ("hall",),
    "综合服务": ("registration", "pharmacy", "pharmacy_counter", "service", "information"),
    "诊疗": ("consultation", "treatment", "operating_room", "observation", "resuscitation"),
    "医技": ("examination", "imaging", "laboratory", "patient_preparation", "equipment_room"),
    "护理与分诊": ("triage", "nurse_station"),
    "医护工作": ("office", "staff_support", "medication_preparation", "service_work_area"),
    "垂直交通": ("vertical_core",),
    "公共交通": ("corridor",),
    "门斗": ("vestibule",),
}
BY_KIND = {k: key for key, kinds in TYPES.items() for k in kinds}
ROLES = {
    "patient": ("患者", "BE4723"), "secondary": ("门诊次入口", "B06013"),
    "outpatient": ("门诊", "BE4723"), "staff": ("医护", "2160A3"),
    "logistics": ("物资", "006F5D"), "supply": ("供应", "006F5D"),
    "clean": ("洁物", "006F5D"), "waste": ("污物", "793E80"),
    "emergency": ("急诊", "BF2E48"), "ambulance": ("急救车", "A41F33"),
    "specialty": ("专科", "286461"), "inpatient": ("住院", "634692"),
}


def zone(row):
    if row["kind"] == "corridor" and row.get("zone") == "back":
        return "内部交通"
    return BY_KIND.get(row["kind"], "辅助用房")


@dataclass(frozen=True)
class Portal:
    key: str
    role: str
    target: str
    pos: tuple
    normal: tuple
    label: str
    color: str
    code: str


def portals(plan, project=None):
    rooms = {r["id"]: r for r in plan["rooms"]}
    walls = {w["id"]: w for w in plan["walls"]}
    site = (project or plan.get("project") or {}).get("layout_site", {})
    at = {a["id"]: a for a in site.get("entrance_anchors", ())}
    result = []
    for d in sorted(plan["doors"], key=lambda v: v["spaces"][-1]):
        w = walls[d["wall_id"]]
        if w["kind"] != "exterior" or d["spaces"][-1] in rooms:
            continue
        host, key = d["spaces"]
        role = d["role"]
        title, color = ROLES.get(role, (role, GREY))
        anchor = at.get(key, {})
        if role == "patient" and anchor.get("primary"):
            title = "患者主入口"
        elif role == "patient" and any(a.get("primary") for a in at.values()):
            title, color = "患者次入口", "B06113"
        name = anchor.get("name", title)
        pos = tuple(sum(q) / 2 for q in zip(*d["segment"]))
        result.append(Portal(key, role, rooms[host]["name"], pos, tuple(w["normal"]),
                             name, color, f"{len(result) + 1:02}"))
    return result


def marker(g, f, entry, numbers=True):
    x, y = f(entry.pos)
    dx, dy = entry.normal
    if f.turn:
        dx, dy = dy, -dx
    dy = -dy
    c = entry.color
    length = 15 if numbers else 10
    a, b = (1, length) if entry.role != "waste" else (length, 1)
    g.path([(x - a * dx, y - a * dy), (x - b * dx + 6 * dy, y - b * dy - 6 * dx),
            (x - b * dx - 6 * dy, y - b * dy + 6 * dx)], BASE, 0.8, c, True)
    if numbers:
        i, j = x - 27 * dx, y - 27 * dy
        g.dot((i, j), 10.5, c, BASE)
        g.text(i, j + 3.9, entry.code, 10.8, BASE, True, 0.5)


def fixture(g, f, row):
    """Linework inside each supplied bounding box; symbols denote occupancy, not equipment specs."""
    a, b, u, v = row["box"]
    w, h = u - a, v - b
    kind = row["kind"]
    pencol = "849B9D"
    tint = "FFFEFC"
    if kind in ("counter", "console"):
        pencol, tint = "967151", "FFFBF1"
    if kind == "information":
        pencol, tint = "733C2F", "B44A35"
    if kind == "kiosk":
        pencol, tint = "105455", "287B74"
    pen = max(0.30, min(1.5, f.s * 0.021))
    f.rect(g, row["box"], tint, pencol, pen)

    def pt(x, y):
        return f((a + w * x, b + h * y)) if w >= h else f((a + w * y, b + h * x))

    def line(x1, y1, x2, y2):
        g.line(pt(x1, y1), pt(x2, y2), pencol, pen)

    if kind in ("bed", "exam_table"):
        g.path([pt(x, y) for x, y in ((.04, .13), (.21, .13), (.21, .87), (.04, .87))],
               pencol, pen, closed=True)
        line(.32, 0, .32, 1)
    elif kind in ("seat", "chair", "bench"):
        line(.08, .16, .92, .16)
        if kind == "bench":
            count = max(1, round(max(w, h) / 0.55))
            for i in range(1, count):
                line(i / count, .18, i / count, 1)
    elif kind in ("lift", "elevator", "cabinet"):
        line(0, 0, 1, 1)
        if kind in ("lift", "elevator"):
            line(1, 0, 0, 1)
    elif kind == "stair":
        for i in range(1, 12):
            line(i / 12, 0, i / 12, 1)
        line(0, .5, 1, .5)
        line(.08, .25, .92, .25)
        line(.92, .25, .86, .15)
        line(.92, .25, .86, .35)
    elif kind in ("equipment", "fixture", "basin"):
        g.dot(pt(.5, .5), min(w, h) * .30 * f.s, tint, pencol)
        if kind == "equipment":
            line(.10, .5, .90, .5)
    elif kind == "information" and min(w, h) * f.s > 12:
        x, y = pt(.5, .5)
        size = min(14, min(w, h) * f.s * .68)
        if (w >= h) != f.turn:
            g.text(x, y + size * .32, "导诊", size, BASE, True, .5)
        else:
            g.text(x, y - size * .22, "导", size, BASE, True, .5)
            g.text(x, y + size * .84, "诊", size, BASE, True, .5)
    elif kind in ("counter", "desk", "console"):
        line(0, .8, 1, .8)


def obstacle_boxes(plan, f, route=None):
    result = defaultdict(list)

    def add(key, corners):
        xs, ys = zip(*map(f, corners))
        result[key].append((min(xs), min(ys), max(xs), max(ys)))

    for item in plan["furniture"]:
        x, y, u, v = item["box"]
        add(item["room_id"], [(x, y), (u, v)])
    for d in plan["doors"]:
        for leaf in d["leaves"]:
            for key in d["spaces"]:
                add(key, leaf["sweep"])
    # Subdivide the measured line so diagonal legs do not exclude an entire hall.
    if route:
        for (a, b), (c, d) in pairwise(route):
            count = max(1, ceil(dist((a, b), (c, d)) * 2))
            for i in range(count):
                fraction = (i + .5) / count
                u, v = a + fraction * (c - a), b + fraction * (d - b)
                for r in plan["rooms"]:
                    x, y, w, h = r["box"]
                    if x <= u <= w and y <= v <= h:
                        j, k = f((u, v))
                        result[r["id"]].append((j - 4, k - 4, j + 4, k + 4))
    return result


def room_label(g, f, r, occupied, with_area=False, clip=None):
    x, y, u, v = r["clear"]
    a, b = f(((x + u) / 2, (y + v) / 2))
    if clip is not None and not clip.contains((a, b)):
        return
    w, h = ((v - y) * f.s, (u - x) * f.s) if f.turn else ((u - x) * f.s, (v - y) * f.s)
    name, kind = r["name"], r["kind"]
    public = kind in ("hall", "lobby", "vestibule")
    if name in ("诊室", "候诊厅", "分诊台", "检查室") and len(r["group"]) <= 4:
        name = r["group"] + name
    if kind == "corridor" and max(w, h) < 80:
        return
    title = FONT["CB" if kind != "corridor" else "CN"]
    width = max(1, title.text_length(name, fontsize=1))
    unit = .68 if public else .52
    cap = min(24 if public else 19, unit * f.s)
    if kind == "corridor":
        cap = min(cap, 12)
    rows = [name]
    if kind == "corridor" and w < h * .5 and h > len(name) * cap * 1.4:
        rows = list(name)
    elif len(name) >= 4 and w / width < .90 * cap and h > 2.85 * cap:
        n = (len(name) + 1) // 2
        if name.startswith(r["group"]) and 2 <= len(r["group"]) <= n and len(name) >= len(r["group"]) + 2:
            n = len(r["group"])
        rows = [name[:n], name[n:]]
    size = min(cap, w * .89 / max(title.text_length(s, fontsize=1) for s in rows), h * .80 / len(rows))
    extra = with_area and kind != "corridor" and h > size * (len(rows) + 1) * 1.42 and size >= 9
    if extra and w > size * 3.55:
        rows.append(f"{r['net']:.1f} m²")
    else:
        extra = False
    rw = min(w, max(title.text_length(s, fontsize=1) for s in rows) * size)
    rh = size * 1.09 * len(rows)

    def cost(pt):
        i, j = pt
        score = 0
        for x0, y0, x1, y1 in occupied:
            dx = min(i + rw / 2, x1) - max(i - rw / 2, x0)
            dy = min(j + rh / 2, y1) - max(j - rh / 2, y0)
            score += max(0, dx) * max(0, dy)
        return score + .001 * ((i - a) ** 2 + (j - b) ** 2)

    if occupied:
        shifts = (0, -.23, .23, -.42, .42)
        a, b = min(((a + i * (w - rw), b + j * (h - rh)) for i in shifts for j in shifts), key=cost)
    for n, s in enumerate(rows):
        yy = b + (n - (len(rows) - 1) / 2) * size * 1.09 + size * .32
        secondary = (extra and n == len(rows) - 1) or kind == "corridor"
        g.text(a, yy, s, size * (.81 if secondary else 1), GREY if secondary else INK,
               not secondary, .5, w * .91)
