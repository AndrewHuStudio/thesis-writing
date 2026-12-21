"""Grow connected components by matching actual exposed interfaces, in decimetres."""

from dataclasses import dataclass
from math import ceil, sqrt, dist
from .packing import Conflict, pack
from .site import validate, site_frame


def modules(p, o, depth, weight):
    validate(p, o)
    if set(o["secondary"]) - p["rooms"].keys():
        raise Conflict(
            "secondary only accepts exact room IDs for extra staff doors. Remove group names or unsupported IDs",
            *sorted(set(o["secondary"]) - p["rooms"].keys()),
        )
    limit = max(site_frame(p, o)[0]) - 1.5
    from .openings import common

    out = {}
    for g in o["groups"]:
        part = pack(p["rooms"], g, o["direct"], limit, depth_hint=depth, compact=weight)
        for k, h in part["owners"].items():
            if p["rooms"][k]["kind"] not in ("registration", "pharmacy_counter"):
                continue
            _, _, lo, hi = common(part["boxes"][k], part["boxes"][h])
            if hi - lo < 3.12:
                part = pack(
                    p["rooms"],
                    g | dict(counter_front=32),
                    o["direct"],
                    limit,
                    depth_hint=depth,
                    compact=weight,
                )
                break
        out[g["name"]] = part
    return out


def move(r, x, y):
    a, b, c, d = r
    return a + x, b + y, c + x, d + y


def turn(r, i):
    x, y, u, v = r
    return [(x, y, u, v), (-v, x, -y, u), (-u, -v, -x, -y), (y, -u, v, -x)][i]


@dataclass
class Block:
    name: str
    rect: tuple
    ports: tuple
    rotation: int = 0


def variants(part):
    raw = (0, 0, round(part["width"] * 10), round(part["height"] * 10))
    for i in range(4):
        a, b, c, d = turn(raw, i)
        pts = [move(turn(tuple(round(t * 10) for t in part["boxes"][h]), i), -a, -b) for h in part["hubs"]]
        yield Block(part["group"], (0, 0, c - a, d - b), tuple(pts), i)


def attached(parent, part, link):
    # Mate either end to any outward facing port. Optionally bridge offset portals.
    for side in range(4):
        dim = side % 2
        sign = 1 if side >= 2 else -1
        along = 1 - dim
        edge = parent.rect[side]
        if edge == 0 and side == 1:
            continue
        for port in parent.ports:
            if port[side] != edge:
                continue
            lo, hi = port[along], port[along + 2]
            for child in part:
                if child.rotation % 2 != dim:
                    continue
                opposite = (side + 2) % 4
                face = next(r for r in child.ports if r[opposite] == child.rect[opposite])
                length = child.rect[along + 2]
                for gap in (0, link):
                    starts = [lo - face[along], hi - face[along + 2]]
                    if gap:
                        starts = [lo, hi - length, parent.rect[along], parent.rect[along + 2] - length]
                    for start in dict.fromkeys(starts):
                        if min(start + length, hi) - max(start, lo) < 21:
                            continue
                        shift = [0, 0]
                        shift[dim] = edge + sign * gap - child.rect[opposite]
                        shift[along] = start
                        rect = move(child.rect, *shift)
                        wing = Block(
                            child.name, rect, tuple(move(r, *shift) for r in child.ports), child.rotation
                        )
                        if gap:
                            r = list(rect)
                            r[dim], r[dim + 2] = sorted((edge, edge + gap * sign))
                            yield (wing, Block("$join:" + child.name, tuple(r), (tuple(r),)))
                        else:
                            yield (wing,)


def extension(blocks, extra, w, h):
    a = min(r.rect[0] for r in blocks + extra)
    u = max(r.rect[2] for r in blocks + extra)
    v = max(r.rect[3] for r in blocks + extra)
    if u - a > w or v > h or min(r.rect[1] for r in extra) < 0:
        return
    contact = 0
    for b in blocks:
        for t in extra:
            x, y, z, q = b.rect
            i, j, k, l = t.rect
            dx = min(z, k) - max(x, i)
            dy = min(q, l) - max(y, j)
            if dx > 0 and dy > 0:
                return
            if dx >= 0 and dy >= 0:
                contact += dx + dy
            if (dx > 0 and -18 < dy < 0) or (dy > 0 and -18 < dx < 0):
                return
    return a, u, v, contact


