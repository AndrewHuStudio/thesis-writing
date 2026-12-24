"""Opt-in planning targets. No alteration of the original room register or capacity evidence."""

from math import ceil
from .validation import fingerprint

VERSION = "programme-area/1"


def rule(r):
    if "activity" in r and "range_m2" in r:
        from .brief_grid import minimum

        return minimum(r)
    name = r["name"]
    count = r["places"]
    # Conservative protection for devices and operations lacking equipment schedules.
    protected = (
        "CT",
        "DR",
        "摄片",
        "楼梯",
        "梯",
        "设备机房",
        "配电",
        "消防控制",
        "输液",
        "观察",
        "洗消",
        "检验",
        "采血1",
        "采血2",
        "配液",
        "无障碍",
        "卫生间",
        "超声",
        "取药",
    )
    wait = any(t in name for t in ("等候", "候诊"))
    if wait:
        # Concept furniture screen, not a code minimum: a .6 x .8 seat plus a
        # share of a 1.5 m circulation aisle. No reduction of seats or companions.
        return max(r["short"] ** 2, 0.6 * (0.8 + 1.5) * count), "候诊座位与通行带假设"
    if count > 1 or any(t in name for t in protected):
        return r["area"], "设备或多工位资料不足，保留原功能余量"
    if any(t in name for t in ("诊室", "随访", "心电", "治疗", "处置", "换药", "清创", "检查", "采血")):
        return max(r["short"] ** 2, 3.2 * 3.8), "诊疗操作面假设，须结合设备核实"
    return r["short"] ** 2, "保留原题短边，需再验家具"


def policy(p):
    return dict(
        version=VERSION,
        source=fingerprint(p),
        rooms={
            k: dict(target=r["area"], count=r["places"], minimum=round(rule(r)[0], 4), basis=rule(r)[1])
            for k, r in p["rooms"].items()
        },
        lobby=dict(
            target=p["brief"]["lobby"],
            occupants=p["brief"]["occupants"],
            minimum=ceil(p["brief"]["occupants"] * 0.7 * 1.2 + 3 * 2.4),
            basis="到达人数不变，站位 0.7×1.2 m 加 3×2.4 m 门前通行区的概念假设，未核排队设备与无障碍回转",
        ),
    )


def effective(p, record):
    if record != policy(p):
        raise ValueError("area profile or original capacity changed")
    rooms = {
        k: r | dict(area=record["rooms"][k]["minimum"], programme_target=r["area"], cap=p["gross"][1])
        for k, r in p["rooms"].items()
    }
    return p | dict(rooms=rooms, brief=p["brief"] | dict(lobby=record["lobby"]["minimum"]))


def allocate(p, g, s, c, record):
    """After graph construction, express room targets, hard short sides and equipment reserves separately."""
    q = effective(p, record)
    main = next(e["a"] for e in g["relations"] if e["type"] == "interface" and e["b"] == "@main")
    sizes = s | q["rooms"]
    for k, r in list(sizes.items()):
        if k in q["rooms"]:
            continue
        target = p["brief"]["lobby"] if k == main else r["area"]
        width = 3.5 if k == main else min(r["short"], 3)
        low = max(width**2, q["brief"]["lobby"]) if k == main else width**2
        sizes[k] = r | dict(area=low, programme_target=target, short=width, cap=p["gross"][1])
    return q, sizes


def deviations(p, areas, main):
    record = policy(p)
    out = {}
    for k, info in (record["rooms"] | {main: record["lobby"]}).items():
        actual = areas[k]
        out[k] = info | dict(
            actual=actual,
            difference=round(actual - info["target"], 3),
            operational_screen=actual >= info["minimum"] - 0.001,
            capacity_verified=False,
        )
    return out


def preferences(m, rects, g, sizes, c, singles, review, main):
    """Break ties by functional contacts, bay compatibility and programme targets."""
    costs = []

    def residual(expr, lim=1000000):
        v = m.new_int_var(0, lim, "offset")
        m.add_abs_equality(v, expr)
        return v

    pitch = round(c["pitch"] * 10)
    for k, r in rects.items():
        if k not in sizes:
            continue
        spec = sizes[k]
        if "programme_target" not in spec:
            continue
        spans = [r[j + 2] - r[j] for j in (0, 1)]
        # Half-bay divisions are choices. Columns are independently checked later.
        for width in spans:
            n = m.new_int_var(1, 100, "modules")
            costs.append(3 * residual(2 * width - n * pitch))
        area = m.new_int_var(0, ceil(100 * spec["cap"]), "net target")
        m.add_multiplication_equality(area, [z - 2 for z in spans])
        dev = residual(area - round(100 * spec["programme_target"]))
        unit = m.new_int_var(0, 100000, "area deviation")
        m.add_division_equality(unit, dev, 100)
        costs.append(unit)
    for a, b in c["near"]:
        a, b = singles.get(a, a), singles.get(b, b)
        if a in rects and b in rects:
            for j in range(2):
                costs.append(residual(sum(rects[a][j::2]) - sum(rects[b][j::2])))
    rooms = {
        k: rects[singles.get(n["group"], n["group"])] if n["group"] not in {"public", "back"} else rects[k]
        for k, n in g["nodes"].items()
    }
    for entry in review:
        if entry["action"] != "prefer":
            continue
        a, b = [main if entry[k] == "FOY" else entry[k] for k in ("a", "b")]
        if a not in rooms or b not in rooms or rooms[a] is rooms[b]:
            continue
        # A possible group frontage is only a preference: this never creates a patient door.
        x, y = rooms[a], rooms[b]
        flags = []
        for i in range(4):
            j = 1 - i % 2
            flag = m.new_bool_var("optional face")
            m.add(x[i] == y[(i + 2) % 4]).only_enforce_if(flag)
            m.add(x[j + 2] >= y[j] + 18).only_enforce_if(flag)
            m.add(y[j + 2] >= x[j] + 18).only_enforce_if(flag)
            flags.append(flag)
        m.add_at_most_one(flags)
        costs.append(entry.get("frontage_weight", 120) * (1 - sum(flags)))
    if c.get("brief09"):
        from .brief_grid import lines

        costs.extend(lines(m, rects, c))
    if costs:
        m.minimize(sum(costs))
