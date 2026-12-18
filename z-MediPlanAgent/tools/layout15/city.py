"""Assemble a short arrival court, working pharmacy, diagnostic frontage and offset streets."""

from collections import defaultdict
from math import ceil

from tools.layout12.compose import passage
from tools.layout14.city import move

from .links import prefer_connected
from .partition import bound, room, snap, strip, ward


def centre(c, groups, w, h):
    front, work = groups["front"]
    counter = snap(bound(front["desired"] / 5.65 + 0.16, 3.9, 5.4))
    dep = snap(bound(work["desired"] / (w - counter - 2.86) + 0.16, 5.55, 7.2))
    split = w + counter
    # The pharmacy working face steps into the collection bay. Keep clear the return route.
    recess = snap(bound(h - 4.8, 1.2, 2.55))
    dep = max(4.35, dep - recess)
    collection = -h + recess
    high = 2 * w - 2.7
    y = -h - dep
    store = y - 2.7
    rows = [
        dict(passage("lobby", "门诊大厅", (0, -h, split, 0), "lobby"), axis=1, sign=1),
        dict(
            passage("pickup", "取药等候" if c["pharmacy"] else "咨询等候", (split, collection, 2 * w, 0)),
            axis=1,
            sign=1,
        ),
        passage("work", "受控工作通道", (high, y, 2 * w, collection), zone="back"),
        passage("drugrail", "收发通道", (w, store, 2 * w, y), zone="back"),
        room(front, (w, y, split, -h), "lobby"),
        room(work, (split, y, high, collection), "drugrail" if c["pharmacy"] else "pickup", c["pharmacy"]),
    ]
    stairs, lift, reg, *guide = groups["entry"]
    step = snap(w * 0.56)
    regw = snap(bound(reg["desired"] / 5.25 + 0.16, 3.45, w - step - 3.3))
    base = -h - 5.55
    jamb, entry_end = 4.65, step
    if guide:
        jamb = 3.9
        step = max(9.6, step)
        entry_end = step - 2.7
        regw = min(regw, w - step - 3.15)
        rows.append(room(guide[0], (entry_end, base, step, -h), "lobby"))
    rows.extend(
        [
            room(stairs, (0, base, jamb, -h), "lobby"),
            dict(passage("windlock", "入口门厅", (jamb, base, entry_end, -h), "vestibule"), axis=1, sign=-1),
            room(reg, (step, base, step + regw, -h), "lobby"),
            room(lift, (step + regw, base, w, -h), "lobby"),
        ]
    )
    tasks = groups["store"]
    _, parts = strip(tasks, w, [2.7, 3.15, 3.6, 4.2, 4.65, 5.25, 5.85, 6.3])
    if not parts:
        raise ValueError("Store frontage")
    x = w
    for s, (b, t) in zip(tasks, parts):
        rows.append(room(s, (x, store - t, x + b, store), "drugrail", True))
        x += b
    pins = [(x, j) for x in (0, snap(w * 0.56), w, split, 2 * w) for j in (0, -h)]
    pins.extend((x, base) for x in (0, step, w))
    pins.extend((x, y) for x in (split, 2 * w))
    pins.extend((x, store - min(t for _, t in parts)) for x in (w, split, 2 * w))
    return rows, pins


def community(tasks, w, via):
    best = None
    for t in [5.55, 6, 6.45, 6.9, 7.35] if via == "tests" else [4.8, 5.1, 5.55, 6]:
        loss, parts = strip(tasks, w, [t])
        if parts and (best is None or loss < best[0]):
            best = loss, parts
    if best is None:
        raise ValueError("Service capacity " + via)
    x = 0
    rooms = []
    for s, (b, t) in zip(tasks, best[1]):
        rooms.append(room(s, (x, 0, x + b, t), via))
        x += b
    return rooms, [(x, y) for x in (0, w) for y in (0, t)] + [(rooms[0]["box"][2], t)]


