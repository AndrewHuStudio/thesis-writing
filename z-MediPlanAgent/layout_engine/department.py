"""Local clinical unit options in decimetres. Entrance at x=0; no site coordinates."""

from itertools import product
from .packing import chains, distribute, Conflict
from .units import unit
from .clinical_access import connect, verify
from .openings import prepare, common
from .openings import join_with_clearance


def banks(p, keys, branch, front):
    """Keep each requested work chain on one face. Try both single and double loading."""
    care = p["care"]
    local = care | dict(chains=[pair for pair in care["chains"] if pair[0] in keys])
    rooms = {k: p["rooms"][k] for k in keys}
    if front:
        local = local | dict(lobby_side="start", lobby_doors=front)
    q = p | dict(rooms=rooms, care=local)
    services = list(dict.fromkeys(r["service"] for r in rooms.values()))
    depths = [(d, d) for d in range(34, 105, 4)]
    depths += [(d, d + t) for d in range(38, 83, 6) for t in (10, 22, 34)]
    options = []
    for pair, load in product(depths, ["both", "front"]):
        if load == "front" and pair[0] != pair[1]:
            continue
        try:
            length, _, (rows, sizes, quality, _) = unit(q, services, pair, load)
        except Conflict:
            continue
        if not all(k in [row[0] for row in rows if row] for k in front):
            continue
        height = pair[0] + branch + (pair[1] if load == "both" else 0)
        rects = {}
        for row, y, d in zip(rows, [0, pair[0] + branch], pair):
            x = 0
            if not row:
                continue
            for k, w in zip(row, distribute(length, [sizes[k] for k in row])):
                rects[k] = (x, y, x + w, y + d)
                x += w
        score = quality + length * height / 420 + abs(length - height) * 0.13
        options.append((score, length, height, rects, (0, pair[0], length, pair[0] + branch)))
    return sorted(options, key=lambda t: t[0])


def shapes(p, services, branch, front=(), network="flexible"):
    """Generate local alternatives without splitting a work chain or inventing room IDs."""
    keys = [k for k, r in p["rooms"].items() if r["service"] in services]
    pairs = [e for e in p["care"]["chains"] if e[0] in keys]
    groups = chains(keys, pairs)
    partitions = []
    if network != "fork":
        partitions.append([keys])
    if len(groups) >= 3 and network != "single":
        for order in (groups, sorted(groups, key=lambda g: -sum(p["rooms"][k]["area"] for k in g))):
            bins = [[], []]
            for group in order:
                dest = min(bins, key=lambda b: sum(p["rooms"][k]["area"] for k in b))
                dest.extend(group)
            if bins not in partitions:
                partitions.append(bins)
    result = []
    tag = "+".join(services)
    for parts in partitions:
        sets = [banks(p, part, branch, [k for k in front if k in part]) for part in parts]
        if len(parts) == 2:
            sets = [v[:4] for v in sets]
        for choice in product(*sets):
            fork = len(parts) > 1
            offset = branch if fork else 0
            boxes, access, links = {}, {}, []
            entry = "$junction:" + tag if fork else "$clinic:" + tag + "-0"
            y = 0
            for i, (_, width, height, rooms, hall) in enumerate(choice):
                lane = "$clinic:" + tag + "-" + str(i)
                for k, (x, b, u, v) in (rooms | {lane: hall}).items():
                    boxes[k] = (x + offset, y + b, u + offset, y + v)
                access.update({k: lane for k in rooms})
                if fork:
                    links.append([entry, lane])
                y += height
            if fork:
                # Limit the cross hall to the active frontages. A waiting room or counter
                # opens to this space directly, never via another consultation room.
                for k in front:
                    access[k] = entry
                faces = [r for k, r in boxes.items() if k in front or k.startswith("$clinic:")]
                lo = min(r[1] for r in faces)
                hi = max(r[3] for r in faces)
                boxes[entry] = (0, lo, branch, hi)
            width = max(r[2] for r in boxes.values())
            score = sum(v[0] for v in choice) + offset * y / 420
            result.append(
                dict(
                    width=width,
                    height=y,
                    boxes=boxes,
                    access=access,
                    links=links,
                    entry=entry,
                    score=score,
                    services=services,
                )
            )
    if not result:
        raise Conflict("unit: no feasible frontage or depth", tag, front, pairs, network)
    return sorted(result, key=lambda r: r["score"])


def materialize(p, boxes, access, links):
    kinds = {k: "room" if k in access else "hall" if k == "$hall" else "corridor" for k in boxes}
    names = {
        k: (
            p["rooms"][k]["name"]
            if k in access
            else (
                "入口大厅"
                if k == "$hall"
                else (
                    "公共街"
                    if k.startswith("$street")
                    else "科内分配厅" if k.startswith("$junction") else "诊廊"
                )
            )
        )
        for k in boxes
    }
    groups = {
        k: (
            p["rooms"][k]["service"]
            if k in access
            else "public" if k.startswith(("$street", "$hall")) else k
        )
        for k in boxes
    }
    return dict(
        boxes=boxes,
        kinds=kinds,
        names=names,
        groups=groups,
        access=access,
        links=links,
        campus=True,
        parts=[],
        courts=[],
        nodes={},
    )


def openings(p, o, plan, pitch):
    footprint, fit, join = prepare(p, o, plan, pitch, None)
    for a, b in plan["links"]:
        wall = common(plan["boxes"][a], plan["boxes"][b])
        if not wall:
            raise Conflict("broken interface", a, b)
        join_with_clearance(join, a, b, "open", min(3.2, wall[3] - wall[2] - 0.4))
    connect(p, o["care"], plan, fit, join)
    return footprint, fit


def prototype(p, services, front, network, limit=None):
    from shapely import box, union_all
    from .boundaries import column_audit, INTERIOR

    for s in shapes(p, services, 28, front, network):
        if limit and s["width"] > limit * 10:
            continue
        plan = materialize(
            p, {k: [v / 10 for v in r] for k, r in s["boxes"].items()}, s["access"], s["links"]
        )
        try:
            openings(p, dict(care=p["care"]), plan, 7.8)
        except Conflict:
            continue
        if verify(p, p["care"], plan) or column_audit(plan)["door_hits"]:
            continue
        posts = union_all([box(x - 0.18, y - 0.18, x + 0.18, y + 0.18) for x, y in plan["columns"]])
        if all(
            r["area"] <= box(*plan["boxes"][k]).buffer(-INTERIOR).difference(posts).area <= r["cap"]
            for k, r in p["rooms"].items()
        ):
            plan["entry"] = s["entry"]
            return plan
    raise Conflict("no valid local plan", services, network, limit)
