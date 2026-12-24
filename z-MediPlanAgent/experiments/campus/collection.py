"""Render checked selections only. Prior floors are opened solely for side-by-side review."""

import json
import sys
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from .atlas import read
from .draw import W, H, TEAL, INK, DIM
from .plates import feedback, clinical, floor, pair, movement, evidence, synthesis, page, note
from .run import DATA, frozen
from layout_engine.validation import geometry_id
from layout_engine.gardens import exposure


def record(size, batch):
    q = json.loads((DATA / batch / (size + ".review.json")).read_bytes())
    if (
        not q["project"] == frozen(size)
        or not geometry_id(q["plan"]) == q["review"]["replay"] == q["info"]["selected"]["geometry_sha256"]
    ):
        raise ValueError("unverified plan")
    return q


def method(c, n, examples):
    p = page(
        c,
        n,
        "设计方法    /    证据与限度",
        "六种形制怎样进入设计",
        "表 3-2 与标注案例提供知识，几何工具落实连接",
    )
    rules = [
        ("厅式", "南充友豪医院", "集散、分诊和短联系围绕大厅组织，受可用服务面限制。"),
        ("街巷式", "李庄同济医院", "主次分流，将支路接入诊区，注意末端回折。"),
        ("医院街式", "杭州市第一人民医院桐庐院区", "用连续公共空间串起候诊、服务与中庭。"),
        ("庭廊式", "厦门大学附属中山医院", "沿庭组织接入点和环路，比较增加界面与绕行的代价。"),
        ("板块式", "上海东方医院", "紧凑拼接功能带，检查内部房间至外墙的距离。"),
        ("组团式", "南通市第一人民医院新院", "相对独立的单元经共享厅廊连接，复核跨区转运。"),
    ]
    for i, (name, source, meaning) in enumerate(rules):
        y = 1370 - i * 142
        p.text(80, y, name, 29, TEAL, True)
        p.text(264, y, source, 23, INK, True)
        p.text(264, y - 52, meaning, 22, DIM)
        p.path([(80, y - 96), (1135, y - 96)], "#d4dfe2", 1)
    p.text(80, 492, "标注中的三种尺度", 28, INK, True)
    for i, line in enumerate(
        [
            "02  嘉兴市第一医院   /   两处绿化庭院与门诊、急诊、住院等不同到达厅并存。",
            "28  广东省人民医院   /   医院街分段联系，门诊区有东西庭院与中庭。",
            "75  纳瓦尔克莱斯基层医疗中心   /   中央候诊厅与北侧、中央内庭院并置。",
        ]
    ):
        p.text(80, 419 - 66 * i, line, 22, DIM)
    p.text(80, 172, "依据论文正文表 3-2、第三章修订稿及训练集标注。未从像素推断尺寸。", 21, TEAL, True)
    for i, (title, paragraph) in enumerate(examples):
        y = 1370 - i * 255
        p.text(1220, y, title, 28, INK, True)
        note(p, 1220, y - 54, paragraph, 1056, 23, DIM, 5)
    c.showPage()


def build(path, cases, explanations):
    c = Canvas(str(path), pagesize=(W, H), pageCompression=1, invariant=1)
    c.setTitle("MediPlan V2   /   建筑空间组织自主构思")
    items = [(k, t, record(k[0], b)) for k, t, b, _ in cases]

    def mark(n, title):
        c.bookmarkPage(str(n))
        c.addOutlineEntry(title, str(n))

    n = 0
    for k, title, q in items:
        n += 1
        mark(n, k + " " + title)
        floor(c, n, k, title, q)
    n += 1
    mark(n, "整体形制与交通骨架")
    synthesis(c, n, [v for v in items if v[0].startswith("L")][:3])
    old = {s: read(s, "frontage") for s in "LMS"}
    for q in old.values():
        q["review"] = dict(metrics=exposure(q["plan"]))
    n += 1
    mark(n, "实际医疗行程")
    movement(c, n, [(k, q) for k, _, q in items if k.startswith("L")][:3], old["L"])
    for (k, t, q), (_, _, _, brief) in zip(items, cases, strict=True):
        n += 1
        mark(n, k + " 深进深与交通对照")
        pair(c, n, k, q, old[k[0]], brief)
    n += 1
    mark(n, "急救与留观的同廊验证")
    clinical(c, n, next(v for k, t, v in items if k == "L4"))
    n += 1
    mark(n, "重排组团前后")
    feedback(c, n, items)
    n += 1
    mark(n, "智能体决策与回执")
    evidence(c, n, items)
    n += 1
    mark(n, "形制知识与指标口径")
    method(c, n, explanations)
    c.save()


if __name__ == "__main__":
    config = json.loads(Path(sys.argv[1]).read_text("utf8"))
    build(sys.argv[2], config["cases"], config["explanations"])
