"""Original crops, human graph and actual cuts; diagram positions used only by the PDF."""

from reportlab.lib.utils import ImageReader
from PIL import Image
import json
from .traffic_cases import READINGS
from .traffic_draw import sheet, plot, note, TEAL, GOLD, VIOLET, INK, DIM, WHITE
from .traffic_samples import source, assets

# Screen crops and graph annotations are strictly outside the embedding API.
NOTES = {
    "69": (
        (0, 0, 600, 415),
        [[20], [22, 23, 24]],
        "共用大厅 S020 直接接三间内科诊室，另服务多科。导览图不提供门位。",
    ),
    "28": (
        (413, 1170, 1260, 1540),
        [[45], [44, 57], [50, 49], [51]],
        "两机共用 S050。前侧接 S044，工作侧接 S057。护送经控制室仅为假设，不能认定患者可自行穿过。",
    ),
    "44": (
        (670, 740, 1660, 1280),
        [[31], [21, 5], [18, 19, 20, 34]],
        "S021 联系三个后场空间与 S005，面厅服务窗不通人。S019、S034 保留未定用途。",
    ),
    "107": (
        (2270, 1570, 3420, 2600),
        [[112], [94], [93], [88], [89, 90, 91, 92]],
        "S088 工作区接洽谈和四个辅助空间。西南侧门保留为接口，门外归属未证。独立接待台 106 在范围外。",
    ),
    "70": (
        (348, 265, 936, 711),
        [[29], [27, 22], [19, 20, 23, 24, 25, 21], [26]],
        "S022 联系输液、门诊和哺乳室，S021 再分配至 S026。护士工作区 S027 与大厅有服务界面。",
    ),
}


def diagram(p, g, rows, x, y, w, h):
    pts = {}
    for j, row in enumerate(rows):
        for i, k in enumerate(row):
            pts[f"S{k:03}"] = (x + w * (i + 0.5) / len(row), y + h * (1 - j / (len(rows) - 1)))
    for e in g["relations"]:
        if e["type"] in ("interface", "serves"):
            continue
        a, b = pts[e["a"]], pts[e["b"]]
        shade = GOLD if e["type"] == "window" else TEAL if "patient" in e["roles"] else VIOLET
        if a[1] == b[1]:
            p.path([a, ((a[0] + b[0]) / 2, a[1] + 57), b], shade, 3)
        else:
            p.path([a, b], shade, 3)
    for k, (cx, cy) in pts.items():
        p.rect(cx - 36, cy - 20, 72, 40, WHITE, INK, 2)
        p.text(cx, cy, k, 19, INK, True, "mid")
    p.text(
        x,
        y - 73,
        "外接   "
        + "    ".join(e["a"] + " / " + e["b"][1:] for e in g["relations"] if e["type"] == "interface"),
        20,
        DIM,
        limit=w,
    )


def comparisons(c, folder):
    for key, (crop, rows, desc) in NOTES.items():
        d = json.loads((folder / (key + ".json")).read_bytes())
        g = d["graph"]
        r = d["result"]
        a = d["audit"]
        p = sheet(c, "05    /    训练图表达力验证", key + "   " + READINGS[key][0], desc)
        for x, t in zip((76, 917, 1510), ("原图范围", "人工判读  /  交通图", "离线生成  /  实际开口")):
            p.text(x, 1320, t, 29, TEAL, True)
        with Image.open(source(assets()[key], "image")) as img:
            panel = img.crop(crop)
            c.drawImage(ImageReader(panel), 76, 550, width=778, height=700, preserveAspectRatio=True)
        diagram(p, g, rows, 912, 700, 532, 485)
        plot(p, d, (1500, 550, 802, 705), d["metric"], False)
        if key == "107":
            for j, k in enumerate(["S092", "S090", "S089", "S091", "S094", "S093"]):
                p.text(1512, 814 - j * 45, k + "   " + g["nodes"][k]["name"], 19, DIM, limit=311)
        p.path([(72, 480), (2310, 480)], "#B4C4CB", 1)
        scale = (
            "轴线 32 m / 966 px 估算。原标注粗轮廓，未核净宽。"
            if d["metric"]
            else "按标注面积比归一。非米制复原，不核实真实门宽或净宽。"
        )
        note(p, 76, 420, scale, 738, 24)
        note(
            p,
            76,
            300,
            "原图开口与角色权限分开判读。图中紫线表示研究指定的工作联系，橙线表示服务。",
            738,
            22,
        )
        note(
            p,
            915,
            420,
            "图号与空间号以原标注为准。共用空间保留完整的相对面积。房间用途、接口与通行关系给定，尺寸、方向、门位由求解器确定。",
            520,
            23,
        )
        if a["status"] == "verified":
            p.text(
                1510,
                420,
                f'{a["nodes"]} 个空间   /   {a["openings"]} 处开口   /   {len(r["check"]["verified"])} 条关系通过',
                25,
                TEAL,
                True,
            )
            p.text(
                1510,
                358,
                f'最大相对面积差 {a["max_relative_error"]:.1%}    ·    几何复核退回 {len(r["history"])} 次',
                23,
                DIM,
            )
            note(
                p,
                1510,
                295,
                "已验证范围内逐对开口和角色通行。原图未标明的门禁、共享边界外穿越及设备布置仍未知。",
                755,
                22,
            )
        else:
            p.text(1510, 422, a["status"], 25, INK, True)
        c.showPage()
