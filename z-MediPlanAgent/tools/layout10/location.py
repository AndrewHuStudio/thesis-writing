"""Place complete envelopes inside setbacks. Include a role-specific exterior portal."""

from math import dist

import numpy as np
import shapely as sh

from tools.layout_design import polygon

from .doors import opening
from .routes import ENTRY


def domain(project):
    s = project["layout_site"]
    if s["units"] != "m" or not s["entrance_anchors"]:
        raise ValueError("Metric envelope and access point required")
    land = sh.union_all([polygon(q) for q in s["buildable_areas"]]) & polygon(s["boundary"])
    return land - sh.union_all([polygon(q) for q in project.get("fixed_objects", [])])


def position(frame, land, anchor, ext, fixed=(), daylight=False):
    x, y, u, v = land.bounds
    w, h = frame["width"], frame["height"]
    best = None
    for swap in (False, True):
        a, b = (h, w) if swap else (w, h)
        if a + 2 * ext > u - x or b + 2 * ext > v - y:
            continue
        gx = np.linspace(x + ext + 0.00001, u - a - ext - 0.00001, 11)
        gy = np.linspace(y + ext + 0.00001, v - b - ext - 0.00001, 11)
        i, j = [p.ravel() for p in np.meshgrid(gx, gy)]
        ax, ay = anchor
        recess = frame["recess"]
        for rev in (False, True):
            inside = False
            if recess:
                l, m, r, n = recess
                inside = l > 0 and r < w - 1e-5 and m > 0 and n < h - 1e-5
                if rev:
                    m, n = h - n, h - m
                if swap:
                    l, m, r, n = m, l, n, r
            if inside:
                # Set the trial aperture around an actual obstacle. Remaining
                # area is still an unassigned hole in the independent review.
                if fixed:
                    i, j = np.array(
                        [(p.centroid.x - (l + r) / 2, p.centroid.y - (m + n) / 2) for p in fixed]
                    ).T
                elif not daylight:
                    continue
            price = (
                np.hypot(i + a * rev - ax, j + b / 2 - ay)
                if swap
                else np.hypot(i + a / 2 - ax, j + b * rev - ay)
            )
            indices = np.argsort(price)
            for k in indices:
                if best and price[k] >= best[0]:
                    break
                full = sh.box(i[k] - ext, j[k] - ext, i[k] + a + ext, j[k] + b + ext)
                if recess:
                    low_x = -ext - 1 if l < 1e-5 else l + ext
                    low_y = -ext - 1 if m < 1e-5 else m + ext
                    high_x = a + ext + 1 if r > a - 1e-5 else r - ext
                    high_y = b + ext + 1 if n > b - 1e-5 else n - ext
                    full -= sh.box(i[k] + low_x, j[k] + low_y, i[k] + high_x, j[k] + high_y)
                if land.covers(full):
                    best = (float(price[k]), float(i[k]), float(j[k]), swap, rev)
                    break
    return best


def place(frame, pose, inset):
    _, x, y, swap, rev = pose
    rooms = []
    for raw in frame["rooms"]:
        a, b, c, d = raw["box"]
        if rev:
            b, d = frame["height"] - d, frame["height"] - b
        if swap:
            a, b, c, d = b, a, d, c
        bounds = [round(n, 7) for n in (a + x, b + y, c + x, d + y)]
        clip = [round(n + q, 7) for n, q in zip(bounds, [inset, inset, -inset, -inset])]
        net = round((clip[2] - clip[0]) * (clip[3] - clip[1]), 6)
        rooms.append(raw | {"box": bounds, "clear": clip, "net": net, "seats": 0})
    return rooms


def arrivals(walls, rooms, project):
    shell = sh.union_all([sh.box(*r["box"]) for r in rooms.values()])
    ring = shell.exterior
    free = [
        w
        for w in walls
        if w["kind"] == "exterior"
        and rooms[w["spaces"][0]]["kind"] == "corridor"
        and w["length"] >= 2.5
        and ring.covers(sh.LineString(w["axis"]))
    ]
    result = []
    for a in project["layout_site"]["entrance_anchors"]:

        def cost(w, a=a):
            center = [sum(q) * 0.5 for q in zip(*w["axis"])]
            wrong = sum((x - y) * n for x, y, n in zip(a["point"], center, w["normal"])) > 0
            return dist(center, a["point"]) + 30 * wrong

        if not free:
            raise ValueError("Insufficient approach faces")
        w = min(free, key=cost)
        free.remove(w)
        role = ENTRY[a["id"]]
        length = w["length"]
        automatic = role == "patient" and length >= 3.45
        width = 1.6 if automatic else 1.8
        result.append(
            opening(
                w,
                [*w["spaces"], a["id"]],
                "automatic" if automatic else "double",
                (length - width) / 2,
                width,
                role,
                "E-" + role,
            )
        )
    return result
