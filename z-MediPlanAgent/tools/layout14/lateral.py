"""An alternative department with a side lounge, through route and a deep consultation bay."""

from itertools import product

from tools.layout12.compose import passage, placed


def stores(g, w, top, rail, key, stitched, step):
    """The end return admits doors to two shallow rooms, with the remaining three facing the cross rail."""
    from .wards import snap

    x = w - 7.5
    edge = w - 2.7
    back = key + "-return"
    rows = [passage(back, "物资支廊", (edge, top, w, top + 5.7), zone="back")]
    for j, kind in enumerate(["sterile_supply", "storage"]):
        rows.append(
            placed(g[kind][0], (x, top + 2.85 * j, edge, top + 2.85 * (j + 1)), via=back, zone="back")
        )
    a = snap((x - 2.4) / 2, step)
    for kind, left, right in [
        ("office", 0, a),
        ("staff_support", a, x - 2.4),
        ("waste_handling", x - 2.4, x),
    ]:
        item = g[kind][0]
        height = 5.7
        if not stitched:
            height = snap(item["target"] / (right - left - 0.16) + 0.16, step)
        rows.append(placed(item, (left, top, right, top + height), via=rail, zone="back"))
    return rows


def lateral(g, frame, index, stitch):
    clinics = g["consultation"]
    pairs, odd = divmod(len(clinics), 2)
    w, c = frame["width"], frame["consultation"]
    d = 4.8
    f = frame["front"]
    hall = g["hall"][0]
    key = f"u{index}"
    rail = key + "-work"
    visit = key + "-visit"
    first = 3.15
    head = first + (11.7 if odd else 9.9)
    cut = head - c * odd
    depth = head + pairs * c
    top = depth + 2.7
    rear = stores(g, w, top, rail, key, stitch, frame["step"])
    levels = [0, 5.4, head, head + 2 * c, depth]
    levels.append(min([top + 5.7] + [r["box"][3] for r in rear if r.get("via") == rail]))
    pins = list(product([0, f, w], levels)) if frame["step"] else []
    rows = [
        passage(rail, "医护工作廊", (0, depth, w, top), zone="back"),
        passage(key + "-side", "医护内廊", (f + d, 0, w, depth), zone="back"),
        passage(visit, "诊疗通廊", (d, 0, f, depth)),
        placed(hall, (0, first, d, cut), axis=1, sign=1, zone="public"),
    ]
    rows.extend(rear)

    def put(r, x, y, v):
        rows.append(placed(r, (x, y, x + d, v), via=visit, zone="clinical"))

    put(g["triage"][0], 0, 0, first)
    put(g["toilet"][0], f, 0, first)
    # Triage and tests share the approach to the lounge. The lounge is a destination,
    # never a mandatory through-route for a staff member entering a consultation.
    mid = (first + head) / 2
    put(g["examination"][0], f, first, mid)
    put(g["treatment"][0], f, mid, head)
    if odd:
        put(clinics[-1], 0, cut, head)
    for i in range(pairs):
        for j, x in enumerate([0, f]):
            put(clinics[2 * i + j], x, head + i * c, head + (i + 1) * c)
    for row in rows:
        row.update(unit=hall["id"], typology="lateral")
    return rows, pins
