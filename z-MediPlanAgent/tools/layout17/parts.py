"""Independent frames with one public face. No fixed building envelope or central court."""

from dataclasses import dataclass

from tools.layout14.city import move
from tools.layout15.city import centre
from tools.layout15.partition import STEP, snap, strip, ward
from tools.layout16.blocks import Blocks, east, west


@dataclass
class Unit:
    name: str
    length: float
    depth: float
    rows: list
    pins: list
    kind: str
    apron: bool = False
    reserve: tuple = ()


def snap_frames(rows, pins):
    adjusted = []
    for x, y in pins:
        for r in rows:
            u, v, i, j = r["box"]
            if r.get("sector") == "sampling" and min(abs(x - u), abs(x - i)) < 0.001 and v < y < j:
                y = min((v, j), key=lambda z: abs(z - y))
                break
            if (
                r.get("sector") in {"urgent", "admit", "control", "central", "family"}
                and min(abs(y - j), abs(y - v)) < 0.001
                and u < x < i
            ):
                x = min((u, i), key=lambda z: abs(z - x))
                break
        adjusted.append((x, y))
    return adjusted


def align_frontage(rows, pins, tasks, width):
    """Partition the outer store band before site search, keeping each room on its service face."""
    band = sorted(
        (r for r in rows if r.get("via") == "drugrail" and r.get("sector") == "store"),
        key=lambda r: r["box"][1],
    )
    if not band:
        return
    by_key = {t["key"]: t for t in tasks}
    items = [by_key[r["key"]] for r in band]
    top = band[0]["box"][3]
    old_line = max(r["box"][1] for r in band)
    old_net = sum((u - x - 0.16) * (v - y - 0.16) for x, y, u, v in (r["box"] for r in band))
    candidates = []
    # Stay in the originally available depth. Among feasible lines preserve the total
    # usable area to the closest module, then optimize individual areas and proportions.
    min_depth = max(t["mindim"] for t in items) + 0.16
    for n in range(1, round((top - band[0]["box"][1]) / STEP) + 1):
        depth = snap(n * STEP)
        if depth < min_depth:
            continue
        cost, parts = strip(items, width, [depth])
        if parts:
            net = sum((w - 0.16) * (d - 0.16) for w, d in parts)
            candidates.append((abs(net - old_net), cost, parts))

    # If individual dimensional limits preclude a straight wall retain the feasible stepped strip.
    cursor = width
    if not candidates:
        for r in band:
            x, y, u, v = r["box"]
            cursor_end = round(cursor + u - x, 5)
            r["box"] = [cursor, y, cursor_end, v]
            cursor = cursor_end
        return
    parts = min(candidates)[2]
    edges = [cursor]
    for r, (w, d) in zip(band, parts, strict=True):
        end = round(cursor + w, 5)
        r["box"] = [cursor, round(top - d, 5), end, top]
        cursor = end
        edges.append(cursor)
    for i, (x, y) in enumerate(pins):
        if abs(y - old_line) < 1e-5 and edges[0] - 1e-5 <= x <= edges[-1] + 1e-5:
            pins[i] = (min(edges, key=lambda a: abs(a - x)), band[0]["box"][1])


def units(c, graph, pitch=8.4, reverse=()):
    b = Blocks(c)
    n = c["load"]
    tier = sum(n >= cut for cut in (25, 40, 55, 88))
    width = pitch * 2
    h = snap(max(6.9, min(9, 6 + n * 0.042)))
    rows, pins = centre(c, b.parts, width, h)
    align_frontage(rows, pins, b.parts["store"], width)
    seed = Unit("entry", 2 * width, max(-r["box"][1] for r in rows), rows, pins, "entry")
    items = {}
    for k in graph["parts"]:
        if k in graph["clinical"]:
            rows, pins = ward(k, b.depts[k], width, k in reverse)
            # Nurse and treatment front both the waiting area and a controlled staff edge.
            # Exchange the full pair only if its final geometry satisfies the ledger.
            head = {r.get("use"): r for r in rows if r.get("use") in ("wc", "exam", "nursing", "therapy")}
            if len(head) == 4:
                tasks = {r["use"]: r for r in b.depts[k]}

                def accepts(use, box, tasks=tasks):
                    x, y, u, v = box
                    t = tasks[use]
                    return t["min_area"] <= (u - x - 0.16) * (v - y - 0.16) <= t["max_area"] and min(
                        u - x, v - y
                    ) - 0.16 >= t.get("mindim", 0)

                for a, d in (("nursing", "wc"), ("therapy", "exam")):
                    if not accepts(a, head[d]["box"]) or not accepts(d, head[a]["box"]):
                        continue
                    head[a]["box"], head[d]["box"] = head[d]["box"], head[a]["box"]
            depth = max(r["box"][3] for r in rows)
            items[k] = Unit(k, width, depth, rows, pins, "clinic")
        elif k in ("family", "central"):
            t = Blocks(c)
            # Both faces can be paired across a common aisle, or split around the public network.
            length = round(2 * width - 10.8, 5)
            depth = 5.1 if k == "family" else 5.4
            t.bank(k, (0, 0, length, depth), "walk:" + k)
            t.columns([0, length / 3, length * 2 / 3, length], [0, depth])
            items[k] = Unit(k, length, depth, t.rows, snap_frames(t.rows, t.pins), "service", True)
        elif k in ("west", "east"):
            t = Blocks(c)
            if k == "west":
                west(t, tier)
            else:
                east(t, 0, tier)
            pts = snap_frames(t.rows, t.pins)
            low = min(r["box"][1] for r in t.rows)
            high = max(r["box"][3] for r in t.rows)
            length = round(high - low, 5)
            rows, pins = move(t.rows, pts, -low if k == "west" else high, 0, 3 if k == "west" else 1)
            depth = max(r["box"][3] for r in rows)
            items[k] = Unit(k, length, depth, rows, pins, "acute" if k == "west" else "inpatient")
    return seed, items
