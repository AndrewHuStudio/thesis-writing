"""A compact review sheet from the generated cells and measured portal evidence."""

from xml.etree.ElementTree import Element, tostring

from shapely import LineString, get_parts
from shapely.geometry import shape

from tools.layout_geometry.svg import element, polygon_path, svg_points


def render_network(records, study):
    site, geometry = records["site"], study["geometry"]
    program = {row["id"]: row for row in records["brief"]["instances"]}
    summary = study["assessment"]["summary"]
    frame = shape(site["shell"])
    x, y, u, v = frame.bounds
    zoom = min(1490 / (u - x), 947 / (v - y))

    def project(q):
        return 800 + (q[0] - (x + u) / 2) * zoom, 574 + (q[1] - (y + v) / 2) * zoom

    def face(g, color, title):
        for part in get_parts(g):
            poly = {"exterior": part.exterior.coords, "holes": [r.coords for r in part.interiors]}
            node = polygon_path(root, poly, project, fill=color, stroke="#334958", **{"stroke-width": "0.9"})
            element(node, "title", label=title)

    def label(left, top, size, text):
        element(
            root, "text", {"x": str(left), "y": str(top), "font-size": str(size), "fill": "#192e43"}, text
        )

    root = Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": "1600",
            "height": "1120",
            "viewBox": "0 0 1600 1120",
            "font-family": "Microsoft YaHei, sans-serif",
        },
    )
    element(root, "rect", {"width": "1600", "height": "1120", "fill": "white"})
    scope = "归一化几何 · 比例未核实" if study["normalized_only"] else "图面估算尺度 · 仅作重排诊断"
    label(42, 43, 25, f"MediPlan    /    {study['generation']['method']}    /    {scope}")
    label(
        42,
        78,
        17,
        f"{summary['instances']} 个实例     {summary['cores']} 处固定核心     "
        f"{summary['external']} 个外门     {summary['contact_only']} 处仅接触     "
        f"{summary['reached_any']} 个实例可由至少一个外门到达",
    )
    face(frame, "#f6f8fa", "测绘外廓")
    for record in site["structure"] + site["courts"]:
        face(shape(record), "#a5cbb3", "固定避让")
    for key, cell in geometry["rooms_px"].items():
        room = program[key]
        color = (
            "#98a9bd" if key in site["cores"] else ("#f8e2b7" if room["level"] == "open_space" else "#dae9f3")
        )
        face(shape(cell), color, key + "  " + room["name"])
    factor = 1000 / geometry["unit_mm_per_px"]
    for relation in geometry["relations"]:
        for witness in relation["witnesses"]:
            if witness["purpose"] in ("contact", "shared_wall"):
                continue
            points = [(i * factor, j * factor) for i, j in witness["segment_m"]]
            color = "#a35b9a" if witness["purpose"] == "service" else "#00846a"
            item = element(
                root,
                "polyline",
                {
                    "points": svg_points(points, project),
                    "stroke": color,
                    "stroke-width": "2.5",
                    "fill": "none",
                },
            )
            element(item, "title", label=relation["relation"] + "  " + witness["purpose"])
            if witness["purpose"] == "exterior":
                cx, cy = project(LineString(points).centroid.coords[0])
                element(root, "circle", {"cx": str(cx), "cy": str(cy), "r": "6", "fill": "#ce4225"})
    label(
        42,
        1093,
        17,
        "浅蓝  房间      浅黄  开放空间      灰蓝  固定核心      浅绿  避让区       "
        "红点  外门      绿线  通行开口      紫线  服务界面       悬停查看对象编号",
    )
    return tostring(root, encoding="unicode")
