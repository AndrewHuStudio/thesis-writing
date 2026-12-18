"""Refit fixtures and openings with structural obstructions before issuing the final solid wall cuts."""

from itertools import pairwise

import shapely as sh

from tools.layout10.doors import opening
from tools.layout10.walls import solids


def avoid(w, d, tree, boxes):
    if d["kind"] not in ("automatic", "open") or not d["id"].startswith(("J-", "E-")):
        return d
    axis = sh.LineString(w["axis"])
    hits = tree.query(axis, predicate="dwithin", distance=0.18)
    t = w["length"]
    splits = sorted(axis.project(boxes[i].centroid) for i in hits)
    choices = []
    for a, b in pairwise([0, *splits, t]):
        low = a + (0.235 if a in splits else 0.12)
        high = b - (0.235 if b in splits else 0.12)
        span = high - low
        if span < 1.24:
            continue
        mid = max(low + span / 2, 0.8)
        kind = d["kind"]
        width = d["width"]
        if kind == "automatic" and 2 * width - 0.1 > span:
            if span >= 2.32:
                width = (span + 0.095) / 2
            else:
                kind = "double"
        width = min(width, span - 0.13)
        if width < 1.18:
            continue
        pos = (low + high - width) / 2
        choices.append((-width, abs(mid - t / 2), pos, kind))
    if not choices:
        return d
    neg, _, offset, style = min(choices)
    return opening(w, d["spaces"], style, offset, -neg, d["role"], d["id"])


def resolve(plan):
    rooms = {r["id"]: r for r in plan["rooms"]}
    walls = {w["id"]: w for w in plan["walls"]}
    posts = [sh.box(*p["box"]) for p in plan["grid"]["columns"]]
    tree = sh.STRtree(posts)
    log = []
    for f in plan["furniture"]:
        a = sh.box(*f["box"])
        if not len(tree.query(a, predicate="intersects")):
            continue
        x, y, u, v = f["box"]
        # Seek the smallest lateral setback which restores the fitting's original envelope.
        for dist in (0.03, 0.05, 0.09, 0.15, 0.24, 0.36, 0.45, 0.6, 0.75):
            for dx, dy in [(dist, 0), (-dist, 0), (0, dist), (0, -dist)]:
                box = [round(z, 6) for z in [x + dx, y + dy, u + dx, v + dy]]
                b = sh.box(*box)
                if not sh.box(*rooms[f["room_id"]]["clear"]).covers(b):
                    continue
                if not len(tree.query(b, predicate="intersects")):
                    log.append([f["room_id"], f["kind"], dx, dy])
                    f["box"] = box
                    break
            else:
                continue
            break
    openings = []
    for d in plan["doors"]:
        # A second consultation door may only connect directly to secure circulation.
        if d["id"].startswith("B-") and rooms[d["spaces"][1]]["kind"] != "corridor":
            log.append([d["id"], "not a staff corridor"])
            continue
        moved = avoid(walls[d["wall_id"]], d, tree, posts) if posts else d
        if moved != d:
            log.append([d["id"], d["offset"], moved["offset"], d["width"], moved["width"]])
        openings.append(moved)
    plan["doors"] = openings
    plan["solid"] = solids(plan["walls"], openings)
    plan["coordination"] = log
