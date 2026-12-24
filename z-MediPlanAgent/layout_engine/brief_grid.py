"""Site-aware massing, shared envelope lines and independently checked arrival roles."""

from collections import defaultdict
from math import ceil
from shapely.geometry import box, Point
from .site import approach_face, anchors
from .openings import common


def minimum(r):
    # Functional screening assumptions and explicitly verified clinic minima only.
    k = r["activity"]
    count = r["places"]
    floor = r["short"] ** 2
    if r["kind"] == "hall":
        return max(floor, 1.38 * count), "席位加通行带假设"
    if k in ("治疗", "处置", "换药"):
        return max(10, 12.16, 5 * count), "诊所治疗处置净10㎡，另按操作及人数筛查"
    if k in ("观察", "输液"):
        return max(floor, 15, 6.5 * count), "诊所观察室净15㎡，床座另作假设"
    if k in (
        "CT机房",
        "DR机房",
        "超声",
        "设备间",
        "楼梯",
        "医护梯",
        "客梯",
        "污物专梯",
        "检验",
        "摄片控制",
        "CT控制",
        "无障碍卫生间",
    ):
        # Provisional clearances are independent of the Analyst's planning interval.
        allowance = {
            "CT机房": 36,
            "DR机房": 28,
            "超声": 12.16,
            "设备间": 12,
            "楼梯": 15,
            "医护梯": 7,
            "客梯": 7,
            "污物专梯": 7,
            "检验": 16,
            "摄片控制": 7,
            "CT控制": 8,
            "无障碍卫生间": 5.5,
        }
        return max(floor, allowance[k], count * 2.8), "设备与作业表未定，预留操作余量假设，待核"
    unit = {
        "consultation": 12.16,
        "treatment": 12.16,
        "examination": 12.16,
        "registration": 4,
        "pharmacy_counter": 4,
        "nurse_station": 3.5,
    }.get(r["kind"], 3.0)
    return max(floor, count * unit), "保留短边与服务工位假设"


def controls(m, regions, p, g, gates):
    """All dimensions in dm. Apply during both coarse and detailed solves."""
    points = anchors(p)
    by_side = defaultdict(list)
    for k, v in points.items():
        i = approach_face(p, k)
        j = 1 - i % 2
        by_side[i].append(k)
        u = gates["gate/" + k][0]
        # Stay on the approach portion of the street. Not a claim about outdoor path length.
        from math import floor

        lateral = 10 * v[j]
        allowance = 90 if p["commission09"]["beds"] == 0 else 175
        m.add_linear_constraint(u, ceil(lateral - allowance - 1e-7), floor(lateral + allowance + 1e-7))
    for side, keys in by_side.items():
        j = 1 - side % 2
        keys.sort(key=lambda k: points[k][j])
        for a, b in zip(keys, keys[1:]):
            m.add(gates["gate/" + a][0] + 55 <= gates["gate/" + b][0])
    main = gates["gate/main"][1]
    waste = gates["gate/waste"][1]
    # A separate side of arrival for the dirty transfer. The actual doorway is checked again.
    u, _, face = gates["gate/main"]
    x = [u, u]
    x[face % 2] = regions[main][face]
    for k in [waste, *[q for q in regions if q.startswith("_dirty_")]]:
        r = regions[k]
        flags = []
        for d in (0, 1):
            for expr in [x[d] - r[d + 2], r[d] - x[d]]:
                flag = m.new_bool_var("separate collection")
                m.add(expr >= 48).only_enforce_if(flag)
                flags.append(flag)
        m.add_bool_or(flags)


def lines(m, rects, c):
    # The same reference bay guides primary volumes and local commitments.
    # Reward actual repeated wall coordinates, without a prescribed outline.
    costs = []
    tick = round(10 * c["pitch"])
    root = c["frontage"]["main"]
    for k in sorted(rects):
        if k == root:
            continue
        for j in range(2):
            q = m.new_int_var(-100, 100, "bay index")
            drift = m.new_int_var(0, tick, "shared reference")
            m.add_abs_equality(drift, 2 * (rects[k][j] - rects[root][j]) - q * tick)
            costs.append(2 * drift)
    return costs


