"""Place circulation and service galleries, then build doors at geometric interfaces."""

from .site import validate, site_frame, assign
from .packing import pack, Conflict
from .flow import orient
from .openings import BACK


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
                gap = round(ymax - y - h, 4)
                if gap > lane:
                    place("$return:" + g, "后场联络", "staff", 0, h + lane, lane, h + lane + gap)
            back = set()
            for hub in reversed(part["hubs"]):
                if (
                    hub in project["rooms"]
                    or g in frame["entries"]
                    or any(
                        project["rooms"][k]["kind"] not in BACK for k, h in part["owners"].items() if h == hub
                    )
                ):
                    break
                back.add(hub)
            for k, rect in part["boxes"].items():
                room = project["rooms"].get(k)
                kind = "room" if k in part["owners"] else ("staff" if k in back else "public")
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


def solve(project, org, **controls):
    from .openings import resolve_exterior

    if "secondary" in org:
        from .assembly import assemble

        return assemble(project, org, **controls)
    return resolve_exterior(project, axis_plan(project, org, **controls))


def axis_plan(project, org, *, street=4.5, pitch=7.8, depth=4.8, weight=1, previous=None, editable=None):
    from .openings import detail

    validate(project, org)
    lane = 2.1
    if not 3.6 <= street <= 7.2 or not 6 <= pitch <= 9 or not 3.2 <= depth <= 6.3 or not 0 <= weight <= 8:
        raise Conflict("invalid layout controls")
    if previous:
        frame = previous["frame"]
        old = {p["group"]: p for p in previous["parts"]}
        if editable not in old:
            raise Conflict("unknown editable group", editable)
        pitch = previous["pitch"]
    if previous:
        parts = []
        for group in org["groups"]:
            g = group["name"]
            if g != editable:
                parts.append(old[g])
                continue
            target = old[g]["width"], old[g]["height"]
            p = pack(
                project["rooms"],
                group,
                org["direct"],
                target[0],
                target=target,
                depth_hint=depth,
                compact=weight,
            )
            parts.append(orient(project, p, org["direct"]))
    else:
        parts, frame = site_search(project, org, street, lane, depth, weight)
        for part in parts:
            orient(project, part, org["direct"])
    plan = geometry(project, org, parts, frame)
    # Keep a local redesign on its protected grid. A new grid may shift to clear a doorway.
    for adjust in [0] if previous else [0, -0.25, 0.25, -0.5, 0.5]:
        if not 6 <= pitch + adjust <= 9:
            continue
        try:
            detail(project, org, plan, round(pitch + adjust, 3), previous)
            return plan
        except Conflict as exc:
            if exc.code not in ("column or opening conflict", "no exterior interface"):
                raise
            failure = exc
    raise failure


def site_search(project, org, street, lane, depth, weight, precheck=False):
    sizes, _ = site_frame(project, org)
    usable = sizes[0] - street - 0.34 - 2 * lane
    limit = usable if len(org["groups"]) > 1 else usable + lane
    if limit < 3:
        raise Conflict("no usable width")

    def trial(group, maximum, compact):
        return pack(project["rooms"], group, org["direct"], maximum, depth_hint=depth, compact=compact)

    for penalty in dict.fromkeys([weight, 12]):
        parts = [trial(g, limit, penalty) for g in org["groups"]]
        try:
            return parts, assign(project, org, parts, street, lane, weight, precheck)
        except Conflict as exc:
            if exc.code != "combined size exceeds buildable area; regroup or change approach":
                raise
    # Constrain the larger wings first and retry an asymmetric split where needed.
    for span in sorted(
        {usable / 2, *[usable - p["width"] for p in parts if usable * 0.5 < p["width"] < usable * 0.77]},
        reverse=True,
    ):
        changed = False
        for j, group in enumerate(org["groups"]):
            if parts[j]["width"] <= span:
                continue
            try:
                candidate = trial(group, span, 8)
            except Conflict:
                continue
            parts[j] = candidate
            changed = True
        if changed:
            try:
                return parts, assign(project, org, parts, street, lane, weight, precheck)
            except Conflict:
                pass
    raise Conflict(
        "当前求解未排入场地。按两侧分别累加组团进深，每组另加2.1米。两侧各取最大面宽，和不得超过",
        round(usable, 1),
        *[f"{p['group']} {p['width']}×{p['height']}" for p in parts],
    )
