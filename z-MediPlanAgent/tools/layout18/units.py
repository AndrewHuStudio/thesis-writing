"""Fit the acute face before docking. Keep the authorised schedule intact."""

from tools.layout14.city import move
from tools.layout16.blocks import Blocks, west
from tools.layout17.parts import Unit, snap_frames, units


def medical_face(case):
    rejected = []
    first = sum(case["load"] >= cut for cut in (25, 40, 55, 88))
    for tier in range(first, 5):
        b = Blocks(case)
        try:
            span = west(b, tier)
        except ValueError as e:
            rejected.append({"tier": tier, "reason": str(e)})
            continue
        pins = snap_frames(b.rows, b.pins)
        low = min(r["box"][1] for r in b.rows)
        high = max(r["box"][3] for r in b.rows)
        rows, pins = move(b.rows, pins, -low, 0, 3)
        return Unit("west", high - low, span, rows, pins, "acute"), {
            "rejected": rejected,
            "span": span,
            "strips": b.racks,
        }
    raise ValueError(f"Acute or diagnostic frontage exhausted: {rejected}")


def assemble(c, graph, pitch):
    other = {k: v for k, v in graph["parts"].items() if k != "west"}
    centre, pods = units(c, graph | {"parts": other}, pitch)
    log = {}
    if "west" in graph["parts"]:
        pods["west"], log["west"] = medical_face(c)
    return {"entry": centre, **pods}, log


def coordinate(pods, case, graph):
    """Consider only a continuous back-of-house strip. Preserve setbacks on other faces."""
    from tools.layout15.partition import STEP, snap, strip

    ledger = {t["key"]: t for t in case["schedule"]}
    log = {}
    for key in graph["clinical"]:
        unit = pods[key]
        rows = sorted([r for r in unit.rows if r.get("sector") == "rear"], key=lambda r: r["box"][0])
        tasks = [ledger[r["key"]] for r in rows]
        depths = [round(r["box"][3] - r["box"][1], 5) for r in rows]
        change = round(max(depths) - min(depths), 4)
        rec = log[key] = {"before_step_m": change, "after_step_m": change, "ids": [r["id"] for r in rows]}
        if (
            not 0 < change <= 1.5
            or any(t.get("adjustable") is not True for t in tasks)
            or any(r["via"] != key + ":rail" for r in rows)
            or any(t["use"] in {"equipment", "imaging"} for t in tasks)
        ):
            rec["reason"] = "preserve_distinct_faces"
            continue
        old = sum((r["box"][2] - r["box"][0] - 0.16) * (d - 0.16) for r, d in zip(rows, depths))
        options = []
        for n in range(round(min(depths) / STEP), round(max(depths) / STEP) + 1):
            cost, sizes = strip(tasks, unit.length, [snap(n * STEP)])
            if not sizes:
                continue
            delta = sum((w - 0.16) * (h - 0.16) for w, h in sizes) - old
            if abs(delta) <= old * 0.06:
                options.append((cost + 0.035 * abs(delta), delta, sizes))
        if not options:
            rec["reason"] = "no_common_depth_in_limits"
            continue
        _, delta, sizes = min(options)
        top = rows[0]["box"][1]
        edge = round(top + sizes[0][1], 6)
        lines = [0]
        for r, (w, d) in zip(rows, sizes, strict=True):
            end = round(lines[-1] + w, 6)
            r["box"] = [lines[-1], top, end, edge]
            lines.append(end)
        unit.depth = edge
        unit.pins = [
            (min(lines, key=lambda a: abs(a - x)), edge) if y > top + 0.01 else (x, y) for x, y in unit.pins
        ]
        rec.update(after_step_m=0, reason="share_service_wall", net_delta_m2=round(delta, 3))
    return log


def refine_transfer(pods, case):
    """Redistribute redundant parallel width only where every adjoining room can accept it."""
    unit = pods.get("west")
    if not unit or not case["acute"]:
        return {}
    ledger = {t["key"]: t for t in case["schedule"]}
    original = next(r["box"][3] for r in unit.rows if r["id"] == "urgent:route")
    for value in (3.6, 3.9, 4.2, 4.5):
        changed = {}
        for r in unit.rows:
            box = r["box"]
            if box[1] != original and box[3] != original:
                continue
            x, y, u, v = box
            y, v = [value if a == original else a for a in (y, v)]
            if r.get("key"):
                t = ledger[r["key"]]
                if not t.get("adjustable") or (u - x - 0.16) * (v - y - 0.16) > t["max_area"]:
                    break
            changed[r["id"]] = [x, y, u, v]
        else:
            for r in unit.rows:
                if r["id"] in changed:
                    r["box"] = changed[r["id"]]
            unit.pins = [(x, value if y == original else y) for x, y in unit.pins]
            return {"before": original, "after": value, "changed": list(changed)}
    return {"before": original, "after": original, "changed": []}
