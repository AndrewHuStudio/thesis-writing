"""Place circulation and service galleries, then build doors at geometric interfaces."""

from .site import validate, site_frame, assign
from .packing import pack, Conflict


def geometry(project, org, parts, frame):
    boxes, kinds, names, owners, access = {}, {}, {}, {}, {}
    lane, street, ymax = frame["lane"], frame["street"], frame["trunk"]
    _, world = site_frame(project, org)

    def xy(x, y):
        return world(frame["centre"] + x, frame["start"] + y)

    def add(key, name, kind, x, y, b, t, group=None):
        (x, y), (b, t) = xy(x, y), xy(b, t)
        boxes[key] = [round(v, 4) for v in (min(x, b), min(y, t), max(x, b), max(y, t))]
        names[key] = name
        kinds[key] = kind
        if group is not None:
            owners[key] = group

    half = street / 2
    lobby_end = round(3.2 + (project.get("minimum_lobby", 40) + 1) / (street - 0.2) + 0.2, 2)
    lobby_end = min(lobby_end, ymax - 2.8)
    add("$vest", "入口门厅", "public", -half, 0, half, 3.2)
    add("$hall", "门诊大厅", "public", -half, 3.2, half, lobby_end)
    add("$street", "公共通廊", "public", -half, lobby_end, half, ymax)
    add("$back", "后勤联络", "staff", -half, ymax, half, ymax + lane)
    parts = {p["group"]: p for p in parts}
    for side in frame["stacks"]:
        previous = 0
        for i, g in enumerate(side):
            part = parts[g]
            sign, y = frame["loc"][g]
            origin = sign * half
            w, h = part["width"], part["height"]

            def place(k, label, kind, left, bottom, right, top, owner=None):
                add(k, label, kind, origin + sign * left, y + bottom, origin + sign * right, y + top, owner)

            place("$rear:" + g, "医护通道", "staff", 0, -lane, max(previous, w) + lane, 0)
            previous = w
            place(
                "$end:" + g,
                "分流前室" if g in frame["entries"] else "工作通道",
                "cross" if g in frame["entries"] else "staff",
                w,
                0,
                w + lane,
                h,
            )
            if i + 1 == len(side):
                place("$last:" + g, "后场通道", "staff", 0, h, w + lane, h + lane)
            for k, rect in part["boxes"].items():
                room = project["rooms"].get(k)
                kind = "room" if k in part["owners"] else "public"
                place(k, room["name"] if room else k, kind, *rect, owner=g)
            access.update(part["owners"])
    return dict(
        boxes=boxes,
        names=names,
        kinds=kinds,
        groups=owners,
        access=access,
        frame=frame,
        parts=list(parts.values()),
    )


def solve(project, org, *, street=4.5, pitch=7.8, depth=4.8, weight=1, previous=None, editable=None):
    from .openings import detail

    validate(project, org)
    lane = 2.1
    sizes, _ = site_frame(project, org)
    limit = sizes[0] - street - lane - 0.34
    if not 3.6 <= street <= 7.2 or not 6 <= pitch <= 9 or not 3.2 <= depth <= 6.3 or not 0 <= weight <= 8:
        raise Conflict("invalid layout controls")
    if previous:
        frame = previous["frame"]
        old = {p["group"]: p for p in previous["parts"]}
        if editable not in old:
            raise Conflict("unknown editable group", editable)
        pitch = previous["pitch"]
    parts = []
    for group in org["groups"]:
        g = group["name"]
        if previous and g != editable:
            parts.append(old[g])
            continue
        target = (old[g]["width"], old[g]["height"]) if previous else None
        # Search on the full site first; a wide group may share a side with narrower neighbours.
        part = pack(
            project["rooms"], group, org["direct"], limit, target=target, depth_hint=depth, compact=weight
        )
        parts.append(part)
    if not previous:
        try:
            frame = assign(project, org, parts, street, lane, weight)
        except Conflict:
            # Repartition the room faces before searching asymmetric left/right allocations.
            compact = [
                pack(project["rooms"], g, org["direct"], limit, depth_hint=depth, compact=12)
                for g in org["groups"]
            ]
            try:
                parts = compact
                frame = assign(project, org, parts, street, lane, weight)
            except Conflict:
                usable = sizes[0] - street - 0.34 - 2 * lane
                half = usable / 2
                reduced = {}
                for g, item in zip(org["groups"], compact):
                    if item["width"] > half:
                        try:
                            reduced[g["name"]] = pack(
                                project["rooms"], g, org["direct"], half, depth_hint=depth, compact=8
                            )
                        except Conflict:
                            continue
                parts = [reduced.get(p["group"], p) for p in compact]
                frame = assign(project, org, parts, street, lane, weight)
    plan = geometry(project, org, parts, frame)
    detail(project, org, plan, pitch, previous)
    return plan
