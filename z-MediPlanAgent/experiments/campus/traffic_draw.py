"""Plot measured cells and cuts, without fitting or moving any doorway."""

import json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from .draw import Pen, W, H, INK, TEAL, GOLD, DIM, RED, WHITE
from .plates import note
from .atlas import bar

VIOLET = "#7944AE"
BLUE = "#136595"


def sheet(c, chapter, title, subtitle):
    p = Pen(c)
    p.rect(74, H - 108, 10, 41, TEAL)
    p.text(108, H - 87, "MEDIPLAN    /    " + chapter, 24, TEAL, True)
    p.text(W - 73, H - 87, "离线复核     /     2026.12.23", 22, DIM, False, "right")
    p.text(72, H - 181, title, 48, INK, True)
    p.text(72, H - 258, subtitle, 26, DIM, limit=W - 150)
    p.path([(72, 125), (W - 72, 125)], DIM, 1)
    p.text(
        72,
        75,
        "黄底 候诊    ·    浅蓝 功能房    ·    灰紫 交通    /    青色 公众门    紫色 工作门    橙色 窗口    红色 单元接口    黑方 柱",
        23,
        DIM,
    )
    p.text(W - 72, 75, f"{c.getPageNumber():02}", 25, INK, True, "right")
    return p


def plot(p, data, frame, metric=True, show_site=True):
    g, s, res = data["graph"], data["site"], data["result"]
    x, y, w, h = frame
    if res["status"] not in {"verified", "occupancy"}:
        p.text(x, y + h * 0.6, "未通过   " + res["status"], 32, RED, True)
        if res.get("history"):
            note(p, x, y + h * 0.5, str(res["history"][-1]["check"]["errors"]), w)
        return
    plan = res["plan"]
    rects = plan["boxes"]
    l, b = 0, 0
    r, t = s["size"]
    if not show_site:
        l, b = [min(a[j] for a in rects.values()) for j in (0, 1)]
        r, t = [max(a[j] for a in rects.values()) for j in (2, 3)]
    scale = min((w - 30) / (r - l), (h - 30) / (t - b))

    def xy(a, d):
        return x + w / 2 + (a - (l + r) / 2) * scale, y + h / 2 + (d - (b + t) / 2) * scale

    def rect(a, color, stroke=INK, width=2):
        left, south, right, north = a
        p.rect(*xy(left, south), (right - left) * scale, (north - south) * scale, color, stroke, width)

    if show_site and "land" in s:
        land = s["land"]
        p.path(
            [xy(*pt) for pt in land["boundary"]["polygon"]["exterior"]], RED, 1.8, "#FBFAF6", close=True
        )
        for region in land["buildable_areas"]:
            p.path(
                [xy(*pt) for pt in region["polygon"]["exterior"]], TEAL, 1.4, "#F2F6F3", (7, 6), True
            )
    elif show_site:
        rect((l, b, r, t), "#F7F9FA", "#A5B5BA", 1)
    for a in s.get("holes", {}).values():
        rect(a, "#CCE7CE", "#43775F")
        p.text(
            *xy((a[0] + a[2]) / 2, (a[1] + a[3]) / 2),
            "庭院" if "land" in s else "留空",
            18,
            TEAL,
            True,
            "mid",
        )
    for k, ids in plan["parts"].items():
        v = g["nodes"][k]
        fill = {"room": "#D8EAF4", "waiting": "#FFE4A5", "traffic": "#DFDBF2"}[v["kind"]]
        if v.get("group") == "public":
            fill = "#D3EAE4"
        if k in data.get("staff_only", []):
            fill = "#D8C8E4"
        for u in ids:
            rect(rects[u], fill)
        a, d, j, z = rects[ids[0]]
        cx, cy = xy((a + j) / 2, (d + z) / 2)
        label = v["name"].replace("名称未确认", "未定")
        width = (j - a) * scale - 8
        f = min(23, (z - d) * scale * 0.27)
        if v["kind"] == "traffic" and "land" in s:
            vertical = (z - d) > (j - a)
            p.text(
                cx,
                cy,
                label,
                min(20, min(z - d, j - a) * scale * 0.55),
                INK,
                True,
                "mid",
                (z - d) * scale - 10 if vertical else width,
                90 if vertical else 0,
            )
        elif "land" in s and (width < 42 or (z - d) * scale < 35):
            p.text(cx, cy, k, min(15, (z - d) * scale * 0.45), INK, True, "mid", width)
        elif width < 36:
            p.text(
                cx,
                cy,
                k,
                16,
                INK,
                True,
                "mid",
                max(width, (z - d) * scale - 6),
                90 if (z - d) * scale > width else 0,
            )
        elif width < 82 and (z - d) * scale > 106:
            p.text(cx - 9, cy, k, 16, INK, True, "mid", (z - d) * scale - 9, 90)
            p.text(cx + 10, cy, label, 16, DIM, False, "mid", (z - d) * scale - 9, 90)
        elif width < 55:
            p.text(cx, cy, k, 16, INK, True, "mid", width)
        else:
            p.text(cx, cy + f * 0.62, k, f, INK, True, "mid", width)
            p.text(cx, cy - f * 0.69, label, f * 0.91, DIM, False, "mid", width)
    for a, d in plan.get("columns", []):
        cx, cy = xy(a, d)
        if any(q <= a <= u and r0 <= d <= v for q, r0, u, v in rects.values()):
            p.rect(cx - 0.18 * scale, cy - 0.18 * scale, 0.36 * scale, 0.36 * scale, INK)
    for door in plan["doors"]:
        cx, cy = xy(*door["point"])
        axis = door["axis"]
        color = {"interface": RED, "window": GOLD}.get(
            door["kind"], TEAL if "patient" in door["roles"] else VIOLET
        )
        half = door["width"] * scale / 2
        dx, dy = half * axis, half * (1 - axis)
        path = [(cx - dx, cy - dy), (cx + dx, cy + dy)]
        p.path(path, WHITE, 9)
        p.path(path, color, 5)
        if door["kind"] == "window":
            p.path([(a + 6 * (1 - axis), d + 6 * axis) for a, d in path], color, 3)
        elif door["kind"] != "open":
            p.dot(cx, cy, 4, color, color)
    if metric:
        bar(p, scale, x + 20, y - 18)
    return xy, scale


