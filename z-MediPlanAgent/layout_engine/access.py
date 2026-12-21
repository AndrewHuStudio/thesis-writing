"""Only extend a room face when an explicit second door has no other solution."""


def extend(part, requested, link):
    ids = set(part["owners"]) & set(requested)
    if not ids:
        return part
    a = part["boxes"]
    w, h = part["width"], part["height"]
    sides = [[a[k] for k in ids if a[k][1] == 0], [a[k] for k in ids if a[k][3] == h]]
    # Meet the existing hub via the nearer end. Bound each branch at its last served room.
    right = sum(w - min(r[0] for r in s) for s in sides if s) < sum(max(r[2] for r in s) for s in sides if s)
    x = 0 if right else link
    y = link if sides[0] else 0
    boxes = {k: [l + x, b + y, u + x, t + y] for k, (l, b, u, t) in a.items()}
    hub = part["hubs"][-1 if right else 0]
    end = w if right else 0
    extra = "$landing:" + part["group"]
    boxes[extra] = [end, boxes[hub][1], end + link, boxes[hub][3]]
    for i, s in enumerate(sides):
        if not s:
            continue
        key = str(i) + ":" + part["group"]
        bottom = y + h if i else 0
        l, r = (min(b[0] for b in s), w + link) if right else (0, max(b[2] for b in s) + link)
        boxes["$bay:" + key] = [l, bottom, r, bottom + link]
        lo, hi = (boxes[hub][3], bottom) if i else (link, boxes[hub][1])
        boxes["$turn:" + key] = [end, lo, end + link, hi]
    return part | dict(
        width=round(w + link, 2),
        height=round(h + y + (link if sides[1] else 0), 2),
        boxes={k: [round(v, 3) for v in b] for k, b in boxes.items()},
        hubs=part["hubs"] + [extra],
        work_link=link,
    )
