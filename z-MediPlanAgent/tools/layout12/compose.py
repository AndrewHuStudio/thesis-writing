"""Build frontage, shared public core and clinical neighbourhoods before site placement."""

from collections import defaultdict
from math import sqrt

from tools.layout10.partition import instances

from .banks import divide, pocket
from .program import evidence

T = 0.16
DESK = {"nurse_station", "triage", "service"}
FRONT = {"registration", "pharmacy", "pharmacy_counter"}
SUPPORT = {
    "staff_support",
    "office",
    "waste_handling",
    "storage",
    "sterile_supply",
    "medication_preparation",
    "equipment_room",
    "building_services",
}


def placed(r, bounds, **extra):
    return {**r, "box": [round(x, 6) for x in bounds], **extra}


def passage(key, name, bounds, kind="corridor", zone="public"):
    x, y, u, v = bounds
    if min(u - x, v - y) < 1.5:
        raise ValueError("Unusable passage: " + key)
    net = round((u - x - T) * (v - y - T), 5)
    return placed(
        {
            "id": key,
            "group": "交通",
            "name": name,
            "kind": kind,
            "target": None if kind == "corridor" else net,
        },
        bounds,
        zone=zone,
    )


def transform(rooms, dx=0, dy=0, turn=0, flip=False):
    def pt(x, y):
        if flip:
            y = -y
        for _ in range(turn):
            x, y = -y, x
        return x + dx, y + dy

    out = []
    for r in rooms:
        a, b = pt(*r["box"][:2])
        c, d = pt(*r["box"][2:])
        out.append(placed(r, (min(a, c), min(b, d), max(a, c), max(b, d))))
    return out


def departments(case, variant):
    rows = case["schedule"]
    flat = instances(rows)
    units = defaultdict(list)
    lobby, cores = [], []
    halls = [r for r in flat if r["kind"] == "hall"]
    assigned = {k: u["hall"] for u in case["project"].get("waiting_units", []) for k in u["serves"]}
    predictions = case.get("prediction", {}).get("pairs", [])
    for i, edge in enumerate(predictions):
        for h in halls:
            if h["id"] not in (edge["a"], edge["b"]):
                continue
            other = edge["b"] if edge["a"] == h["id"] else edge["a"]
            for r in flat:
                if r["id"] == other and r["group"] == h["group"]:
                    r.setdefault("model_rank", (i + 1) / (len(predictions) + 1))
    for r, spec in zip(flat, (v for v in rows for _ in range(v["count"])), strict=True):
        r["mindim"] = spec.get("mindim", 2.2 if r["kind"] not in DESK else 2.0)
        if r["kind"] == "hall":
            continue
        if r["kind"] in FRONT:
            lobby.append(r)
        elif r["kind"] == "vertical_core":
            cores.append(r)
        else:
            hid = assigned.get(spec.get("key"))
            options = (
                [h for h in halls if h["id"] == hid]
                if hid
                else [h for h in halls if h["group"] == r["group"]]
            )
            if hid and not options:
                raise ValueError("Unresolved waiting service " + hid)
            dest = min(options or halls, key=lambda h: len(units[h["id"]]))
            units[dest["id"]].append(r)
    refs = evidence(case["brief"]["use_priors"])
    arrival = refs.get("arrival", {}).get("patient", {})
    public = 2 if arrival.get("near", {}).get("vertical_core", 0) >= 0.5 else 1
    lobby += cores[:public]
    for r in cores[public:]:
        dest = min(halls, key=lambda h: (h["group"] != r["group"], len(units[h["id"]])))
        units[dest["id"]].append(r)
    focus = case.get("intent", {}).get("focus")
    halls.sort(key=lambda h: (h["group"] != focus, -len(units[h["id"]])))
    if variant % 2:
        halls[1:] = halls[1:][::-1]
    for a, b in case.get("intent", {}).get("near", []):
        source = next((h for h in halls if h["group"] == a), None)
        dest = next((h for h in halls if h["group"] == b), None)
        if source and dest and source != dest:
            halls.remove(dest)
            halls.insert(halls.index(source) + 1, dest)
    return lobby, [(h, units[h["id"]]) for h in halls]