def assemble(c, pitch, form):
    if form not in {"fold", "court", "bay", "cross", "linked"}:
        raise ValueError("Unknown arrangement")
    bygroup = defaultdict(list)
    sectors = defaultdict(list)
    for s in c["schedule"]:
        bygroup[s["group"]].append(s)
        sectors[s["sector"]].append(s)
    w = 2 * pitch
    n = c["brief"]["clinics"]
    h = snap(bound(5.85 + n * 0.06, 6.6, 9))
    h = max(h, snap((c["project"]["lobby_min"] + 4) / (w + 3.5) + 0.31))
    if h > 9.45:
        raise ValueError("Lobby requires additional service centre")
    if c["compact"]:
        # A stand-alone clinic shares its public and clinical support. One arrival bay is enough.
        g = next(iter(c["departments"]))
        rooms, pins = ward(g, bygroup[g], w, form == "bay")
        left, right, register = sectors["entry"]
        front = snap(w * 0.56)
        level = -5.4
        y = level - 5.1
        rooms.extend(
            [
                dict(passage("lobby", "门诊大厅", (0, level, w, 0), "lobby"), axis=1, sign=1),
                room(left, (0, y, 4.65, level), "lobby"),
                dict(passage("windlock", "入口门厅", (4.65, y, front, level), "vestibule"), axis=1, sign=-1),
                room(register, (front, y, front + 3.6, level), "lobby"),
                room(right, (front + 3.6, y, w, level), "lobby"),
            ]
        )
        pins.extend((x, t) for x in [0, front, w] for t in (y, level))
        c["centres"] = [{"group": g, "slot": 0, "side": 1, "waiting": "inner" if form == "bay" else "mouth"}]
        return rooms, pins
    rows, pins = centre(c, sectors, w, h)
    names = list(c["departments"])
    access = [a for a in c["project"]["layout_site"]["entrance_anchors"] if a.get("groups")]
    secondary = {g for a in access for g in a["groups"]}
    names.sort(key=lambda g: (g in secondary, not c.get("specialties", {}).get(g), -c["departments"][g]))
    if form in ("bay", "cross"):
        names.reverse()
    services = [k for k in sectors if k == "tests" or k.startswith("relay")]
    courts = int(form == "court")
    count = max(2 + len(services), ceil((len(names) + 2 + len(services) + courts) / 2))

    direction = 1 if form in {"bay", "court"} else -1
    order = [0, 1] + [
        i if side > 0 else 1 - i for i in range(2, count + 1) for side in [direction, -direction]
    ][: count - 2]
    fixed = {i: s for i, s in zip(order[2:], services)}
    slots = [(i, 1) for i in order] + [(i, -1) for i in order[2:] if i not in fixed]
    units = {}
    if courts:
        units[(1, 1)] = "garden"
        slots.remove((1, 1))
    for loc, g in zip(slots, names, strict=False):
        units[loc] = g
    if len(names) > len(slots):
        raise ValueError("Site capacity")
    centres = []
    parts = []
    for j, i in enumerate(order):
        x = i * w
        a, b = -h, 0
        if i not in (0, 1):
            rank = i - 1 if i > 0 else -i
            service = fixed.get(i)
            node = rank % 2 == 0 or (rank > 1 and service and service.startswith("relay"))
            width = snap(bound(3.45 + 0.014 * n, 3.6, 4.5))
            high = rank % 4 == 3
            if not node:
                if high:
                    a = -width
                else:
                    # The return street must meet the collection bay along its full width.
                    a = rows[1]["box"][1] if i == 2 else -h
                    b = a + width
            via = service or (
                "street:west" if i == min(order) else "street:east" if i == max(order) else f"link{i}"
            )
            if service:
                items, p = community(sectors[service], w, service)
                # A street may also carry an exterior specialty entrance.
                if i in (min(order), max(order)):
                    via = "street:west" if i < 0 else "street:east"
                    for r in items:
                        r["via"] = via
                part, ps = move(items, p, x, a, flip=True)
                rows.extend(part)
                pins.extend(ps)
            route = passage(
                via, "区域服务厅" if node else "医疗主街", (x, a, x + w, b), "lobby" if node else "corridor"
            )
            if node:
                route.update(axis=1, sign=1)
            rows.append(route)
        for sign in (1, -1):
            g = units.get((i, sign))
            if not g:
                continue
            if g == "garden":
                rows.extend(
                    [
                        passage("court:w", "庭院西廊", (x, b, x + 2.85, b + 13.2)),
                        passage("court:e", "庭院东廊", (x + w - 2.85, b, x + w, b + 13.2)),
                        passage("garden:gallery", "花园连廊", (x, b + 13.2, x + w, b + 16.2)),
                    ]
                )
                pins.extend((x + t, b + m) for t in [0, w] for m in [0, 6.6, 13.2])
                continue
            variant = form == "bay" or (form in ("court", "cross") and j % 2 == 1)
            items, p = ward(g, bygroup[g], w, variant)
            part, ps = move(items, p, x, b if sign == 1 else a, flip=sign == -1)
            parts.append((i, sign, part, ps))
            centres.append({"group": g, "slot": i, "side": sign, "waiting": "inner" if variant else "mouth"})
    ordered = prefer_connected(parts, w) if form == "linked" else ((r, p) for i, s, r, p in parts)
    for part, ps in ordered:
        rows.extend(part)
        pins.extend(ps)
    c["centres"] = centres
    # On shared seams keep one bearing point for both sides, never two nearly coincident posts.
    shared = []
    for x, y in pins:
        if not any(abs(x - u) < 0.001 and abs(y - v) < 1.35 for u, v in shared):
            shared.append((x, y))
    return rows, shared
