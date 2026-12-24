"""Render independently checked unit probes and newly published agent cases."""

from itertools import groupby
import json
import sys
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from shapely import box, union_all
from core.store import Store
from core.workspace import ACCEPTANCE
from layout_engine.boundaries import INTERIOR
from layout_engine.cluster_review import structure
from layout_engine.validation import measure, geometry_id
from tools.group_design import handoff
from .atlas import north, bar
from .draw import W, H, Pen, Map, TEAL, DIM, INK, RED, GOLD, ZONE
from .plates import bounds, note
from .run import frozen
from .departments import samples, offline

DATA = ACCEPTANCE / "sites-1223"


def page(c, tag, title, detail):
    p = Pen(c)
    p.rect(70, 1580, 10, 46, TEAL)
    p.text(104, 1604, "MEDIPLAN     /     2026.12.23      +      " + tag, 24, TEAL, True)
    p.text(70, 1515, title, 48, INK, True)
    p.text(W - 70, 1515, detail, 24, DIM, False, "right", 760)
    p.path([(70, 1455), (W - 70, 1455)], INK, 2)
    p.path([(70, 102), (W - 70, 102)], INK, 1)
    p.text(
        74,
        55,
        "房号与净面积（㎡）     /     蓝色直连门     紫色工作门     橙色服务窗     青色公众门     红色建筑入口     黑点为柱",
        21,
        DIM,
    )
    p.text(
        W - 75, 55, f"离线复核    ·    未作规范审查         {c.getPageNumber():02}", 21, TEAL, True, "right"
    )
    return p


def unit_sheet(c, key, plans):
    title, caption = {
        "B": (
            "内科  /  五间诊室怎样共享候诊？",
            "两案都保留处置与工作间的直接联系。右图的候诊室直接朝向科内分配厅，可从这里分别进入两条诊廊。",
        ),
        "G": (
            "影像  /  机房与控制室如何成组？",
            "两案都保留 CT、DR 各自的控制门。右图将两个设备组分开，候诊开向共同前厅。设备净空、屏蔽和医护专用通道未核实。",
        ),
        "J": (
            "药事  /  取药窗口背后怎样供应？",
            "两案都由取药、调剂、药库形成连续工作链。右图把等候和取药窗口转向同一分配厅。未排入实际工位和排队设施。",
        ),
    }[key]
    p = page(c, "M    /    单元原型", title, "研究者指定关系    ·    几何工具独立试排")
    q = frozen("M")
    p.path([(W / 2, 340), (W / 2, 1410)], "#c7d8db", 1.2)
    for index, (_, mode, f) in enumerate(plans):
        x = 90 + index * 1140
        p.text(x, 1388, ["A    单廊接入", "B    前厅分配"][index], 30, TEAL, True)
        posts = union_all([box(a - 0.18, b - 0.18, a + 0.18, b + 0.18) for a, b in f["columns"]])
        clear = {k: box(*r).buffer(-INTERIOR).difference(posts).area for k, r in f["boxes"].items()}
        data = dict(project=q, plan=f, clear=clear)
        m = Map(c, data, bounds(data), (x + 65, 404, 945, 862))
        m.floor()
        l, b, _, t = f["boxes"][f["entry"]]
        a, y = m.at((l, (b + t) / 2))
        m.path([(a - 46, y), (a - 4, y)], TEAL, 5)
        m.path([(a - 15, y - 9), (a - 4, y), (a - 15, y + 9)], TEAL, 4)
        bar(p, m.scale, x, 340)
    p.text(90, 234, "读图", 26, TEAL, True)
    note(p, 196, 234, caption, 2000, 26)
    p.text(196, 157, "箭头标示拟接入侧，实际建筑门位在整栋组合后确定。两图分别定标。", 21, DIM)
    c.showPage()


