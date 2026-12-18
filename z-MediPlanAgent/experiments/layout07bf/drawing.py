"""Measured vector plan, site inset and routes for the Layout07 B–F folio."""

from dataclasses import dataclass
from shapely import box, union_all, Polygon
from experiments.layout07_atlas import (
    Sheet,
    transform,
    rgb,
    FONTS,
    INK,
    TEAL,
    WHITE,
    MUTE,
    RED,
    FAINT,
    fill,
)
from tools.layout_design import polygon
from .proof import shade
from .audit import recheck, ROOT, get

BLUE = "2453A4"
GREEN = "128050"
VIOLET = "914583"
PAPER = "F6F7F3"
ROLES = {"patient": RED, "staff": BLUE, "logistics": VIOLET}
LABELS = {"patient": "患者", "staff": "医护", "logistics": "后勤"}


@dataclass
class Plate:
    key: str
    code: str
    name: str
    caption: str
    number: int = 0
    path: bool = False
    edited: bool = False

    def load(self):
        d = ROOT / self.key
        if self.key == "control/M/side":
            c = get(d / "input.json")
            m = next(
                z["metrics"]
                for z in get(ROOT / "comparisons.json")["cases"]["M"]["06"]
                if z["id"] == "side2"
            )
            return (
                c,
                get(d / "floor_layout.json"),
                m,
                get(d / "assessment.json"),
                get(d / "study.json")["alternatives"][1]["details"]["service"],
                [],
            )
        if d.name == "A":
            c = get(d.parent / "shared/input.json")
            r = get(d / "r01.json")
        else:
            c = get(d / "input.json")
            if self.number:
                i = next(
                    j
                    for j, z in enumerate(get(d / "options.json")["comparison"], 1)
                    if z["candidate"] == self.number
                )
                r = get(d / f"r{i:02}.json")
            else:
                r = get(next(iter(sorted(d.glob("r??.json")))))
        a, s, paths = recheck(c, r)
        return c, r["floor"], r["metrics"], a, s, paths


def tint(row):
    group = row["group_id"]
    if group in {"A", "B", "C"}:
        return fill(row)
    return shade(row | {"semantics": {"type": row["type"]}})


def north(sh, x, y):
    sh.text(x, y, "N", 12, INK, True, 0.5)
    sh.line([(x, y + 5), (x - 5, y + 23), (x, y + 19), (x + 5, y + 23), (x, y + 5)], INK, 1.15)
    sh.line([(x, y + 6), (x, y + 21)], INK, 1.8)


def scale_bar(sh, x, y, s):
    n = next(d for d in (20, 10, 5, 2, 1) if d * s < 185)
    for i in range(4):
        sh.rect(
            x + i * n * s / 4, y, x + (i + 1) * n * s / 4, y + 4, INK if i % 2 == 0 else WHITE, INK, 0.7
        )
    sh.text(x, y - 5, "0", 10, MUTE)
    sh.text(x + n * s, y - 5, str(n) + " m", 11, INK, True, 1)


def site(sh, c, frame, doors=None, mass=None, big=False):
    spec = c["project"]["layout_site"]
    g = polygon(spec["boundary"])
    sc, pt = transform(g, *frame)
    sh.poly(g, pt, "FCF9F5", RED, 1.2 if big else 0.7)
    for r in spec["buildable_areas"]:
        area = polygon(r)
        sh.poly(area, pt, "E9F1EC", "629772", 1.2 if big else 0.75)
        for h in area.interiors:
            sh.poly(Polygon(h), pt, WHITE, "629772")
    if mass is not None:
        sh.poly(mass, pt, INK, INK, 0.4)
        for h in mass.interiors:
            sh.poly(Polygon(h), pt, "E2EBD8", INK, 0.3)
    for r in c["project"].get("fixed_objects", []):
        h = polygon(r)
        sh.poly(h, pt, "A3C89A", GREEN, 0.65)
        if big:
            sh.text(*pt(*h.centroid.coords[0]), "留空", 10, INK, True, 0.5)
    roles = c["project"]["joint_program"].get("entrance_roles", {})
    for d in doors or []:
        if not d["to_id"]:
            col = ROLES[roles.get(d["from_id"], "patient")]
            sh.line([pt(*xy) for xy in d["approach"]["points_m"]], col, 1.55)
    for a in spec["entrance_anchors"]:
        role = roles.get(a["id"], "patient")
        x, y = pt(*a["point"])
        sh.dot((x, y), 5 if big else 3.3, ROLES[role])
        if big:
            sh.text(
                x,
                y + (-9 if y < frame[1] + frame[3] / 2 else 21),
                LABELS[role],
                14,
                ROLES[role],
                True,
                0.5,
            )
    return sc


def mark(sh, pt, points, color):
    a = [pt(*xy) for xy in points]
    if len(a) > 1:
        sh.line(a, WHITE, 4.8)
        sh.line(a, color, 2.9)
    for p in [a[0], a[-1]]:
        sh.dot(p, 5, WHITE)
        sh.dot(p, 3.8, color)


