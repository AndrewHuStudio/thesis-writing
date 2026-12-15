"""Standalone survey-scale SVG sheets from published geometry, without image retouching."""

from html import escape

from shapely import box, union_all
from tools.layout_design import polygon
from tools.layout_quality import equipment_checks

INK = "#1b3445"
MUTED = "#486479"
TEAL = "#007f78"
ORANGE = "#b84925"
BANDS = ["#88cdc1", "#89b6e8", "#c3a6df"]
LIGHT = ["#dbf0eb", "#e1edfc", "#ede5f9"]


def sheet(label, title, floor, report, project, journeys, baseline, note):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1350" viewBox="0 0 1800 1350">',
        '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif} .tag{paint-order:stroke;stroke:white;stroke-width:3;stroke-linejoin:round}</style>',
    ]
    put = svg.append

    def rect(x, y, w, h, color, stroke="none"):
        put(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}" stroke="{stroke}"/>')

    def text(x, y, value, size=16, color=INK, bold=False, align="start", tag=False):
        weight = 700 if bold else 400
        put(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{align}" class="{"tag" if tag else ""}">{escape(str(value))}</text>'
        )

    def line(points, color, width, dash=""):
        xy = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        put(
            f'<polyline points="{xy}" fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="{width}" stroke-dasharray="{dash or "none"}"/>'
        )

    rect(0, 0, 1800, 1350, "#f3f6f8")
    rect(0, 0, 1800, 109, INK)
    text(38, 40, "MEDIPLAN   /   06      •      单层门诊     /     组织研究", 17, "#9bdfd4", True)
    text(37, 83, f"{label}     {title}", 32, "white", True)
    proof = floor["delivery"]
    text(
        1760,
        43,
        f"项目 r{floor['site']['project_revision']}    任务书 r{floor['brief_revision']}    拓扑 r{floor['topology_revision']}    研究 r{proof['study_revision']}   /   方案 {proof['candidate']}",
        17,
        "white",
        False,
        "end",
    )
    text(
        1760,
        79,
        "几何  " + proof["geometry_sha256"][:16] + "     评估  " + proof["assessment_sha256"][:16],
        15,
        "#a9c1cf",
        False,
        "end",
    )
    audit = report["audit"]
    order = {"hall": 0, "consultation": 1, "storage": 2, "office": 3}
    rows = sorted(
        audit["spaces"], key=lambda r: (not r["room_id"], r["group_id"], order.get(r["type"], 5), r["id"])
    )
    index = {r["id"]: i for i, r in enumerate(rows, 1)}
    lookup = {r["id"]: r for r in rows}
    groups = sorted({v["group_id"] for v in rows if v["room_id"]})
    group = {k: i % 3 for i, k in enumerate(groups)}
    entrances = {k for k, v in lookup.items() if v["type"] == "entrance"}
    locals_ = {
        k
        for k, v in lookup.items()
        if not v["room_id"]
        and any(
            k in (d["from_id"], d["to_id"])
            and any(t in report["furniture"] for t in (d["from_id"], d["to_id"]))
            for d in audit["openings"]
        )
    }
    if len(locals_) < 2:
        locals_.clear()
    origin = polygon(floor["site"]["boundary"])
    cx, cy = origin.centroid.coords[0]
    garden = [polygon(r) for r in project.get("fixed_objects", [])]
    env = union_all([polygon(r) for r in floor["site"]["buildable_areas"]])
    equipment = equipment_checks(floor, report)
    records = [r for r in journeys["records"] if "legs" in r]
    example = min(records, key=lambda r: abs(r["length_m"] - journeys["median_m"]))
    service = journeys

    def plan(x, y, scale, kind, layout):
        def pt(p):
            return (x + scale * (p[0] - cx), y - scale * (p[1] - cy))

        def draw(shape, color, edge="#76929b", width=0.7, opacity=1):
            if not shape or shape.is_empty:
                return
            if shape.geom_type != "Polygon":
                for part in getattr(shape, "geoms", ()):
                    draw(part, color, edge, width, opacity)
                return
            path = " ".join(
                "M " + " L ".join("%.3f %.3f" % pt(v) for v in ring.coords) + " Z"
                for ring in [shape.exterior, *shape.interiors]
            )
            put(
                f'<path d="{path}" fill="{color}" fill-opacity="{opacity}" fill-rule="evenodd" stroke="{edge}" stroke-width="{width}"/>'
            )

        main = kind == "plan"
        draw(origin, "#fdf6f0", "#bc7358", 1.4)
        draw(env, "#f4f8f6", "#87a69b", 0.8)
        for shape in garden:
            draw(shape, "#c7deb7", "#73935f")
            text(*pt(shape.centroid.coords[0]), "固定庭院", 14 if main else 10, "#43693a", True, "middle")
        for r in layout["spaces"]:
            k = r["id"]
            info = lookup[k]
            if k in entrances:
                color = "#f0a967"
            elif not info["room_id"]:
                color = (
                    ("#a8bac5" if k in locals_ else "#627f95")
                    if not main
                    else ("#dbe4ea" if k in locals_ else "#c5d4df")
                )
            else:
                i = group[info["group_id"]]
                color = "#ffdc89" if info["type"] == "hall" else (LIGHT if main else BANDS)[i]
            draw(polygon(r), color, INK, 1.25 if main else 0.55)
        if kind == "old":
            occupied = union_all([polygon(r) for r in layout["spaces"]])
            draw(occupied - env, "#dd4833", "#ca2f27", 1, 0.74)
        if main:
            for k, f in report["furniture"].items():
                for item in f.get("items", {}).values():
                    draw(box(*item), "#85adae", "white", 0.5)
            for k, row in report["waiting"].items():
                for seat in row["seats"]:
                    draw(box(*seat), "#50a889", "white", 0.7)
            for k, v in equipment.items():
                if block := (v.get("witness") or {}).get("block"):
                    draw(box(*block), "#baabc9", "white")
        for d in layout["openings"]:
            pts = list(map(pt, d["segment"]))
            line(pts, "white", 5 if main else 2)
            line(pts, TEAL if d["to_id"] else ORANGE, 2.2 if main else 1)
        if main:
            for d in audit["openings"]:
                if "approach" in d:
                    points = list(map(pt, d["approach"]["points_m"]))
                    line(points, ORANGE, 3, "4 3")
                    a, b = points[0]
                    text(a, b - 8, "入", 12, ORANGE, True, "middle", True)
            for info in rows:
                a, b = pt(info["label_point_m"])
                key = info["id"]
                num = f"{index[key]:02}"
                compact = info["enclosing_short_m"] * scale < 49
                text(a, b - 1 if not compact else b + 4, num, 12, INK, True, "middle", True)
                if not compact:
                    text(a, b + 12, info["name"].split("（")[0], 9, INK, False, "middle", True)
        elif kind == "route":
            for leg, color, dash in zip(example["legs"], [ORANGE, "#5e32ae", INK], ["", "", "4 4"]):
                line(list(map(pt, leg["points"])), color, 2.6, dash)
            for i, k in enumerate(["start", "hall", "clinic"], 1):
                a, b = pt(lookup[example[k]]["label_point_m"])
                text(a, b + 4, i, 13, INK, True, "middle", True)
        elif kind == "zones":
            for k in report["waiting"]:
                a, b = pt(lookup[k]["label_point_m"])
                text(a, b + 3, f"{index[k]:02}", 11, INK, True, "middle", True)

    rect(30, 126, 1155, 700, "white")
    rect(1200, 126, 570, 700, "white")
    text(53, 162, "01    总平面    /    共墙门段与使用见证", 19, INK, True)
    text(
        1159,
        162,
        f'{len(rows)} 个空间    ·    {len(floor["openings"])} 个开口    ·    占据 {report["summary"]["occupied_m2"]:.1f} ㎡',
        16,
        MUTED,
        False,
        "end",
    )
    plan(607, 472, 14.65, "plan", floor)
    for n in range(4):
        rect(55 + 36.625 * n, 779, 36.625, 7, INK if n % 2 == 0 else "#8babb9")
    for i, label_m in enumerate(["0", "5", "10 m"]):
        text(55 + 73.25 * i, 804, label_m, 13, INK, False, "middle")
    text(
        247,
        801,
        "橙线  红线及入口     ·     灰绿线  可建界     ·     青线  门段     ·     绿块  座席     ·     蓝灰  诊室家具     ·     淡紫  库房试摆",
        14,
        MUTED,
    )
    text(1220, 159, "房间与交通索引", 19, INK, True)
    text(1749, 159, "实测面积 / m²", 14, MUTED, False, "end")
    notes = sum("（" in r["name"] for r in rows)
    pitch = min(26, (607 - 18 * notes) / len(rows))
    yy = 191
    for j, r in enumerate(rows):
        name, marker, description = r["name"].partition("（")
        height = pitch + (18 if marker else 0)
        if not j % 2:
            rect(1213, yy - 15, 545, height, "#f2f6f9")
        text(1222, yy, f"{j+1:02}", 14, TEAL, True)
        text(1263, yy, name, 14)
        if marker:
            text(1263, yy + 17, marker + description, 12, MUTED)
        text(1432, yy, r["id"], 12.5, MUTED)
        text(1747, yy, f'{r["area_m2"]:.2f}', 14, INK, False, "end")
        yy += height
    if notes:
        text(1220, 811, "括号内沿用拓扑原注，意向方位与实排有差异，位置以总平面为准。", 13, ORANGE)
    for x in [30, 615, 1200]:
        rect(x, 845, 570, 383, "white")
    text(48, 880, "02    服务分区与交通层次", 18, INK, True)
    text(633, 880, "03    典型就诊旅程", 18, INK, True)
    text(1218, 880, "04    同输入原构造对照", 18, INK, True)
    plan(315, 1026, 6.85, "zones", floor)
    plan(900, 1026, 6.85, "route", floor)
    if baseline and baseline.get("layout"):
        plan(1485, 1026, 6.85, "old", baseline["layout"])
        s = baseline["assessment"]["summary"]
        text(
            1219,
            1190,
            "原构造通过" if s["eligible"] else "原构造未通过    /    红色标出越界或侵占区域",
            15,
            INK if s["eligible"] else ORANGE,
            True,
        )
        text(
            1219,
            1212,
            f'同一组团与入口关系     ·     {s["instances"]} 空间     ·     占据 {s["occupied_m2"]:.1f} ㎡',
            14,
            MUTED,
        )
    else:
        text(1220, 1025, "原构造没有可复测的同版几何", 18, ORANGE, True)
        text(1220, 1058, "详见原策略诊断与尝试记录", 15, MUTED)
    for i, g in enumerate(groups):
        rect(51 + 154 * i, 1174, 15, 15, BANDS[i % 3])
        text(
            73 + 154 * i,
            1187,
            next(r["name"] for r in rows if r["group_id"] == g and r["type"] == "hall")[:8],
            14,
        )
    text(50, 1212, "金色  候诊    ·    深蓝灰  公共交通    ·    浅蓝灰  区廊    ·    橙色  入口", 13, MUTED)
    text(
        633,
        1188,
        "    →    ".join(f"{index[example[k]]:02}" for k in ["start", "hall", "clinic", "start"])
        + f'      共 {example["length_m"]:.1f} m',
        15,
        INK,
        True,
    )
    text(
        633,
        1212,
        "橙  前往候诊     ·     紫  进入诊室     ·     虚线  返回入口    /    室内代表点",
        13,
        MUTED,
    )
    text(37, 1270, note, 18, INK, True)
    text(37, 1310, "示意方案     /     米制本地坐标     /     含墙建面、医疗运营及法规未核验", 15, MUTED)
    text(
        1762,
        1308,
        f'交通占比 {service["traffic_share"]:.1%}       往返中位 {service["median_m"]:.1f} m       最长 {service["longest_m"]:.1f} m',
        19,
        TEAL,
        True,
        "end",
    )
    return "\n".join(svg + ["</svg>"])
