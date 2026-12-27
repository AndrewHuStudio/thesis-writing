"""Dimension strings and measured annotations for the optional study scale."""

from itertools import product
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.colors import HexColor
from shapely import box
from redistribute import faces


def chains(c, xy, plan, design, text, line):
    x0, y0 = xy(0, 0)
    right, top = xy(*plan["plate"][2:])
    color = "#465E6F"
    for j, ticks in enumerate(plan["grid"]):
        c.saveState()
        c.translate(x0, top if j == 0 else y0)
        if j:
            c.rotate(90)
        span = (top - y0 if j else right - x0) / ticks[-1]
        scale = design["metres_per_unit"]
        for q in ticks:
            x = span * q
            y = 121 if q in (0, ticks[-1]) else 79
            line(x, 52, x, y, color, 0.76)
        for height, vals in ((76, ticks), (116, [ticks[0], ticks[-1]])):
            line(0, height, span * ticks[-1], height, color, 0.9)
            for v in vals:
                x = v * span
                line(x - 4, height - 4, x + 4, height + 4, color, 1.7)
            for a, b in zip(vals, vals[1:]):
                text((a + b) * span / 2, height + 12, f"{(b-a)*scale:.2f}", 16, color, height > 100)
        c.restoreState()


def arrival(c, xy, plan, design, metrics, text, line):
    left, bottom, right, top = metrics["apron"]
    u = design["metres_per_unit"]
    x, y = xy(left, bottom)
    x1, y1 = xy(right, top)
    mid = (x + x1) / 2
    # Mark an unobstructed, unwalled arrival area between the real columns.
    c.saveState()
    c.setFillColor(HexColor("#F6E1BB"))
    c.rect(x + 1, y + 2, x1 - x - 2, y1 - y - 2, stroke=0, fill=1)
    c.setDash([6, 4])
    for a, b, d, e in ((x, y, x, y1), (x, y1, x1, y1), (x1, y1, x1, y)):
        line(a, b, d, e, "#BD8B49", 1.0)
    c.restoreState()
    text(mid, y + 0.63 * (y1 - y), "入口集散区", 17, "#745326", True)
    text(mid, y + 0.63 * (y1 - y) - 23, f"{(right-left)*u:.2f} × {(top-bottom)*u:.2f}", 14, "#745326")
    entry = next(d for d in plan["doors"] if d["mode"] == "main")
    cx, cy = xy(*entry["point"])
    for direction in (-1, 1):
        loc = cx + direction * (x1 - x) * 0.14
        a, b = (cy + 17, cy + 50) if direction > 0 else (cy + 50, cy + 17)
        line(loc, a, loc, b, "#0C6967", 1.8)
        for side in (-1, 1):
            line(loc + side * 4, b - direction * 8, loc, b, "#0C6967", 1.8)


def labels(c, xy, text, ink, tint, brief, plan, design, metrics, clinic_ids, unknown, posts, scale):
    unit = design["metres_per_unit"]
    hub, hall, team, other = faces(brief)
    rooms = brief["rooms"]
    supports = [box(x - 6, y - 6, x + 6, y + 6) for x, y in (xy(*pt) for pt in posts)]
    openings = []
    for d in plan["doors"]:
        x, y = xy(*d["point"])
        h = d["width"] * scale / 2
        w = 5 if d["mode"] in ("main", "public", "office", "counter", "pending") else 2 * h
        rx, ry = (w, h) if d["axis"] == 0 else (h, w)
        openings.append(box(x - rx, y - ry, x + rx, y + ry))

    def block(r, rows, shade, angle=0):
        x0, y0 = xy(*r[:2])
        x1, y1 = xy(*r[2:])
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        rw, rh = x1 - x0, y1 - y0
        # Keep measured text away from doors and posts, including in small bays.
        sizes = [pdfmetrics.stringWidth(s, "Strong" if bold else "CN", fs) for s, fs, col, bold in rows]
        ww, hh = max(sizes), sum(row[1] for row in rows) + 6 * (len(rows) - 1)
        if angle:
            ww, hh = hh, ww
        ratio = min(1, (rw - 14) / ww, (rh - 13) / hh)
        bw, bh = ww * ratio, hh * ratio
        options = []
        for dx, dy in product((0, 1, -1, 2, -2, 3, -3), repeat=2):
            x, y = mx + dx * max(0, rw - bw - 13) / 7, my + dy * max(0, rh - bh - 13) / 7
            area = box(x - bw / 2 - 2, y - bh / 2 - 2, x + bw / 2 + 2, y + bh / 2 + 2)
            cost = (x - mx) ** 2 + (y - my) ** 2
            if any(area.intersects(g) for g in supports):
                cost += 1e6
            if any(area.intersects(g) for g in openings):
                cost += 1e5
            options.append((cost, x, y))
            if not cost:
                break
        cost, x, y = min(options)
        c.saveState()
        c.translate(x, y)
        if angle:
            c.rotate(angle)
        c.scale(ratio, ratio)
        width = max(sizes)
        height = sum(row[1] for row in rows) + 6 * (len(rows) - 1)
        if cost < 1e5:
            c.setFillColor(HexColor(shade))
            c.rect(-width / 2 - 2, -height / 2 - 2, width + 4, height + 4, fill=1, stroke=0)
        cursor = height / 2
        for label, fs, col, bold in rows:
            text(0, cursor - fs / 2, label, fs, col, bold)
            cursor -= fs + 6
        c.restoreState()

    for k, rr in plan["parts"].items():
        title = rooms[k]["name"]
        shade = tint[ink(k)]
        main = max(range(len(rr)), key=lambda i: (rr[i][2] - rr[i][0]) * (rr[i][3] - rr[i][1]))
        for n, r in enumerate(rr):
            w, h = (r[2] - r[0]) * unit, (r[3] - r[1]) * unit
            size = f"{w:.2f} × {h:.2f}"
            big, small = "#203B48", "#415F70"
            if k in clinic_ids:
                label = "诊室 " + clinic_ids[k]
                block(r, [(label, 16, "#075E56", True), (size, 13.7, small, False)], shade)
            elif k in unknown:
                block(r, [("待核 " + unknown[k], 16, small, False), (size, 14, small, False)], shade)
            elif k == hall:
                if n == main:
                    if len(rr) > 1:
                        area = sum((c - a) * (d - b) for a, b, c, d in rr) * unit**2
                        size = f"{area:.1f} m²"
                    block(r, [(title, 30, big, True), (size, 19, small, False)], shade)
            elif rooms[k].get("source") == "Analyst":
                rows = [(title, 18, "#993F1B", True), (size, 14, small, False)]
                if rooms[k].get("annotation"):
                    rows.append((rooms[k]["annotation"], 13.5, small, False))
                block(r, rows, shade)
            elif len(rr) > 1:
                clear = metrics["widths"][k][n]
                rows = []
                if n == main:
                    rows.append((title, 21 if k == other else 17, big, True))
                if k in (hub, other) or min(w, h) < 3.5:
                    rows.append((f"净 {clear:.2f}", 15, "#10675D" if k == hub else small, True))
                elif n == main:
                    rows.append((size, 14, small, False))
                if rows:
                    block(r, rows, shade, 90 if h > 1.6 * w else 0)
            else:
                block(
                    r,
                    [(title, 19, big, True), (size, 15, small, False)],
                    shade,
                    90 if h > 2.2 * w and w < 4 else 0,
                )
