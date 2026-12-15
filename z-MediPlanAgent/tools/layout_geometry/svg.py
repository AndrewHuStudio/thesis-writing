"""Render a schematic floor plan as a self-contained SVG."""

from math import floor, isfinite, log10
from xml.etree.ElementTree import Element, SubElement, tostring

from core.tools import ToolError

from .audit import fingerprint


PALETTE = ("#dbe9f3", "#dcece3", "#f3e7d5", "#e8e2f4", "#f2dfe4", "#dde8cc",
           "#f0e1ce", "#d4e7ec", "#eadcee", "#f1dfd6", "#e9ebc9", "#e3e6fa")
FLOW_COLORS = {"patient": "#205db6", "staff": "#7850a0", "clean_supply": "#218873",
               "soiled_material": "#854a28", "emergency": "#ab3340"}


def element(parent, name, attributes=None, label=None):
    child = SubElement(parent, name, attributes or {})
    child.text = label
    return child


def svg_points(points, project):
    return " ".join(f"{x:.4f},{y:.4f}" for x, y in map(project, points))


def polygon_path(parent, polygon, project, **style):
    path = " ".join(f"M {svg_points(ring, project)} Z" for ring in [polygon["exterior"], *polygon["holes"]])
    return element(parent, "path", {"d": path, "fill-rule": "evenodd", **style})


def evidence_lines(geometry):
    if geometry["type"] == "LineString":
        yield geometry["coordinates"]
    elif geometry["type"] == "MultiLineString":
        yield from geometry["coordinates"]
    elif geometry["type"] == "GeometryCollection":
        for part in geometry["geometries"]:
            yield from evidence_lines(part)


def points_of(layout):
    site = layout["site"]
    regions = [site["boundary"], *site["buildable_areas"], *layout["spaces"]]
    for row in regions:
        polygon = row["polygon"]
        for ring in [polygon["exterior"], *polygon["holes"]]:
            yield from ring
    for row in site["entrance_anchors"]:
        yield row["point"]
    for row in layout["openings"]:
        yield from row["segment"]


def scale_length(extent):
    order = 10 ** floor(log10(extent / 6))
    return max(value for value in (order, 2 * order, 5 * order) if value <= extent / 6)


def draw_labels(root, layout, measured, project, scale):
    for space in layout["spaces"]:
        row = measured[space["id"]]
        if row["status"] != "measured":
            continue
        x, y = project(row["label_point_m"])
        x0, y0, x1, y1 = row["bounds_m"]
        room_width, room_height = (x1 - x0) * scale, (y1 - y0) * scale
        font_size = min(13, room_width / max(len(row["name"]), 1) / 0.95, room_height / 3.4)
        if font_size >= 7:
            element(root, "text", {"x": str(x), "y": str(y - 1), "font-size": str(font_size),
                                   "text-anchor": "middle", "fill": "#1e293b"}, row["name"])
            if room_height > 34 and room_width > 38:
                element(root, "text", {"x": str(x), "y": str(y + font_size + 1), "font-size": "9",
                                       "text-anchor": "middle", "fill": "#486274"}, f"{row['area_m2']:.2f} m²")


def draw_witnesses(drawing, project, witnesses):
    def block(bounds, fill, role):
        x, y, u, v = bounds
        corners = [(x,y),(x,v),(u,v),(u,y)]
        element(drawing, "polygon", {"points": svg_points(corners, project), "stroke": "#ffffff",
                                    "fill": fill, "stroke-width": "0.9", "data-witness": role})

    for probe in witnesses.get("equipment", {}).values():
        if probe.get("status") == "passed" and (probe.get("witness") or {}).get("block"):
            block(probe["witness"]["block"], "#c3b6db", "equipment")
    for fit in witnesses["furniture"].values():
        if fit:
            for label, bounds in fit.get("items", {}).items():
                block(bounds, "#96b9c5", label)
            for label in ("bed", "desk"):
                if label in fit:
                    block(fit[label], "#96b9c5", label)
    for row in witnesses.get("interfaces", []):
        if row["kind"] == "service" and row.get("segment"):
            element(drawing, "polyline", {"points":svg_points(row["segment"], project),
                                         "data-service-id":row["id"], "stroke":"#bb6614","stroke-width":"4"})
    for hall in witnesses["waiting"].values():
        for seat in hall["seats"]:
            block(seat, "#88b79a", "seat")