def floor_sheet(c, size, label, case, expected_errors=()):
    f = case["plan"]
    project = frozen(size)
    check = measure(project, case["intent"], f)
    if check["errors"] != list(expected_errors):
        raise ValueError(check["errors"])
    data = dict(project=project, plan=f, clear=check["clear"])
    p = page(
        c,
        size + "    /    首层组合",
        project["commission"] + "   ·   " + str(len(f["access"])) + " 间功能房",
        label,
    )
    m = Map(c, data, bounds(data), (118, 224, 1600, 1150))
    m.floor()
    m.arrivals(links=False)
    north(p, 1704, 1398)
    bar(p, m.scale, 112, 149)
    p.text(1795, 1390, "公共交通与入口", 29, TEAL, True)
    p.text(
        1795,
        1320,
        f'{len(case["intent"]["units"])} 个组团   /   {sum(k.startswith("$street") for k in f["boxes"])} 条公共街',
        24,
        INK,
    )
    p.text(
        1795,
        1270,
        f'轮廓面积 {check["footprint"]:,.1f} ㎡    ·    主厅 {check["clear"]["$hall"]:.1f} ㎡',
        21,
        DIM,
    )
    for i, g in enumerate(project["layout_site"]["entrance_anchors"], 1):
        e = f["entries"][g["id"]]
        hit = e["space"] == e["target"]
        p.text(
            1795,
            1240 - 48 * i,
            f'{i}   {g["label"]}   /   {f["names"][e["space"]]}   ' + ("目标接入" if hit else "偏离目标"),
            21,
            INK if hit else RED,
            limit=490,
        )
    p.text(1795, 859, "功能分区", 27, TEAL, True)
    zones = sorted({r["zone"] for r in project["rooms"].values()})
    for i, k in enumerate(zones):
        x = 1795 + i // 7 * 267
        y = 791 - 46 * (i % 7)
        p.rect(x, y - 10, 33, 20, ZONE[k][0])
        p.text(x + 45, y, ZONE[k][1], 20, INK, limit=205)
    counts = structure(f)
    print(
        label, counts, check["footprint"], check["relations"]["adopted"], len(check["relations"]["relaxed"])
    )
    p.text(
        1795,
        467,
        f'分配厅 {counts["foyers"]} 处    ·    诊廊 {counts["clinical_corridors"]} 条',
        22,
        TEAL,
        True,
    )
    if expected_errors:
        p.text(1795, 416, "复核未通过", 26, RED, True)
        note(
            p,
            1795,
            356,
            "已发布方案在复核时发现，W05 与 W06 之间的工作门只授予医护权限，未落实明确要求的污物通行。此图仅供追查误判，不能作为合格方案。",
            482,
            21,
            lines=7,
        )
        c.showPage()
        return
    p.text(1795, 414, "复核边界", 26, TEAL, True)
    caption = "剔除科内通道后，公共街与大厅连通。红字表示入口没有直接落在目标组团。"
    if size == "L":
        caption += "急救五段均可通行，仅核验工作人员权限和中心线避柱。病床转弯及设备占位未验证。"
    else:
        caption += f'本案未设急救专项任务。直接通行门 {len(case["intent"]["direct"])} 樘，窗口 {len(case["intent"]["care"]["windows"])} 处。'
    if case.get("control", {}).get("rotate_units"):
        caption += "内科单元转向，候诊仍直面分配厅，两条诊廊与其他科室垂直。"
    note(p, 1795, 369, caption, 490, 21, lines=7)
    c.showPage()


def agent(batch, size):
    d = DATA / batch
    result = json.loads((d / (size + ".result")).read_bytes())
    if result["status"] != "completed" or not result["delivery"]["current"]:
        raise ValueError("not a completed delivery")
    store = Store(d / (size + ".sqlite3"))
    if batch == "verify" and size == "M":
        f = store.read(["floor_layout"])["floor_layout"][1]
        source = store.read_revision("ground_study", f["delivery"]["study_revision"])[0]
        if (
            source["trials"][f["delivery"]["candidate"] - 1]["plan"] != f["plan"]
            or geometry_id(f["plan"]) != f["delivery"]["geometry_sha256"]
        ):
            raise ValueError("unconfirmed source")
    else:
        f = handoff(store)["floor"]
    if frozen(size) != store.read(["project"])["project"][1]:
        raise ValueError("changed schedule")
    return f


def render(path, runs):
    c = Canvas(str(path), pagesize=(W, H))
    c.setTitle("MediPlan | 12 月 23 日空间组团试验")
    c.unit_book = True
    for k, plans in groupby(samples(), lambda t: t[0]):
        unit_sheet(c, k, plans)
    for size, rotation in [("M", False), ("M", True), ("L", False), ("S", False)]:
        case = offline(size, rotation=rotation)
        label = "离线组装试验   /   研究者指定关系，未作智能体选案"
        if size == "M":
            label = "同一组科室关系   /   离线对照   ·   " + (
                "允许单元旋转" if rotation else "固定单元方向"
            )
        floor_sheet(c, size, label, case)
        record = DATA / ("offline-" + size + "-" + geometry_id(case["plan"])[:12] + ".json")
        if not record.exists():
            record.write_text(json.dumps(case, ensure_ascii=False), "utf8")
        print(size, geometry_id(case["plan"])[:12])
    for run in runs:
        batch, size = run.split("/")
        f = agent(batch, size)
        if run == "verify/M":
            floor_sheet(c, size, "误判复盘   /   旧版选案，权限复核未通过", f, ["unrealized work W05 W06"])
            continue
        floor_sheet(c, size, f'智能体选案   /   {batch}   ·   候选 {f["delivery"]["candidate"]}', f)
    c.save()


if __name__ == "__main__":
    render(Path(sys.argv[1]), sys.argv[2:])