def exterior(p, plan, d):
    points = anchors(p)
    ends = {e["b"][1:]: e["point"] for e in plan["doors"] if e["kind"] == "interface"}
    alerts = []
    report = {}
    for k, z in ends.items():
        i = approach_face(p, k)
        j = 1 - i % 2
        delta = abs(z[j] - points[k][j])
        report[k] = dict(side="WSEN"[i], anchor=points[k], door=z, lateral=round(delta, 2))
        if delta > (9 if not p["commission09"]["beds"] else 17.5) + 1e-5:
            alerts.append("门位偏离来向 " + k)
        for v, t in ends.items():
            if v != k and approach_face(p, v) == i and points[k][j] < points[v][j] and z[j] + 5.49 > t[j]:
                alerts.append("双入口次序 " + k + " " + v)
    for k, r in plan["boxes"].items():
        if k == d["gates"]["waste"] or k == "_dirty" or p["rooms"].get(k, {}).get("kind") == "waste_handling":
            if box(*r).distance(Point(ends["main"])) < 4.79:
                alerts.append("污物处理贴公众入口 " + k)
    return dict(gates=report, alerts=alerts)


def feedback(report, d):
    diag = report["feedback"]
    fails = set(diag["groups"])
    rel = d["graph"]["relations"]
    nodes = d["graph"]["nodes"]
    focus = {k for k, v in nodes.items() if v["group"] in fails}
    for x in diag["gaps"]:
        focus.update(x)
    evidence = []
    for event in report["events"]:
        wide = [
            k for rec in event.get("repair", []) if rec["scope"] == "span" for k in rec.get("conflicts", [])
        ]
        if wide or event["errors"][:1] == ["post/geometry review"]:
            evidence.append(dict(turn=event["turn"], conflicts=wide, errors=event["errors"][:3]))
            focus.update(wide)
    diag["post_conflicts"] = evidence
    if evidence and diag["errors"]:
        diag[
            "advice"
        ] += "。检查墙上落柱和实际分区跨距。如门厅人数异常，请 Analyst 复核到达停留与全过程时间。"
    if not focus and diag["errors"]:
        focus.update(diag["inspect"])
    diag["relations"] = [
        [e["id"], e["a"], e["type"], e["b"]] for e in rel if e["level"] == "must" and {e["a"], e["b"]} & focus
    ][:16]
    if "site_check" in report:
        diag["approach"] = report["site_check"]
    diag["postcheck"] = {k: v.get("detail", []) for k, v in report.get("locals", {}).items() if k in fails}
    diag["hypothesis"] = (
        "受影响界面，非不可行证明" if diag["errors"] else "已核实几何；容量和室外车辆组织待专项核查"
    )


def guide_spans(m, r, spans, units, lengths):
    """Seed alternative guides from real frontage obligations, never a fixed outline."""
    from math import sqrt

    for key, ids in units.items():
        if len(ids) < 2:
            continue
        s = spans[key]
        touch = max([n for (k, _), n in lengths.items() if k == key] + [0])
        target = ceil(100 * (s["area"] + 1))
        short = ceil(s["short"] * 10)
        options = set()
        for ratio in (1.0, 1.4, 1.85, 2.45):
            a = max(ceil(sqrt(target * ratio)), touch - 2)
            b = max(short, ceil(target / a), ceil(a / 2.6))
            if a * b <= int(100 * s["cap"]) and b <= a:
                options.update([(a + 2, b + 2), (b + 2, a + 2)])
        if options:
            x, y, u, v = r[key]
            flags = []
            for a, b in sorted(options):
                t = m.new_bool_var("unit aspect")
                flags.append(t)
                m.add(u - x == a).only_enforce_if(t)
                m.add(v - y == b).only_enforce_if(t)
            m.add_exactly_one(flags)


def prepare(d):
    c = d["concept"]
    c["brief09"] = True
    # A single public space must have a wall to carry this engine's reference posts.
    # This can extend along its long axis, without capping length or changing its capacity.
    c["clear_span"] = sorted(k for k, n in d["graph"]["nodes"].items() if n["group"] == "public")