def pairs(c, folder):
    for key, title, description in [
        ("B", "内科", "B01 同时承担等候和分配。五间诊室及处置直面候诊，B08 以工作门接 B02 与 B07。"),
        ("G", "影像", "G01 通往两间机房、超声与心电。控制和阅片接医护通道，两道机房工作门仅供医护。"),
        ("J", "药事", "J01 通过窗口联系 J02，患者不能穿窗。调剂与药库共用后场工作联系。"),
    ]:
        for typ, condition in [("outer", "外墙"), ("court", "院边"), ("narrow", "窄长边界")]:
            rows = [json.loads((folder / f"{key}-{typ}-{n}.json").read_bytes()) for n in (0, 1)]
            target = rows[0]["graph"]["relations"][-1]["a"]
            p = sheet(
                c,
                "04    /    冻结 M 局部试排",
                title + "    ·    " + condition + "    /    改变 " + target + " 的临边",
                description,
            )
            for i, d in enumerate(rows):
                x = 74 + 1140 * i
                r = d["result"]
                text = "临北界" if not i else "临南界"
                p.text(
                    x,
                    1325,
                    text
                    + "     /     "
                    + ("几何复核通过" if r["status"] == "verified" else r["status"]),
                    30,
                    TEAL,
                    True,
                )
                p.text(
                    x + 1070,
                    1325,
                    " × ".join(map(str, d["site"]["size"])) + " m",
                    24,
                    DIM,
                    False,
                    "right",
                )
                plot(p, d, (x, 358, 1080, 905))
                p.text(
                    x,
                    240,
                    f"求解 {r.get('seconds',0):.1f} 秒    /    此前复核退回 {len(r.get('history',[]))} 次",
                    22,
                    DIM,
                )
            info = "保留 6 × 6 m 孔洞，" + key + "02 须与院边有连续共界。" if typ == "court" else ""
            p.text(
                74,
                172,
                info + "两图均为研究者指定关系。允许旋转、改变挂接面与净尺寸，镜像差异不计新组织。",
                22,
                INK,
            )
            c.showPage()


def preview(folder, out):
    c = Canvas(str(out), pagesize=(W, H))
    pairs(c, folder)
    c.save()