def label(sh, row, g, sc, pt, simple, show_specialty=False):
    kind = row["type"]
    if simple and kind not in ("hall", "entrance"):
        return
    t = row["name"].replace("取药窗口区", "取药").replace("门诊药房", "药房")
    if kind == "consultation":
        title = t if show_specialty else ("初诊" if "初诊" in t else "诊室")
        t = title + row["id"].split(":")[-1]
    elif kind not in ("hall", "entrance", "corridor"):
        for word in (
            "全科",
            "内科",
            "妇儿",
            "骨科",
            "外科",
            "眼科",
            "耳鼻喉",
            "心血管",
            "神经内科",
            "皮肤科",
        ):
            t = t.removeprefix(word)
    x, y = pt(*row["label_point_m"])
    a, b, c, d = g.bounds
    w, h = (c - a) * sc, (d - b) * sc
    if kind == "corridor" and g.geom_type == "Polygon":
        dist = g.boundary.distance(g.representative_point()) * sc
        if g.area < 0.96 * (c - a) * (d - b):
            w = h = dist * 1.85
    big = kind in ("hall", "entrance", "corridor")
    vertical = h > w * 1.45 and len(t) >= 3
    size = min(15 if big else 12.5, sc * (0.94 if big else 0.77))
    length = FONTS[1].text_length(t, fontsize=size)
    if vertical:
        size *= min(1, h * 0.87 / length, w * 0.58 / size)
        length = FONTS[1].text_length(t, fontsize=size)
        sh.p.insert_text(
            (x + size * 0.33, y + length / 2),
            t,
            fontsize=size,
            fontname="deng1",
            rotate=90,
            color=rgb(INK),
        )
    else:
        size *= min(1, w * 0.89 / length, h * 0.52 / size)
        length = FONTS[1].text_length(t, fontsize=size)
        if kind in ("hall", "consultation"):
            sh.rect(x - length * 0.53, y - size * 0.55, x + length * 0.53, y + size * 0.57, tint(row))
        sh.text(x, y + 0.32 * size, t, size, INK, True, 0.5)


def plan(sh, data, frame, route=False, edited=False):
    c, f, m, a, s, paths = data
    rooms = {z["id"]: polygon(z) for z in f["spaces"]}
    mass = union_all(list(rooms.values()))
    sc, pt = transform(mass, *frame)
    table = {z["id"]: z for z in a["audit"]["spaces"]}
    for k, g in rooms.items():
        sh.poly(g, pt, tint(table[k]), INK, 0.8)
    sh.poly(mass, pt, None, INK, 1.75)
    for i, h in enumerate(mass.interiors, 1):
        g = Polygon(h)
        sh.poly(g, pt, "DFEBD3", "405D49", 1.1)
        x, y = pt(*g.representative_point().coords[0])
        w = 2 * g.boundary.distance(g.representative_point()) * sc
        sh.text(x, y + 3, f"院 {i}", min(sc, 14), GREEN, True, 0.5, w * 0.86)
    if not route:
        for k, line in a["furniture"].items():
            for dims in [*line["items"].values(), line["zones"]["basin"]]:
                sh.poly(box(*dims), pt, "F5FAFB", "749392", 0.48)
        for line in a["waiting"].values():
            for dims in line["seats"]:
                sh.poly(box(*dims), pt, "FFFCF3", "BD8626", 0.54)
    if edited:
        sh.poly(rooms["brief:clinicA:6"], pt, None, RED, 3.5)
    shared = any(g["id"] == "common" for g in c["brief"]["groups"])
    for k, g in rooms.items():
        label(sh, table[k], g, sc, pt, route, shared)
    for r in a.get("interfaces", []):
        sh.line([pt(*p) for p in r["segment"]], VIOLET, 3.8)
    doors = a["audit"]["openings"]
    roles = c["project"]["joint_program"].get("entrance_roles", {})
    for z in doors:
        pts = [pt(*p) for p in z["segment_m"]]
        sh.line(pts, WHITE, 4)
        if z["to_id"]:
            sh.line(pts, TEAL, 1.7)
            for p in pts:
                sh.dot(p, 1.22, TEAL)
        else:
            col = ROLES[roles.get(z["from_id"], "patient")]
            x, y = pt(*z["midpoint_m"])
            sh.line(pts, col, 4)
            sh.dot((x, y), 5.2, WHITE)
            sh.dot((x, y), 3.8, col)
    if route:
        longest = max(s["records"], key=lambda z: z["length_m"])
        for role in ("staff", "logistics"):
            lines = [row for row in paths if row["role"] == role]
            if lines:
                mark(sh, pt, max(lines, key=lambda z: z["length_m"])["points"], ROLES[role])
        for leg in longest["legs"][:2]:
            mark(sh, pt, leg["points"], RED)
    return sc, mass