def grow(p, o, parts, order, breadth, link):
    if sorted(order) != sorted(parts) or order[0] != o["first"]:
        raise Conflict("order must list group names exactly once, first arrival first", o["first"], *parts)
    sizes, world = site_frame(p, o)
    w, h = (int(t * 10) - 16 for t in sizes)
    area = max(12, p.get("minimum_lobby", 0)) + 0.4
    span = ceil(sqrt(area) * 10) + 2
    options = []
    for width in (span, round(span * 1.45), round(span * 1.85)):
        height = ceil(area * 100 / (width - 2)) + 2
        r = (0, 0, width, height)
        options.append((0, (Block("$hall", r, (r,)),)))
    for name in order:
        possible = list(variants(parts[name]))
        proposals = {}
        for _, blocks in options:
            for parent in blocks:
                for extra in attached(parent, possible, round(link * 10)):
                    fit = extension(blocks, extra, w, h)
                    if not fit:
                        continue
                    a, u, v, contact = fit
                    state = blocks + extra
                    key = tuple((t.name, t.rect, t.rotation) for t in state)
                    if key in proposals:
                        continue
                    size = (u - a) * v
                    volume = sum((k - i) * (l - j) for i, j, k, l in [b.rect for b in state])
                    waste = sum(
                        (k - i) * (l - j)
                        for i, j, k, l in [b.rect for b in state if b.name.startswith("$join:")]
                    )
                    centers = {
                        b.name: ((b.rect[0] + b.rect[2]) / 2, (b.rect[1] + b.rect[3]) / 2) for b in state
                    }
                    cost = (size - volume) * 0.0025 + waste * 0.005
                    cost += (
                        abs(u - a - v * min(breadth / 50, 1.3)) * 0.15 + max(0, u - a - breadth * 10) * 0.42
                    )
                    cost += abs(centers["$hall"][0] - (a + u) / 2) * 0.12
                    cost += sum(
                        dist(centers[i], centers[j]) * 0.12
                        for i, j in o["near"]
                        if i in centers and j in centers
                    )
                    cost -= contact * 0.06
                    proposals[key] = cost, state
        if not proposals:
            raise Conflict("no attachment within site, try earlier placement or shorter group", name)
        # Keep distinct outlines as well as the lowest-cost complete state.
        options = []
        per = {}
        for pair in sorted(proposals.values(), key=lambda e: e[0]):
            outline = tuple(b.rect for b in pair[1])
            if per.get(outline, 0) >= 1:
                continue
            per[outline] = 1
            options.append(pair)
            if len(options) >= 52:
                break
    for _, blocks in options:
        yield blocks


def materialize(p, o, parts, blocks):
    (w, _), world = site_frame(p, o)
    left = min(b.rect[0] for b in blocks)
    right = max(b.rect[2] for b in blocks)
    hall = blocks[0].rect
    dx = max(0.8 - left / 10, min(w - 0.8 - right / 10, w / 2 - hall[2] / 20))
    boxes, kinds, names, groups, access = {}, {}, {}, {}, {}

    def add(k, r, kind, title, g=None):
        a, b = world(dx + r[0] / 10, 0.8 + r[1] / 10)
        c, d = world(dx + r[2] / 10, 0.8 + r[3] / 10)
        boxes[k] = [round(t, 4) for t in (min(a, c), min(b, d), max(a, c), max(b, d))]
        kinds[k], names[k] = kind, title
        if g:
            groups[k] = g

    for block in blocks:
        g = block.name
        if g not in parts:
            add(
                g, block.rect, "public" if g == "$hall" else "cross", "共享大厅" if g == "$hall" else "联系廊"
            )
            continue
        part = parts[g]
        a, b, _, _ = turn((0, 0, round(part["width"] * 10), round(part["height"] * 10)), block.rotation)
        for k, r in part["boxes"].items():
            rect = move(
                turn(tuple(round(t * 10) for t in r), block.rotation), block.rect[0] - a, block.rect[1] - b
            )
            kind = "room" if k in part["owners"] else "public"
            if k.startswith(("$turn:", "$bay:")):
                kind = "staff"
            add(
                k,
                rect,
                kind,
                p["rooms"]
                .get(k, {})
                .get("name", "工作联系" if kind == "staff" else ("转接" if k.startswith("$") else k)),
                g,
            )
        access.update(part["owners"])
    return dict(
        boxes=boxes,
        kinds=kinds,
        names=names,
        groups=groups,
        access=access,
        parts=list(parts.values()),
        frame=dict(stacks=[b.name for b in blocks], blocks=[vars(b) for b in blocks]),
        assembly=True,
    )


def assemble(p, o, *, order, breadth, link, pitch=7.5, depth=4.8, weight=2, previous=None, editable=None):
    from .openings import detail, resolve_exterior
    from .validation import measure

    validate(p, o)
    if not (
        2.4 <= link <= 5
        and 6 <= pitch <= 9
        and 3.2 <= depth <= 6.3
        and 0 <= weight <= 8
        and 20 <= breadth <= 70
    ):
        raise Conflict("invalid controls")
    if previous:
        parts = {v["group"]: v for v in previous["parts"]}
        from .access import extend

        old = parts[editable]
        width = old.get("work_link", 0)
        sides = sum(k.startswith("$bay:") for k in old["boxes"])
        target = old["width"] - width, old["height"] - width * sides
        g = next(g for g in o["groups"] if g["name"] == editable)
        parts[editable] = pack(
            p["rooms"], g, o["direct"], target[0], target=target, depth_hint=depth, compact=weight
        )
        if width:
            parts[editable] = extend(parts[editable], o["secondary"], width)
            if any(parts[editable][k] != old[k] for k in ("width", "height")):
                raise Conflict("protected local extent")
        layouts = [[Block(**b) for b in previous["frame"]["blocks"]]]
    else:
        parts = modules(p, o, depth, weight)

        def choices():
            from .access import extend

            try:
                yield from grow(p, o, parts, order, breadth, link)
            except Conflict:
                if not o["secondary"]:
                    raise
            if o["secondary"]:
                parts.update({k: extend(t, o["secondary"], link) for k, t in parts.items()})
                yield from grow(p, o, parts, order, breadth, link)

        layouts = choices()
    failure = Conflict("no solution")
    for blocks in layouts:
        plan = materialize(p, o, parts, blocks)
        for delta in [0] if previous else [0, -0.35, 0.35]:
            try:
                detail(p, o, plan, previous["pitch"] if previous else pitch + delta, previous)
                resolve_exterior(p, plan)
                check = measure(p, o, plan)
                if not check["errors"]:
                    return plan
                failure = Conflict("readback", *check["errors"][:3])
            except Conflict as exc:
                failure = exc
                if exc.code in ("disconnected footprint", "no secondary face", "enclosed gap"):
                    break
    raise failure
