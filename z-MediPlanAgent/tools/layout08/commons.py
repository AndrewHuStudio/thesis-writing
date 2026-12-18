"""Fit the arrival space against the reachable faces of independently generated subtrees."""

from .assembly import pair, forecourt, staff
from .cells import Block
from .support import infill


def opening(block):
    return max(
        (
            (a, c)
            for k, (a, b, c, d) in block.parts
            if b == 0 and (k == block.host or k.startswith("brief:" + block.host + ":"))
        ),
        key=lambda t: t[1] - t[0],
    )


def grow(z, chosen, rng):
    leaves = list(chosen)
    rng.shuffle(leaves)
    joins = []
    # Subdivide recursively until the remaining interfaces fit around a common foyer.
    while len(leaves) > 3:
        index = len(joins)
        a, b = leaves[:2]
        group = pair(a, b, "joint" + str(index), False, rng.choice((3200, 3600, 4000)))
        joins.append((a.host, b.host, group.host))
        leaves = leaves[2:] + [group]
    protected = staff(z, rng)
    if len(leaves) == 1:
        leaves.append(protected)
        protected = None
    rear = leaves.pop() if len(leaves) == 3 else None
    trunk = forecourt(z, rng)
    # Frontage, depth and service cut adjust to hall contact and lobby occupancy.
    h = trunk.height - 3900
    occupants = []
    for i, p in enumerate(leaves):
        if not p:
            continue
        a, b = opening(p)
        if i:
            a, b = p.width - b, p.width - a
        offset = max(-3000, h + 2200 - b)
        if a > h + 5500:
            offset = h + 3300 - a
        occupants.append((i, p, offset))
    work = 2700 if rear and protected else 0
    w = max(trunk.width, rear.width + work if rear else 0)
    depth = max(
        [h + 3600]
        + [y + ((p.width - opening(p)[1]) if i else opening(p)[0]) + 2450 for i, p, y in occupants]
    )
    offset = (w - trunk.width) // 2
    # Keep patient entrance and public functions on the exposed edge.
    block = Block(w, depth, "foyer")
    trunk.parts = [r for r in trunk.parts if r[0] != "foyer"]
    block.place(trunk, offset, 0)
    block.links.pop()
    block.put("foyer", 0, h, w, depth - h)
    for i, p, y in occupants:
        block.place(p, w if i else -p.height, y, 3 if i else 1)
    side = rng.choice((0, 1))
    if rear:
        start = w - rear.width if side else 0
        block.place(rear, start, depth)
    if protected:
        if rear:
            width = w - rear.width
            u = 0 if side else rear.width
            end = depth + rear.height
            # The protected connector descends to the public threshold. Adjacent clinical
            # circulation may open into it independently, without granting patient access.
            block.names["work_link"] = "医护通道"
            block.put("work_link", u, depth, width, rear.height)
            block.links.append(("work_link", "foyer"))
            if infill(block, z, occupants, rear, rng):
                block.links.append(("returnway", "work_link"))
                block.note.update(
                    joins=joins,
                    cells={p.host: p.note for p in chosen},
                    foyer=[w, depth - h],
                    sides=[p.host for _, p, _ in occupants],
                    head=rear.host,
                )
                return block
            a, b = opening(protected)
            x = u + (width - a - b) // 2
            if b - a > width:
                x = max(u + width - b, min(u - a, (w - protected.width) // 2))
            for i, p, y in occupants:
                if x < 0 and i == 0 or x + protected.width > w and i == 1:
                    if y + p.width > end:
                        return
            block.place(protected, x, end)
            block.links[-1] = ("returnway", "work_link")
        else:
            a, b = opening(protected)
            x = (w - a - b) // 2
            if x < 0 or x + protected.width > w:
                # Push the support edge back until both adjoining envelopes have cleared it.
                y = max([depth] + [start + p.width for i, p, start in occupants])
                if y - depth >= 2000:
                    block.names["work_link"] = "医护通道"
                    block.put("work_link", w // 2 - 1600, depth, 3200, y - depth)
                    block.links.append(("work_link", "foyer"))
                    block.place(protected, x, y)
                    block.links[-1] = ("returnway", "work_link")
                elif y > depth:
                    return
                else:
                    block.place(protected, x, depth)
            else:
                block.place(protected, x, depth)
    block.note = dict(
        joins=joins,
        cells={p.host: p.note for p in chosen},
        foyer=[w, depth - h],
        sides=[p.host for _, p, _ in occupants],
        head=rear.host if rear else None,
    )
    return block