def allowance(m, terms, p):
    # Every legal outer shell encloses a union of these occupied rectangles.
    # Leave a minimal allowance for the external wall. Later refit uses the measured shell.
    from math import sqrt

    lo, hi = p["gross"]
    m.add(sum(terms) <= int(100 * (hi - 0.64 * sqrt(hi) + 0.1)))


def redistribute(p, g, sizes, c, row, ctl, seed, trace):
    from .form_lines import sweep
    from .concept_grid import review_with_grid
    from .layer_patch import schedule
    from .form_refit import shell

    if row.get("gaps") and len(row["gaps"]) > 5:
        return row
    plan = row["plan"]
    pose = dict(boxes=plan["boxes"], gates=schedule(plan))
    data = dict(graph=g, sizes=sizes, gates=dict(main=c["frontage"]["main"]))
    if "form" in c:
        data["concept"] = c
    control = dict(radius=120, budget=0.42, pitch=c["pitch"], seed=seed)
    gaps = row.get("gaps", [])
    guide = {"consult": [1.19, 1.357, 1.512], "depth": [3.616, 4.353, 5.252]}
    for j, axis in enumerate((0, 1, 0, 1)):
        geom = shell(pose["boxes"])
        walls = round((geom.buffer(0.16, join_style="mitre").area - geom.area) * 100)
        opts = control | dict(transition=j < 2, shell_dm2=walls, pockets=[set(v["spaces"]) for v in gaps])
        move = sweep(p, data, pose, axis, guide, opts)
        rec = dict(scope="joint redistribution", axis=axis, status=move["status"], accepted=False)
        trace.append(rec)
        if "position" not in move:
            continue
        pose = move["position"]
        rec["changed"] = [k for k in p["rooms"] if pose["boxes"][k] != plan["boxes"][k]]
        candidate = review_with_grid(p, g, sizes, pose, c["pitch"], seed)
        rec["errors"] = candidate["errors"][:4]
        gaps = candidate.get("gaps", [])
        if not candidate["errors"]:
            rec["accepted"] = True
            return candidate
    return row


def select_pool(options, ids, sizes, c, turn):
    """Use actual work/seat allowances instead of the shortest perimeter interface."""
    from math import log

    def priority(i):
        boxes = options[i]["result"]["plan"]["boxes"]
        values = []
        for k, (x, y, u, v) in boxes.items():
            a = u - x - 0.2
            b = v - y - 0.2
            s = sizes[k]
            target = max(s["area"], s.get("programme_target", s["area"]))
            # A patient branch must remain deep enough for the receiving rooms.
            clinical = s.get("kind") in ("consultation", "treatment", "examination")
            over = max(0, min(a, b) - c["pitch"])
            values.append(
                abs(a * b - target)
                + 15 * over
                + (6 * max(0, max(a, b) / min(a, b) - 1.52) if clinical else 0)
            )
        return sum(values)

    legal = [j for j in range(1, len(options)) if options[j]["result"]["status"] == "verified"]
    if not legal or turn in (0, 3):
        return ids
    flavors = {}
    for j in sorted(legal, key=priority):
        ports = tuple(options[j]["ports"].values())
        flavors.setdefault(ports, []).append(j)
    if turn == 1:
        return [min(legal, key=priority)]
    return [subset[min(len(subset) - 1, 1 if turn == 4 else 0)] for subset in flavors.values()]


def section_option(m, r, g, sizes, c, turn):
    """A local guide for one coordination offer. Subsequent turns retain free depth."""
    public = {k for k, v in g["nodes"].items() if v["group"] in ("back", "public")}
    level = round(c["pitch"] * 10 / (16 if turn == 1 else 8))
    from layout_engine.orthogonal import separate

    for k, z in r.items():
        if k not in sizes:
            continue
        dx, dy = z[2] - z[0], z[3] - z[1]
        spec = sizes[k]
        if k in public:
            a = spec["short"]
            b = round(10 * a + 2 + level)
            separate(m, [dx <= b, dy <= b])
        else:
            import math

            width = max(spec["short"], math.sqrt(spec["area"] + 1))
            m.add(dx + dy <= math.ceil(width * 20) + 5 + level)
