"""A single paper-sized, self-contained UTF-8 SVG with printable room index."""
from math import ceil
from xml.etree.ElementTree import Element, SubElement, tostring

from infrastructure.data import require
from services.geometry.inputs import mm
from .plan import AMBER, INK, MUTED, TEAL, draw_plan, label, line, rect, symbol

REVIEWS = {
    "structure_and_spans": "结构与跨度",
    "opening_dimensions_and_clearances": "开口尺寸与净空",
    "turning_and_equipment_access": "转弯与设备通行",
    "professional_code_review": "规范与专业审查",
    "gross_area_review": "建筑面积复核",
    "outdoor_use_review": "室外功能与使用条件复核",
    "circulation_review": "分流与服务范围复核",
    "journey_sequences": "行程序列待核",
}


COLUMN = 136
PAPERS = ((420, 297), (594, 420), (841, 594), (1189, 841))


def schedule(brief, geometry, boxes, numbers):
    rows = []

    def add(text, heading=False):
        require(text.isprintable(), "invalid_label")
        for i in range(0, len(text), 36):
            rows.append((text[i:i + 36], heading))

    add("房间索引    图号 / 原始 ID / 名称 / 面积", True)
    rooms = {room["id"]: room for room in brief["rooms"]}
    for rid, number in numbers.items():
        x, y, u, v = boxes[rid]
        area = (u - x) * (v - y) / 1e6
        add(f'{number}   {rid}   {rooms[rid]["name"]}   {area:.2f} m²')
    add("建筑入口    编号 / 角色 / 房间图号 / 通行对象", True)
    for entry in geometry["entrances"]:
        add(f'{entry["id"]}   {entry["role"]}   {numbers[entry["room"]]}   '
            + "、".join(entry["actors"]))
    if geometry["openings"]:
        add("墙上开口    两侧房间图号 / 类型 / 通行对象", True)
        kinds = {"door": "门", "controlled_door": "受控门", "window": "服务窗（不通行）"}
        for item in geometry["openings"]:
            add(f'{numbers[item["a"]]} — {numbers[item["b"]]}   {kinds[item["kind"]]}   '
                + "、".join(item["actors"]))
    return rows


def arrange(boxes, column, count):
    dx, dy = [max(b[k + 2] for b in boxes.values()) - min(b[k] for b in boxes.values())
              for k in (0, 1)]
    # Size the page from the drawing and index. Never rescale individual rooms.
    for width, height in PAPERS:
        capacity = (height - 99) // 6
        columns = ceil(count / capacity)
        split = width - 10 - columns * COLUMN
        capacity = ceil(count / columns)
        for scale in (25, 50, 75, 100, 150, 200):
            if ((dx + column) / scale > split - 50 or (dy + column) / scale > height - 124
                    or scale > 100 and width < 1189):
                continue
            reserve = max(column / scale, 4.5) + 2
            if all((r - x) / scale >= 10.8 + reserve and (t - y) / scale >= 5 + reserve
                   for x, y, r, t in boxes.values()):
                return (width, height, capacity, split, scale,
                        (split + 19 - dx / scale) / 2, (height - 32 - dy / scale) / 2)
    require(False, "exceeds_readable_sheet")


def key(root, x, y):
    rect(root, x, y - 1.6, 3.2, 3.2, INK)
    label(root, x + 5, y + 1, "柱")
    line(root, (x + 16, y), (x + 24, y), .65, INK)
    label(root, x + 26, y + 1, "墙线")
    for i, (kind, title) in enumerate([("door", "门"), ("controlled_door", "受控门"),
                                       ("window", "服务窗"), ("entrance", "建筑入口")]):
        start = x + 44 + i * 32
        symbol(root, kind, (start, y), (start + 9, y))
        label(root, start + 11, y + 1, title)


def render(brief, geometry, receipt, source):
    require("representation" not in geometry, "unsupported_drawing_geometry")
    boxes = {row["id"]: tuple(map(mm, row["bounds"])) for row in geometry["rooms"]}
    names = {row["id"]: row["name"] for row in brief["rooms"]}
    numbers = {rid: f"{i:03d}" for i, rid in enumerate(sorted(boxes), 1)}
    rows = schedule(brief, geometry, boxes, numbers)
    column = mm(geometry["column_grid"]["column_size"])
    width, height, capacity, split, scale, left, top = arrange(boxes, column, len(rows))
    pending = receipt["pending"]
    state = "待专业复核" if pending else "未签审"
    root = Element("svg", xmlns="http://www.w3.org/2000/svg", width=f"{width}mm",
                   height=f"{height}mm", viewBox=f"0 0 {width} {height}",
                   **{"data-status": "pending_review" if pending else "selected",
                      "data-completed": "false", "data-scale": str(scale),
                      "data-candidate-id": receipt["candidate_id"],
                      "data-input-digest": receipt["input_digest"],
                      "data-geometry-digest": receipt["geometry_digest"],
                      "font-family": "Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif",
                      "xml:space": "preserve"})
    SubElement(root, "title").text = f"建筑平面研究图 · {state} · 未完成"
    SubElement(root, "desc").text = " / ".join(pending)
    rect(root, 0, 0, width, height, "#ffffff")
    rect(root, 12, 10, 2, 14, TEAL)
    label(root, 19, 17, "建筑平面研究图", 6, bold=True)
    label(root, 19, 24, f"MediPlan V2    /    {len(boxes)} 个空间    /    1:{scale}    /    1 of 1",
          3.5, MUTED)
    label(root, width - 13, 17, f"{state}   ·   未完成   ·   不用于施工", 5, AMBER, "end", True)
    label(root, width - 13, 24, "   /   ".join(REVIEWS[k] for k in pending) or "未签发",
          3.3, AMBER, "end")
    line(root, (12, 30), (width - 12, 30), .45, INK)
    draw_plan(root, geometry, boxes, names, numbers, scale, left, top)
    index = SubElement(root, "g", id="index")
    for i, (text, heading) in enumerate(rows):
        col, num = divmod(i, capacity)
        x, y = split + col * COLUMN, 40 + num * 6
        if num == 0:
            line(index, (x, 35), (x, height - 58), .22, "#bac8ce")
        if heading:
            rect(index, x + 2, y - 4.3, COLUMN - 5, 5.9, "#e4f1f0")
        label(index, x + 5, y, text, 3.1, TEAL if heading else INK, bold=heading)

    line(root, (12, height - 53), (width - 12, height - 53), .4, INK)
    key(root, 13, height - 45)
    label(root, 13, height - 37, "墙线按房界绘制，尺寸按房界外包标注。门窗只示开口，未定开启方式。",
          3.1, MUTED)
    # Scale bar with a labelled real length, valid even on a reduced print.
    metres = max(1, round(40 * scale / 1000))
    bar = metres * 1000 / scale
    x = width - 15 - bar
    for i in range(4):
        rect(root, x + i * bar / 4, height - 45, bar / 4, 2, INK if i % 2 == 0 else "#a1b7c3")
    label(root, x, height - 38, "0")
    label(root, x + bar, height - 38, f"{metres} m", anchor="end")
    label(root, x - 10, height - 42, f"原幅 {width} × {height} mm   /   100% 打印", anchor="end")
    notes = [*source, "候选  " + receipt["candidate_id"]]
    require(len(notes) <= 4 and all(len(note) <= 110 for note in notes), "source_too_long")
    for i, note in enumerate(notes):
        label(root, 13, height - 29 + 6 * i, note, 3.1, MUTED)
    return tostring(root, encoding="utf-8", xml_declaration=True)
