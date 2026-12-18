"""Transverse public concourse with two perpendicular neighbourhood streets."""

from itertools import product
from math import ceil

from tools.layout12.compose import passage

from .city import frontage, move
from .lateral import lateral
from .wards import inventory, ward


def twin(case, frame, stitched):
    w, f, step = frame["width"], frame["front"], frame["step"]
    n = len(case["departments"])
    k = len(case["centres"])
    if n < 5:
        raise ValueError("Insufficient programme for two wings")
    # Reserve a short service front, with at most two facing clinic rows between the hinges.
    count = min(5, max(3, n // 3))
    sides = n - (2 * count - 3)
    h = round(max(6.9, ceil((case["project"]["lobby_min"] / (2 * w - 0.16) + 0.2) / 0.15) * 0.15), 6)
    width = count * w
    stores = inventory(case)
    rows, pins = [], []
    groups = [g for z in case["centres"] for g in z["groups"]]
    primary = case["centres"][0]["groups"]
    west = [
        g
        for a in case["project"]["layout_site"]["entrance_anchors"]
        if a["point"][0] <= 0
        for g in a.get("groups", [])
        if g in groups
    ]
    east = [
        g
        for a in case["project"]["layout_site"]["entrance_anchors"]
        if a["point"][0] > 0
        for g in a.get("groups", [])
        if g in groups
    ]
    groups.sort(key=lambda g: (g in west + east, g not in primary))

    def add(block, *args, **kw):
        rooms, pts = move(*block, *args, **kw)
        rows.extend(rooms)
        pins.extend(pts)

    def clinic(g, style):
        j = list(case["departments"]).index(g)
        if style == "lateral" and case["departments"][g] >= 6:
            return lateral(stores[g], frame, j, stitched)
        return ward(stores[g], frame, j, style, stitched)

    def channel(key, label, rect, kind="corridor", axis=1):
        rows.append(dict(passage(key, label, rect, kind), axis=axis, sign=1))

    mid = (count - 2) // 2
    tech = mid + 2
    channel("lobby", "门诊大厅", (mid * w, -h, mid * w + 2 * w, 0), "lobby")
    add(frontage(stores["综合服务"], frame, "lobby", primary=True), mid * w, -h)
    for i in sorted(range(count), key=lambda i: abs(i - mid - 0.5)):
        x = i * w
        add(clinic(groups.pop(0), "front"), x, 0)
        if i not in [mid, mid + 1]:
            key = f"link{i}"
            channel(key, "医技共享厅" if i == tech else "公共联系廊", (x, -h, x + w, 0))
            if i == tech:
                add(frontage(stores["共享医技"], frame, key, med=True), x, -h)
            else:
                add(clinic(groups.pop(0), "lateral"), x, -h, flip=True)
                if step:
                    pins.extend(product([x, x + f, x + w], [-h - 5.4]))
        if step:
            pins.extend(product([x, x + f, x + w], [-h, 0]))
    wing = 6.3
    for left in [True, False]:
        num = sides // 2 if left else len(groups)
        fixed = west if left else east
        group_order = sorted(groups, key=lambda g: (g not in fixed, g in east if left else False))
        items = group_order[:num]
        for g in items:
            groups.remove(g)
        centers = [j for j in range(1, k) if (j % 2 == 0) == left]
        assignments = items[:]
        for j in centers:
            assignments.insert(len(assignments) // 2, j)
        length = len(assignments)
        bottom = -h - w * ((length - 1) // 2) + (0 if left else -0.75)
        x = -wing if left else width + wing
        for i, s in enumerate(assignments):
            y = bottom + i * w
            key = ("street:west" if left else "street:east") if i == 0 else f"secondary{int(left)}_{i}"
            service = isinstance(s, int)
            if service:
                key = "hub" + str(s)
            channel(
                key,
                "区域服务厅" + str(s) if service else "分区联络廊",
                (x if left else width, y, 0 if left else x, y + w),
                "lobby" if service else "corridor",
                0,
            )
            block = frontage(stores["区域" + str(s)], frame, key) if service else clinic(s, "lateral")
            add(block, x, y if left else y + w, turn=1 if left else 3, flip=service)
            if step:
                inner = 0 if left else width
                for offset in [0, f if left else w - f, w]:
                    proposed = y + offset
                    # The inner column line belongs to the primary hall. Share the nearest pier
                    # at a junction rather than forcing the return wing onto the public doors.
                    if not any(abs(a - inner) < 1e-5 and abs(b - proposed) < 3.15 for a, b in pins):
                        pins.append((inner, proposed))
        if step:
            # Where the side concourse projects past the service front, the inner return
            # can otherwise span an entire end bay beyond the last service pier.
            from itertools import pairwise

            line = sorted({round(y, 6) for u, y in pins if abs(u - inner) < 1e-5})
            for lo, hi in pairwise(line):
                if hi - lo > 10 and bottom <= lo + 0.0001 and hi <= bottom + length * w + 0.0001:
                    pins.append((inner, (lo + hi) / 2))
    return rows, sorted({(round(x, 6), round(y, 6)) for x, y in pins})
