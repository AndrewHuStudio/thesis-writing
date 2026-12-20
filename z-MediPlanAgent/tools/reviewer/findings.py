"""Locate design warnings on measured paths. All intersections precede coordinate rotation."""

from itertools import combinations

import shapely as sh


def findings(entries, routes, rooms, exposure, straight, xy, *, polygons=None):
    issues = []
    boxes = polygons if polygons is not None else {k: sh.box(*r["box"]) for k, r in rooms.items()}
    lines = {t["id"]: sh.LineString(t["points"]) for t in routes}

    def emit(code, title, guidance, owner, geometry, spaces=(), trips=(), gates=(), severity="warning"):
        parts = []

        def add(g):
            if g.is_empty:
                return
            if hasattr(g, "geoms"):
                for child in g.geoms:
                    add(child)
            else:
                coords = g.exterior.coords if g.geom_type == "Polygon" else g.coords
                parts.append({"type": g.geom_type, "points": xy(coords)})

        add(geometry)
        if not parts:
            raise ValueError(f"Missing evidence for {code}")
        xs, ys = zip(*(pt for piece in parts for pt in piece["points"]))
        issues.append(dict(
            id=f"{code}/{len(issues)+1}", code=code, severity=severity, owner=owner, title=title,
            suggestion=guidance, roomIds=sorted(set(spaces)), routeIds=[t["id"] for t in trips],
            entryIds=sorted(gates), geometry=parts, bounds=[min(xs), min(ys), max(xs), max(ys)],
        ))

    for t in routes:
        if t["role"] not in ("staff", "waste"):
            continue
        staff = t["role"] == "staff"

        def sensitive(r):
            if staff:
                return r["kind"] == "hall"
            return r["kind"] in ("hall", "vestibule", "lobby") or (
                r["kind"] == "corridor" and r.get("zone") != "back"
            )

        affected = sorted({k for k in t["roomIds"] if sensitive(rooms[k])})
        if affected:
            segment = lines[t["id"]].intersection(sh.union_all([boxes[k] for k in affected]))
            emit("staff_wait" if staff else "waste_public",
                 "医护穿越候诊区" if staff else "污物进入公共区",
                 "调整医护入口或后场通道，复核候诊区穿行。" if staff else "核对污物收集点与独立外运通道。",
                 "layout" if staff else "topology", segment, affected, [t])

    clean = [t for t in routes if t["role"] == "logistics"]
    for dirty in (t for t in routes if t["role"] == "waste"):
        # One finding per waste journey, consistent with Layout18 clean_pairs.
        line = lines[dirty["id"]]
        hits = [t for t in clean if lines[t["id"]].intersects(line)]
        if hits:
            contact = line.intersection(sh.union_all([lines[t["id"]] for t in hits]))
            spaces = [k for k, box in boxes.items() if box.intersects(contact)]
            emit("clean_soiled_contact", "洁污路径相交或共线", "复核交接点，比较独立通道或分时组织。",
                 "topology", contact, spaces, [dirty, *hits])

    for a, b in combinations(sorted(entries), 2):
        x, y = entries[a], entries[b]
        roles = {x["role"], y["role"]}
        if x["point"] != y["point"]:
            continue
        urgent = "waste" in roles and bool(roles & {"emergency", "ambulance"})
        if len(roles) < 2:
            continue
        related = [t for t in routes if {a, b}.intersection(t["entryIds"])]
        emit("emergency_waste_gate" if urgent else "shared_gate",
             "急诊与污物共用场地入口" if urgent else "多类流线共用场地入口",
             "核实出入口条件，优先核对急救到达与污物外运能否分开。" if urgent else "核实入口是否允许共用及错峰条件。",
             "topology", sh.Point(x["point"]), [x["first"], y["first"]], related, [a, b],
             "warning" if urgent else "notice")

    for code, label in (("missing", "诊室无外窗"), ("obstructed", "诊室窗外 6 m 内受遮挡")):
        for k in exposure[code]:
            emit("window_" + code, label, "检查诊室朝向及外墙位置，另行复核采光。",
                 "layout", boxes[k], [k], severity="notice")
    if straight["m"] > 45:
        line = sh.LineString(straight["line"])
        emit("continuous_street", "连续直廊超过研究提示值 45 m", "复核分段导向及沿线服务点。",
             "layout", line, [k for k, box in boxes.items() if box.intersects(line)], severity="notice")
    return issues