def render_svg(layout, report, *, flow_ids=(), primary_ids=(), canvas_width=980, fixed=(), witnesses=None):
    """Render the exact assessed candidate. Requested routes appear as an optional overlay."""
    if report["layout"]["sha256"] != fingerprint(layout):
        raise ToolError("layout_render_mismatch", "The audit report belongs to different geometry")
    existing_flows = {row["flow_id"] for row in report["circulation"]}
    if unknown := set(flow_ids) - existing_flows:
        raise ToolError("layout_render_unknown_flow", "Requested flow IDs are not present in the report",
                        affected_entities=sorted(unknown))
    xs, ys = zip(*points_of(layout))
    west, east, south, north = min(xs), max(xs), min(ys), max(ys)
    xspan, yspan = east - west, north - south
    if not (isfinite(xspan) and isfinite(yspan)):
        raise ToolError("layout_render_invalid_extent", "The coordinate extent cannot be rendered")
    if type(canvas_width) is not int or canvas_width < 700:
        raise ToolError("layout_render_invalid_extent", "The canvas width must be at least 700 pixels")
    scale = min((canvas_width - 80) / max(xspan, 1), (canvas_width - 80) * 2 / 3 / max(yspan, 1))
    width, height = canvas_width, max(270, 140 + yspan * scale)
    left = (width - xspan * scale) / 2

    def project(point):
        return left + (point[0] - west) * scale, 66 + (north - point[1]) * scale

    root = Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": f"0 0 {width:g} {height:g}",
                           "width": str(width), "height": f"{height:g}", "role": "img",
                           "font-family": "Microsoft YaHei, Noto Sans CJK SC, sans-serif"})
    element(root, "title", label="MediPlan 楼层平面几何校验")
    element(root, "desc", label=f"Layout SHA-256 {report['layout']['sha256']}")
    element(root, "rect", {"width": "100%", "height": "100%", "fill": "#ffffff"})
    element(root, "text", {"x": "32", "y": "30", "font-size": "19", "fill": "#172637"}, "MediPlan 平面预览")
    errors = sum(row["severity"] == "error" for row in report["issues"])
    warnings = sum(row["severity"] == "warning" for row in report["issues"])
    summary = f"示意几何校验 · {len(layout['spaces'])} 个空间 · {errors} 个错误 · {warnings} 个提示"
    if witnesses and witnesses.get("note"):
        summary += " · " + witnesses["note"]
    element(root, "text", {"x": "32", "y": "50", "font-size": "12", "fill": "#526674"}, summary)
    drawing = element(root, "g", {"stroke-linejoin": "round", "stroke-linecap": "round"})
    site = layout["site"]
    polygon_path(drawing, site["boundary"]["polygon"], project, fill="#f7f9fa", stroke="#668091",
                 **{"stroke-width": "1.4", "stroke-dasharray": "8 4"})
    for row in site["buildable_areas"]:
        polygon_path(drawing, row["polygon"], project, fill="none", stroke="#769b92",
                     **{"stroke-width": "1.4", "stroke-dasharray": "4 4"})
    for row in fixed:
        color = "#b7d8bb" if row["kind"] != "core" else "#cbd0d9"
        path = polygon_path(drawing, row["polygon"], project, fill=color, stroke="#657787",
                            **{"data-fixed-id": row["id"]})
        element(path, "title", label=row["id"])
        pts = row["polygon"]["exterior"]
        x, y = project([sum(axis) / len(pts) for axis in zip(*pts)])
        label = {"core": "固定核心", "landscape": "景观", "court": "庭院"}[row["kind"]]
        element(drawing, "text", {"x":str(x), "y":str(y), "font-size":"12", "fill":"#354453",
                                  "text-anchor":"middle"}, label)
    measured = {row["id"]: row for row in report["spaces"]}
    local_errors = {identifier for row in report["issues"]
                    if row["code"] in {"space_overlap", "space_outside_site", "space_outside_buildable"}
                    for identifier in row["object_ids"]}
    group_colors = dict(zip(sorted({row["group_id"] for row in measured.values()}),
                            (PALETTE[index % len(PALETTE)] for index in range(len(measured)))))
    for row in layout["spaces"]:
        space = measured[row["id"]]
        invalid = space["status"] != "measured" or row["id"] in local_errors
        fill = group_colors[space["group_id"]]
        if row["id"] in primary_ids:
            fill = "#a6d3cb"
        elif space["type"] == "corridor":
            fill = "#e3edf3"
        elif space["type"] == "entrance":
            fill = "#f3d698"
        if invalid:
            fill = "#fae0df"
        path = polygon_path(drawing, row["polygon"], project, fill=fill, stroke="#ac333d" if invalid else "#283e50",
                            **{"stroke-width": "1.6", "data-space-id": row["id"], "data-group-id": space["group_id"]})
        element(path, "title", label=f"{space['name']} · {row['id']}")

    if witnesses:
        draw_witnesses(drawing, project, witnesses)
    for row in report["circulation"]:
        if row["flow_id"] in flow_ids and row["status"] == "realized":
            for part in row["parts"]:
                element(drawing, "polyline", {"points": svg_points(part["points_m"], project), "fill": "none",
                                             "stroke": FLOW_COLORS.get(row["kind"], "#486274"), "stroke-width": "1.8",
                                             "stroke-dasharray": "3 3", "data-flow-id": row["flow_id"]})
    for row in report["issues"]:
        if row["code"] == "required_access_missing" and "geometry" in row:
            for shared_wall in evidence_lines(row["geometry"]):
                line = element(drawing, "polyline", {"points": svg_points(shared_wall, project), "fill": "none",
                                                     "stroke": "#c32736", "stroke-width": "3",
                                                     "stroke-dasharray": "5 4", "data-issue": row["code"]})
                element(line, "title", label="必需门洞缺失 · " + " / ".join(row["object_ids"]))
    for row in report["openings"]:
        points = svg_points(row["segment_m"], project)
        if row["status"] == "valid":
            element(drawing, "polyline", {"points": points, "stroke": "#ffffff", "stroke-width": "4.4"})
        line = element(drawing, "polyline", {"points": points, "data-opening-id": row["id"],
                                           "stroke": "#078275" if row["status"] == "valid" else "#c32736",
                                           "stroke-width": "2.6"})
        element(line, "title", label=f"{row['id']} · {row['width_m']:.2f} m")
        if "approach" in row:
            element(drawing, "polyline", {"points": svg_points(row["approach"]["points_m"], project),
                                         "fill": "none", "stroke": "#078275", "stroke-dasharray": "4 3"})
    valid_entrances = set(report["entrances"]["valid_exterior_entrance_ids"])
    for row in site["entrance_anchors"]:
        x, y = project(row["point"])
        mark = element(drawing, "circle", {"cx": str(x), "cy": str(y), "r": "4",
                                           "fill": "#078275" if row["id"] in valid_entrances else "#c32736"})
        element(mark, "title", label=f"入口接近点 · {row['id']}")
    draw_labels(root, layout, measured, project, scale)
    baseline = height - 24
    bar = scale_length(max(xspan, yspan, 1))
    element(root, "line", {"x1": "34", "y1": str(baseline), "x2": str(34 + bar * scale), "y2": str(baseline),
                          "stroke": "#243648", "stroke-width": "3"})
    element(root, "text", {"x": str(42 + bar * scale), "y": str(baseline + 4), "font-size": "12",
                           "fill": "#425969"}, f"{bar:g} m")
    legend = ("虚线 场地及可建范围　青色 主交通　浅蓝 支路　黄色 入口　红色 未通过" if primary_ids else
              "虚线 用地与可建范围　绿色 有效开口　红色 未通过")
    if witnesses:
        legend = "虚线 用地与可建范围　绿色 有效开口与候诊座位　蓝灰 诊室家具　示意净尺寸，未计墙厚"
        if witnesses.get("equipment"):
            legend += "　紫色 设备试摆"
        if flow_ids:
            legend += "　彩色虚线 流线"
    element(root, "text", {"x": str(width - 32), "y": str(baseline + 4), "text-anchor": "end", "font-size": "12",
                           "fill": "#425969"}, legend)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(root, encoding="unicode") + "\n"
