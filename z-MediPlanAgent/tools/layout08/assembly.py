"""A slicing tree of service regions. Every join creates its own public interface."""

from .cells import Block, area, total


def staff(z, rng):
    """Partition protected services by team, then balance opposite cuts about each access."""
    rooms = sorted(z.back, key=lambda r: (r.group, r.kind == "waste_handling", r.kind))
    roles = [r for r in z.roles if r != "patient"]
    host = "returnway"
    if not rooms and not roles:
        return
    count = max(1, round(len(rooms) / 9))
    depth = rng.choice((4500, 4800, 5000))
    batches = [
        rooms[round(i * len(rooms) / count) : round((i + 1) * len(rooms) / count)] for i in range(count)
    ]
    gallery = 2800 if count > 1 else 0
    parts = []
    xpos = 0
    for i, group in enumerate(batches):
        banks = [[], []]
        for row in group:
            index = int(total(banks[0]) > total(banks[1]))
            banks[index].append(row)
        length = max([sum(round(area(r) / depth) for r in b) for b in banks] + [2400])
        passage = 3100
        part = Block(depth * 2 + passage, length, host)
        for j, bank in enumerate(banks):
            y = 0
            for r in bank:
                h = round(area(r) / depth)
                part.put(r.id, (depth + passage) * j, y, depth, h)
                part.links.append((host, r.node))
                y += h
        part.put(host, depth, 0, passage, length)
        parts.append(part)
    width = sum(p.width for p in parts)
    height = max(p.height for p in parts)
    node = Block(width, gallery + height, host, names={host: "后勤内廊"})
    if gallery:
        node.put(host, 0, 0, width, gallery)
    targets = [round((count - 1) * (i + 1) / (len(roles) + 1)) for i in range(len(roles))]
    if len(roles) == 2 and count >= 2:
        targets = [0, count - 1]
    for i, part in enumerate(parts):
        attached = [r for r, j in zip(roles, targets) if j == i]
        if attached:
            w = 3200
            mid = part.width // 2
            top = part.height
            if len(attached) > 1:
                part.put(host, mid - w, top, w * 2, 2400)
                top += 2400
            for j, r in enumerate(attached):
                part.entrance(z.roles[r], r, mid - len(attached) * w // 2 + j * w, top, w, 3300, True)
            part.height = top + 3300
        node.place(part, xpos, gallery)
        node.links.pop()  # the pieces form a single access-controlled region
        node.height = max(node.height, gallery + part.height)
        xpos += part.width
    return node


def forecourt(z, rng):
    """Place interfaces on either side of the entrance with a shared arrival space."""
    banks = [[], []]
    for r in sorted(z.plaza, key=lambda r: r.kind == "pharmacy"):
        banks[int(r.kind != "registration")].append(r)
    if rng.random() < 0.5:
        banks.reverse()
    h = rng.choice((4500, 5000, 5200))
    w = 4800
    lengths = [sum(round(area(r) / h) for r in b) for b in banks]
    span = sum(lengths) + w
    p = Block(span, h + 3900, "foyer", names={"foyer": "门诊大厅"})
    p.put("foyer", 0, h, span, 3900)
    p.entrance(z.roles["patient"], "patient", lengths[0], 0, w, h, False)
    for i, bank in enumerate(banks):
        x = 0 if i == 0 else lengths[0] + w
        for r in bank[::-1] if i == 0 else bank:
            width = round(area(r) / h)
            p.put(r.id, x, 0, width, h)
            p.links.append((p.host, r.node))
            x += width
    return p


def pair(a, b, key, parallel, depth):
    if parallel:
        node = Block(a.width + b.width, depth + max(a.height, b.height), key)
        node.put(key, 0, 0, node.width, depth)
        node.place(a, 0, depth)
        node.place(b, a.width, depth)
    else:
        node = Block(a.height + b.height + depth, max(a.width, b.width), key)
        node.put(key, a.height, 0, depth, node.height)
        node.place(a, 0, 0, 1)
        node.place(b, a.height + depth, 0, 3)
    node.names[key] = "共享前厅" if depth > 4000 else "分区通道"
    return node


def combine(z, chosen, rng, bias=0):
    root = forecourt(z, rng)
    back = staff(z, rng)
    blocks = list(chosen) + ([back] if back else [])
    rng.shuffle(blocks)
    steps = []
    while len(blocks) > 1:
        # Merge neighboring regions. A new join can face across or along the preceding cut.
        a, b = blocks[:2]
        parallel = rng.random() < bias and all(not p.host.startswith("joint") for p in (a, b))
        key = "joint" + str(len(steps))
        depth = rng.choice([3500, 3900, 4400])
        group = pair(a, b, key, parallel, depth)
        steps.append([a.host, b.host, "side" if parallel else "face", depth])
        blocks = blocks[2:] + [group]
    block = blocks[0]
    spans = [
        (a, c)
        for k, (a, b, c, d) in block.parts
        if (k == block.host or k.startswith("brief:" + block.host + ":")) and b == 0
    ]
    a, c = max(spans, key=lambda s: s[1] - s[0])
    shift = (a + c - root.width) // 2
    # A broad interface may be received off axis to approach the patient anchor.
    if c - a >= root.width:
        shift = rng.randint(a, c - root.width)
    root.place(block, -shift, root.height)
    root.note = dict(joins=steps, cells={p.host: p.note for p in chosen})
    return root