def clinic(hall, body, refs, variant, index, compact=False):
    key = f"u{index}"
    support = [r for r in body if r["kind"] in SUPPORT]
    main = [r for r in body if r["kind"] not in SUPPORT]
    minimum = 0
    if support:
        max_depth = min(q["target"] / q["mindim"] for q in support)
        minimum = sum(q["target"] for q in support) / max_depth + T * len(support) + 0.01
    head = pocket(main, hall, refs, variant, minimum) if compact else None
    left, right = head[0] if head else divide(main, refs, variant)
    l, r = left[1], right[1]
    length = max(left[2], right[2])
    if length < 3:
        raise ValueError("No workable clinical bank")
    capacity = max(hall["minimum_seats"], 1)
    permitted = hall["target"] / (3.06 + ((capacity + 1) // 2) * 0.67 - T)
    desired = 4.28 if variant % 4 == 3 else max(4.85, sqrt(hall["target"] / 1.8))
    ledge = min(6.9, permitted, desired) + T
    wait = hall["target"] / (ledge - T) + T
    if length - wait < 2.4 and hall["target"] / (length - T) >= 4.2:
        wait = length
        ledge = hall["target"] / (length - T) + T
    if 0 < length - wait < 2.4:
        wait = length - 2.4
        ledge = hall["target"] / (wait - T) + T
    start = 0
    rooms = []
    if head:
        _, wait, sides, waiting_span = head
        start = wait
        length += wait
        ledge = max(3.27, minimum - l - r)
        k = sides[0][1]
        rooms.append(
            placed(hall, (k, 0, k + waiting_span, wait), zone="waiting", unit=key, arrangement="pocket")
        )
        for x, (stack, depth) in zip((0, k + waiting_span), sides):
            y = 0
            for q in stack:
                end = y + q["target"] / (depth - T) + T
                rooms.append(placed(q, (x, y, x + depth, end), via=hall["id"], unit=key))
                y = end
    else:
        rooms.append(placed(hall, (l, 0, l + ledge, wait), zone="waiting", unit=key))
    w = l + ledge + r
    lane = key + "-branch"
    if wait < length:
        rooms.append(passage(lane, "诊疗支廊", (l, wait, l + ledge, length)))
    for x, (bank, depth, _) in [(0, left), (l + ledge, right)]:
        y = start
        for q in bank:
            end = y + q["target"] / (depth - T) + T
            via = hall["id"] if min(end, wait) - y >= (end - y) / 2 else lane
            rooms.append(placed(q, (x, y, x + depth, end), via=via, unit=key))
            y = end
    rail = key + "-rail"
    rear = length + 2.65
    rooms.append(passage(rail, "医护工作廊", (0, length, w, rear), zone="back"))
    if support:
        support.sort(key=lambda q: (q["kind"] == "waste_handling", q["kind"] != "sterile_supply"))
        if variant % 2:
            support.reverse()
        total = sum(q["target"] for q in support)
        span = min(w, total / max(q["mindim"] for q in support) + len(support) * T)
        depth = total / (span - len(support) * T)
        cursor = (w - span) / 2
        for q in support:
            end = cursor + q["target"] / depth + T
            rooms.append(placed(q, (cursor, rear, end, rear + depth + T), via=rail, unit=key, zone="staff"))
            cursor = end
    return rooms, round(w, 6), round(length, 6)


def front_house(case, rows, variant):
    """Face the arrival hall with real counter rooms, not a widened corridor."""
    cores = [r for r in rows if r["kind"] == "vertical_core"]
    a = [r for r in rows if r["kind"] == "registration"] + cores
    b = sorted([r for r in rows if r["kind"].startswith("pharmacy")], key=lambda r: r["kind"] == "pharmacy")
    if variant % 2:
        a, b = b, a
    min_area = case["project"]["lobby_min"]
    sides = []
    length = max(5.65, sqrt(min_area * 1.16) + T)
    for side in (a, b):
        if not side:
            sides.append((side, 0, 0))
            continue
        total = sum(q["target"] for q in side)
        dmax = min(q["target"] / max(q["mindim"], 3.18) for q in side)
        dmin = max(
            max(q["mindim"] for q in side), 4.0 if any(q["kind"] == "pharmacy" for q in side) else 3.25
        )
        dmin = min(dmax, dmin)
        span = total / min(dmax, 5.95) + T * len(side)
        length = max(length, span)
        sides.append((side, total, dmin))
    width = max(6.35, min_area / (length - T) + T + 0.1, length * 0.59)
    rooms = [
        passage(
            "lobby",
            "门诊大厅" if case["brief"]["clinics"] > 4 else "接待与共享等候",
            (-width / 2, 0, width / 2, length),
            "lobby",
        )
    ]
    for sign, (side, total, dmin) in zip((-1, 1), sides):
        dist = 0
        depth = max(total / (length - len(side) * T), dmin)
        for q in side:
            extent = q["target"] / depth + T
            x = sign * (width / 2 + depth + T)
            rooms.append(
                placed(
                    q,
                    (min(x, sign * width / 2), dist, max(x, sign * width / 2), dist + extent),
                    via="lobby",
                    zone="service",
                )
            )
            dist += extent
    if case["brief"]["clinics"] >= 9 and not case.get("direct_entry"):
        rooms.append(passage("windlock", "入口门斗", (-2.55, length, 2.55, length + 3.3), "vestibule"))
    return rooms


def row(units, slot=None):
    """Work lanes shared across two suites, or an open court with a rear crossing."""
    rooms, cursor = [], 0.0
    for i, (body, span, length) in enumerate(units):
        if i and slot and i == slot[0]:
            cursor += slot[1]
        elif i:
            other = units[i - 1][2]
            far = max(other, length) + 2.65
            rooms.append(
                passage(
                    f"service-{body[0]['unit']}", "工作内街", (cursor, 0, cursor + 2.65, far), zone="back"
                )
            )
            cursor += 2.65
        rooms += transform(body, cursor)
        cursor += span
    return rooms, cursor


def compose(case, form, variant=0, reserve=None, slot=None):
    if form not in {"forum", "street", "court", "elbow", "cross", "gallery", "pocket"}:
        raise ValueError("Unknown public network " + form)
    refs = evidence(case["brief"]["use_priors"])
    services, groups = departments(case, variant)
    units = [
        clinic(
            h,
            rows,
            refs,
            variant if variant >= 2 else (i + variant) % 2,
            i,
            form == "pocket" or (form == "court" and i % 2 == 0),
        )
        for i, (h, rows) in enumerate(groups)
    ]
    if form == "pocket" and not any(b[0][0].get("arrangement") for b in units):
        raise ValueError("No usable flanking work stations for broadened waiting")
    if form in {"gallery", "pocket"}:
        return gallery(case, units, services, variant)
    front = front_house(case, services, variant)
    left = min(r["box"][0] for r in front)
    right = max(r["box"][2] for r in front)
    n = len(units)
    if form == "cross" and n >= 2:
        return cross(units, front, left, right)
    cut = n if form == "street" else min(n, max(1, (n + 1) // 2 + (form == "court")))
    if n >= 5 and variant >= 2:
        if form == "forum":
            cut = min(n, cut + 1)
        elif form == "elbow":
            cut = max(1, cut - 1)
    if form == "elbow":
        cut = max(1, n // 2)
    upper = units[:cut]
    upper = upper[1::2][::-1] + upper[::2]
    north, w = row(upper, slot)
    rest = units[cut:]
    split = 0 if form == "elbow" else (len(rest) + variant % 2) // 2
    west, ww = row(rest[:split])
    east, ew = row(rest[split:])
    start = (right + ew + left - ww - w) / 2
    if form == "elbow":
        start = left
    if variant >= 2 and form == "forum":
        start = left - ww if variant % 2 else right + ew - w
    street = 4.4 if n > 2 else 3.75
    a, b = min(start, left - ww), max(start + w, right + ew)
    field = [passage("circulation:main", "医疗主街" if n > 1 else "接待前厅", (a, -street, b, 0))]
    if form == "court" and n > 1:
        # Two accessible public paths around an explicitly reserved planted void.
        cw, ch = reserve or (max(6, min(19, w * 0.31)), 6.5)
        cw += 0.8
        ch += 0.8
        if cw + 7.2 > b - a:
            raise ValueError("Insufficient clear sides to retained court")
        x = max(a + 3.6, min(b - cw - 3.6, -cw / 2))
        field[0] = passage(
            "circulation:main",
            "入口分流厅",
            (min(x - 3.6, left - ww), -street, max(x + cw + 3.6, right + ew), 0),
        )
        field.extend(
            [
                passage("garden:left", "西侧回廊", (x - 3.6, 0, x, ch)),
                passage("garden:right", "东侧回廊", (x + cw, 0, x + cw + 3.6, ch)),
                passage(
                    "garden:gallery",
                    "庭院候诊街",
                    (min(start, x - 3.6), ch, max(start + w, x + cw + 3.6), ch + 3.65),
                ),
            ]
        )
        north = transform(north, 0, ch + 3.65)
    return [
        *field,
        *transform(north, start),
        *transform(front, 0, -street, flip=True),
        *transform(west, left - ww, -street, flip=True),
        *transform(east, right, -street, flip=True),
    ]


def cross(units, front, left, right):
    """Turn two waiting suites towards the ends of a transverse hospital street."""
    am = 4.65
    north, width = row(units[2:])
    lo, hi = min(left, -width / 2), max(right, width / 2)
    spine = passage("circulation:main", "医疗主街", (lo, -am, hi, 0))
    result = [spine, *transform(front, 0, -am, flip=True), *transform(north, -width / 2)]
    for i, (body, span, _) in enumerate(units[:2]):
        hall = body[0]["box"]
        offset = (hall[0] + hall[2]) / 2
        if i:
            part = transform(body, hi, offset - am / 2, turn=3)
        else:
            part = transform(body, lo, -offset - am / 2, turn=1)
        part[0].update(cross_turn=3 if i else 1)
        result += part
    return result


def gallery(case, units, services, variant):
    """Side-by-side service windows facing a shared transverse reception and waiting zone.

    The same hall touches several waiting entrances. Flanking clinic wings, when
    present, are served by the continuation of the reception, not through a room.
    """
    a = [r for r in services if r["kind"] == "registration"]
    b = [r for r in services if r["kind"] in {"pharmacy_counter", "pharmacy"}]
    b.sort(key=lambda r: r["kind"] == "pharmacy")
    a += [r for r in services if r["kind"] == "vertical_core"]
    if variant % 2:
        a, b = b, a
    out = []
    wind = case["brief"]["clinics"] > 7
    span = 5.35
    extent = []
    for side, sign in ((a, -1), (b, 1)):
        total = sum(q["target"] for q in side)
        limit = min((q["target"] / max(3.24, q["mindim"]) for q in side), default=5)
        depth = min(limit, max(4.2, sqrt(total / len(side) * 1.1))) if side else 0
        xpos = span / 2
        for r in side:
            next_x = xpos + r["target"] / depth + T
            out.append(
                placed(
                    r,
                    (min(xpos * sign, next_x * sign), -depth - T, max(xpos * sign, next_x * sign), 0),
                    via="lobby",
                    zone="service",
                )
            )
            xpos = next_x
        extent.append(xpos * sign)
    left, right = extent
    if wind:
        out.append(passage("windlock", "入口门斗", (-span / 2, -4.3, span / 2, 0), "vestibule"))
    gap = max(6.95, case["project"]["lobby_min"] / (right - left - T) + T + 0.12)
    out.append(passage("lobby", "门诊综合服务厅", (left, 0, right, gap), "lobby"))
    out[-1]["cross_turn"] = 2
    cut = len(units) if len(units) <= 4 else (len(units) + 3) // 2
    upper = units[:cut]
    bank, width = row(upper[1::2][::-1] + upper[::2])
    start = (right + left - width) / 2
    out.extend(transform(bank, start, gap))
    extra = units[cut:]
    w, ew = row(extra[: len(extra) // 2])
    e, ee = row(extra[len(extra) // 2 :])
    out.extend(transform(w, left - ew, flip=True))
    out.extend(transform(e, right, flip=True))
    lo, hi = min(start, left - ew), max(start + width, right + ee)
    if left - lo > 1.75:
        out.append(passage("street:west", "西翼门诊街", (lo, 0, left, gap)))
    if hi - right > 1.75:
        out.append(passage("street:east", "东翼门诊街", (right, 0, hi, gap)))
    return out
