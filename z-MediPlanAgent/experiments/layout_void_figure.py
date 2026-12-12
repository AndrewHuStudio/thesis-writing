"""Plot recorded boundaries and classified voids. All panels have a common scale."""
from pathlib import Path
import sys
from xml.etree.ElementTree import Element, SubElement, ElementTree

from shapely import Polygon, union_all

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.layout_evidence import C, read, shape


def label(root, x, y, value, size=16, weight="400"):
    SubElement(root, "text", x=str(x), y=str(y), fill="#163047",
               style=f"font-size:{size}px;font-weight:{weight}").text = value


def panel(svg, y, source, header, detail):
    src = C / source
    layout = read(src / "floor_layout.json")
    types = {s["id"]: s["type"] for s in read(src / "audit.json")["spaces"]}
    rooms = {s["id"]: shape(s) for s in layout["spaces"]}
    union = union_all(list(rooms.values()))
    shell = Polygon(union.exterior)
    site = union_all([shape(s) for s in layout["site"]["buildable_areas"]])
    x0, y0, x1, y1 = union.bounds
    scale = 12
    assert (x1-x0) * scale <= 550 and (y1-y0) * scale <= 288

    def draw(geom, fill, stroke="none", width=0):
        if geom.is_empty:
            return
        if geom.geom_type != "Polygon":
            for part in getattr(geom, "geoms", []):
                draw(part, fill, stroke, width)
            return
        rings = [geom.exterior, *geom.interiors]
        d = " ".join("M" + " L".join(f"{310+(x-(x0+x1)/2)*scale:.2f},{y+155-(v-(y0+y1)/2)*scale:.2f}"
                                    for x, v in ring.coords) + "Z" for ring in rings)
        SubElement(svg, "path", d=d, fill=fill, stroke=stroke,
                   **{"fill-rule": "evenodd", "stroke-width": str(width)})

    draw((union.convex_hull - shell) & site, "#f7e4bd")
    draw((shell - union) & site, "#d34939")
    draw((shell - union) - site, "#64748b")
    for k, poly in rooms.items():
        color = {"corridor": "#a6d6d3", "hall": "#dceac8"}.get(types[k], "#edf2f6")
        draw(poly, color, "#466078", 1)
    draw(shell, "none", "#153b51", 1.8)
    label(svg, 625, y+76, header, 23, "700")
    for index, line in enumerate(detail):
        label(svg, 625, y+122+index*29, line, 17)
    label(svg, 625, y+272, source, 14)
    SubElement(svg, "path", d=f"M30 {y+311}h1020", stroke="#c6d4dd")


def main(dest):
    root = Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 1080 1100",
                   width="1080", height="1100", style="font-family:Microsoft YaHei, sans-serif")
    SubElement(root, "rect", width="1080", height="1100", fill="white")
    label(root, 30, 43, "空白的三种来源", 28, "700")
    for x, c, t in [(30, "#d34939", "围合内未占用的可建地"), (279, "#64748b", "不可建孔洞"),
                    (445, "#f7e4bd", "凸包内向外敞开的余地"), (707, "#a6d6d3", "走廊"), (808, "#dceac8", "厅")]:
        SubElement(root, "rect", x=str(x), y="70", width="19", height="16", fill=c)
        label(root, x+27, 84, t)
    SubElement(root, "path", d="M947 82h60", stroke="#163047", **{"stroke-width": "4"})
    label(root, 1015, 87, "5 m")
    panel(root, 105, "optimization-17/formal17/frontage", "A   内环被计作外墙",
          ["护士站左侧的孔洞只有 1 × 2.5 m。", "两间房各有 1 m 边界朝向这里。", "排除内环后，临外圈房间从 5 间降到 3 间。"])
    panel(root, 420, "bent-21/formal21/compact", "B   折形交通留下四处空隙",
          ["三条缝各宽 0.5 m，合计 6.75 m²。", "右下方另有一处 4 × 4 m 的空白。", "未给定用途，不能据形状认定为庭院。"])
    panel(root, 735, "sites/hole/compact", "C   场地本身要求留空",
          ["灰色部分是输入中禁止建设的 20 m²。", "24.75 m² 围合区内仍有 4.75 m² 可建余地。", "两者应分开核算，不能整体填入房间。"])
    label(root, 30, 1080, "依据 02C 实例多边形重绘，统一比例。仅示空间占用及边界，不示门洞、墙厚或用地红线。", 15)
    ElementTree(root).write(dest, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
