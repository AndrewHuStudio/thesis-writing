"""Non-dominated multi-face service units, dimensions in decimetres."""

from math import ceil
from .packing import bounds, chains, distribute, Conflict
from .assembly import turn, move


def distinct(options):
    seen = set()
    result = []
    for w, h, boxes in options:
        key = (w, h, tuple(sorted((k, tuple(r)) for k, r in boxes.items())))
        if key not in seen:
            seen.add(key)
            result.append((w, h, boxes))
    return result


def banks(rooms, keys, depth):
    ranges = []
    for k in keys:
        span = bounds(rooms[k], depth)
        if not span:
            return
        low, high = span
        if rooms[k]["kind"] in ("registration", "pharmacy_counter"):
            low = max(low, 35)
        if low > high:
            return
        ranges.append((low, high))
    return sum(a for a, b in ranges), sum(b for a, b in ranges), ranges


def options(p, hub, direct, depth):
    rooms = p["rooms"]
    name = hub["name"]
    waiting = rooms.get(name)
    parts = chains(hub["rooms"], direct)

    # Partition by required area, keeping direct work links on one face.
    def area(keys):
        return sum(rooms[k]["area"] for k in keys)

    ranked = sorted(parts, key=area, reverse=True)
    candidates = {}
    for head in [[], *ranked[:3]]:
        rows = [[], []]
        for chunk in ranked:
            if chunk != head:
                min(rows, key=area).extend(chunk)
        if not rows[0]:
            continue
        for pair in (rows, [rows[0] + rows[1], []]):
            if len(pair[0]) > 9:
                continue
            for deep in sorted({36, 40, 44, 48, 52, 56, 60, 65, 70, round(depth * 10)}):
                specs = [banks(rooms, row, deep) if row else (0, 500, []) for row in pair]
                if not all(specs):
                    continue
                low = max(32, *[s[0] for s in specs])
                high = min(s[1] for s in specs)
                if high < low:
                    continue
                for gap in range(32, 119, 3):
                    if head:
                        tip = banks(rooms, head, deep)
                        if not tip or not tip[0] <= gap <= tip[1]:
                            continue
                    limits = (30, 500)
                    if waiting:
                        clear = (gap - 2) / 10
                        if clear < waiting["short"]:
                            continue
                        limits = (
                            ceil(10 * max(waiting["short"], (waiting["area"] + 0.35) / clear)) + 2,
                            int(10 * min(waiting["cap"] / clear, clear * 4.5)) + 2,
                        )
                    if not limits:
                        continue
                    width = max(low, limits[0])
                    if width > min(high, limits[1]):
                        continue
                    offset = deep if head else 0
                    height = deep * (1 + bool(pair[1])) + gap
                    span = width + offset
                    cost = span * height + abs(deep - depth * 10) * width * 0.6
                    key = (bool(head), bool(pair[1]), round(span / 35))
                    if key in candidates and cost >= candidates[key][0]:
                        continue
                    boxes = {name: [offset, deep, span, deep + gap]}
                    for side, row in enumerate(pair):
                        if not row:
                            continue
                        x = offset
                        y = 0 if side == 0 else deep + gap
                        for k, w in zip(row, distribute(width, specs[side][2])):
                            boxes[k] = [x, y, x + w, y + deep]
                            x += w
                    if head:
                        y = deep
                        for k, h in zip(head, distribute(gap, tip[2])):
                            boxes[k] = [0, y, offset, y + h]
                            y += h
                    candidates[key] = cost, span, height, boxes
    if not candidates:
        raise Conflict("no simultaneous frontage; split service or change hub", name, *hub["rooms"])
    chosen = {}
    for key, value in sorted(candidates.items(), key=lambda item: item[1][0]):
        kind = key[:2]
        if kind not in chosen or (len(chosen[kind]) < 2 and value[0] < 1.28 * chosen[kind][0][0]):
            chosen.setdefault(kind, []).append(value)
    result = []
    for family in chosen.values():
        for cost, w, h, boxes in family:
            for i in range(4):
                a, b, c, d = turn((0, 0, w, h), i)
                rotated = {k: move(turn(r, i), -a, -b) for k, r in boxes.items()}
                result.append((c - a, d - b, rotated))
    return result
