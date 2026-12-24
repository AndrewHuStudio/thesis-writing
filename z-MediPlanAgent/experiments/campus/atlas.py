"""Generate a measured, vector-only review set from verified, published floors."""

import json
import sys
from pathlib import Path
from math import floor, log10
from reportlab.pdfgen.canvas import Canvas
from shapely import box, union_all
from layout_engine.site import redline
from layout_engine.validation import fingerprint, geometry_id
from .draw import Pen, Map, W, H, INK, DIM, TEAL, RED, WHITE, ZONE, BG
from .run import DATA, frozen

NAMES = {"staff": "医护", "waste": "污物回收", "logistics": "物资供应"}


def read(s, batch):
    data = json.loads((DATA / batch / (s + ".checked.json")).read_bytes())
    info = data["info"]
    if fingerprint(frozen(s)) != info["project_digest"] or data["project"] != frozen(s):
        raise ValueError("wrong source")
    if info["selected"]["geometry_sha256"] != geometry_id(data["plan"]):
        raise ValueError("wrong geometry")
    return data


def header(p, n, s, title, sub):
    p.text(75, H - 60, "MEDIPLAN    /    02      +      首层设计实验        2026.12.22", 21, TEAL, True)
    p.text(72, H - 139, title, 51, INK, True)
    p.text(W - 75, H - 139, sub, 23, DIM, False, "right", 1030)
    p.path([(74, H - 192), (W - 74, H - 192)], INK, 2.3)
    p.path([(74, 91), (W - 74, 91)], DIM, 1)
    p.text(
        75,
        50,
        "综合医院与社区医疗建筑    /    冻结场地与首层任务书     ·     实验设计，未经规范审查",
        19,
        DIM,
    )
    p.text(W - 75, 50, f"{s}      /      {n:02d}", 25, INK, True, "right")


def bar(p, scale, x=105, y=134):
    length = 185 / scale
    unit = 10 ** floor(log10(length))
    n = max(i * unit for i in (1, 2, 5, 10) if i * unit <= length)
    for i in range(4):
        p.rect(x + n * scale * i / 4, y, n * scale / 4, 8, INK if not i % 2 else WHITE, INK, 1)
    p.text(x + n * scale + 12, y + 4, f"{n:g} m", 16, DIM)


def north(p, x=1645, y=1400):
    p.path([(x, y), (x + 10, y - 41), (x, y - 34), (x - 10, y - 41)], INK, 1, INK)
    p.text(x, y + 19, "N", 20, INK, True, "mid")


def overview(c, s, data, n):
    p = Pen(c)
    prog, info = data["project"], data["info"]
    site = prog["layout_site"]
    x, y, u, v = redline(prog).bounds
    header(
        p,
        n,
        s,
        s + "    " + prog["commission"] + "    /    首层总平面",
        f"红线外包 {u - x:g} × {v - y:g} m     ·     退让 {min(site['setbacks'])}–{max(site['setbacks'])} m     ·     北向朝上",
    )
    tie = [g["road_point"] for g in site["entrance_anchors"]]
    extent = (
        min(x, *[t[0] for t in tie]),
        min(y, *[t[1] for t in tie]),
        max(u, *[t[0] for t in tie]),
        max(v, *[t[1] for t in tie]),
    )
    m = Map(c, data, extent, (145, 235, 1450, 1160))
    m.site()
    m.floor()
    m.arrivals()
    bar(p, m.scale)
    north(p)
    p.text(
        1610,
        135,
        "圈号为建筑实际入口    ·    空心点为道路接驳    ·    实心点为场地门",
        17,
        DIM,
        align="right",
    )
    a = 1730
    p.path([(a - 42, 134), (a - 42, 1455)], "#cad7d9", 1)
    p.text(a, 1432, "首层外墙占地", 22, TEAL, True)
    p.text(a, 1360, f"{info['footprint']:,.1f}  ㎡", 52, INK, True)
    for i, (title, value) in enumerate(
        [
            ("红线面积", f"{info['redline']:,.1f}  ㎡"),
            ("可建面积", f"{info['buildable']:,.1f}  ㎡"),
            ("占红线  /  占可建", f"{info['coverage']:.1%}   /   {info['use_ratio']:.1%}"),
            ("功能房间  /  净面积", f"{info['rooms']} 间   /   {info['room_net']:,.1f}  ㎡"),
            ("主厅净面积  /  同时人数", f"{info['hall']:.1f} ㎡   /   {prog['brief']['occupants']} 人"),
            ("室内任务  /  等权平均", f"{info['paths']} 条   /   {info['mean']:.1f} m"),
        ]
    ):
        p.text(a, 1286 - i * 46, title, 21, DIM)
        p.text(W - 75, 1286 - i * 46, value, 22, INK, True, "right")
    p.path([(a, 1017), (W - 74, 1017)], "#bdcfd3", 1)
    p.text(a, 975, "建筑入口与实际首达空间", 24, TEAL, True)
    for i, g in enumerate(site["entrance_anchors"]):
        row = info["arrivals"][g["id"]]
        yy = 922 - i * 47
        p.dot(a + 14, yy, 13, RED if g["id"] == "emergency" else TEAL)
        p.text(a + 14, yy, i + 1, 16, WHITE, True, "mid")
        p.text(a + 47, yy, g["label"], 21, INK, True, limit=135)
        p.text(W - 75, yy, row["space"], 20, DIM, align="right", limit=355)
    missed = [g["label"] for g in site["entrance_anchors"] if not info["arrivals"][g["id"]]["matched"]]
    shared = len({a["space"] for a in info["arrivals"].values()}) < len(info["arrivals"])
    if missed:
        p.text(a, 679, "未直达目标联系空间    " + "、".join(missed), 18, RED, True, limit=555)
    elif shared:
        p.text(a, 679, "多扇门共用首达空间，仍须核查洁污交叉。", 18, RED, True, limit=555)
    p.path([(a, 639), (W - 74, 639)], "#bdcfd3", 1)
    p.text(a, 595, "功能分区", 24, TEAL, True)
    zones = {r["zone"] for r in prog["rooms"].values()}
    for i, k in enumerate(sorted(zones)):
        col = 0 if i < (len(zones) + 1) // 2 else 1
        xx = a + col * 297
        yy = 544 - (i - col * ((len(zones) + 1) // 2)) * 42
        color, label = ZONE[k]
        p.rect(xx, yy - 11, 26, 22, color)
        p.text(xx + 38, yy, label, 19, INK, limit=234)
    p.path([(a, 229), (a + 44, 229)], RED, 3)
    p.text(a + 61, 229, "用地红线", 18, DIM)
    p.path([(a + 205, 229), (a + 249, 229)], TEAL, 3, dash=[8, 4])
    p.text(a + 269, 229, "实际可建边界", 18, DIM)
    p.text(a, 184, "灰点划线为参考柱网，深色方块为柱。房间数值为净面积（㎡）。", 16, DIM, limit=575)
    p.text(a, 143, "室外虚线只核对可达性，场地及道路均为合成实验条件。", 16, DIM)
    c.showPage()


def detail(c, data, n, left):
    p = Pen(c)
    plan = data["plan"]
    centre = plan["boxes"]["$hall"]
    shape = union_all([box(*r) for r in plan["boxes"].values()])
    x, y, u, v = shape.bounds
    x, u = (x, centre[2]) if left else (centre[0], u)
    suffix = "西翼" if left else "东翼"
    header(
        p,
        n,
        "L",
        "L    大型综合医院    /    " + suffix + "放大",
        "两页在主厅重叠    ·    房间编号和净面积以实际轴线、墙厚及柱位复算",
    )
    m = Map(c, data, (x, y, u, v), (130, 195, 1380, 1190))
    a, b = m.at((x, y))
    w, h = (u - x) * m.scale, (v - y) * m.scale
    c.saveState()
    clip = c.beginPath()
    clip.rect(a - 40, b - 45, w + 80, h + 90)
    c.clipPath(clip, stroke=0)
    m.floor(wing="left" if left else "right")
    m.arrivals(False)
    c.restoreState()
    p.rect(1570, 110, 760, 1370, WHITE)
    p.text(1620, 1410, suffix + "单元及房间净面积", 29, TEAL, True)
    p.text(1620, 1347, "按主入口至后场的顺序排列，公共联系空间另计。", 20, DIM)
    y0 = 1277
    rooms = data["project"]["rooms"]
    for i, keys in enumerate(data["intent"]["left" if left else "right"], 1):
        p.text(1620, y0, f"{i:02d}", 19, TEAL, True)
        p.path([(1665, y0), (2295, y0)], "#cddee0", 1)
        for k in keys:
            y0 -= 40
            u = data["project"]["services"][k]
            ids = [j for j, r in rooms.items() if r["service"] == k]
            p.rect(1675, y0 - 12, 26, 24, ZONE[u["zone"]][0])
            p.text(1715, y0, k + "    " + u["name"], 22, INK, True, limit=288)
            p.text(
                2295,
                y0,
                f"{len(ids)} 间     {sum(data['clear'][j] for j in ids):,.1f} ㎡",
                21,
                DIM,
                align="right",
            )
        y0 -= 49
    bar(p, m.scale, 215)
    p.text(1620, 202, "墙上绿色短线为公共门位，紫色为工作门位。", 18, DIM)
    p.text(1620, 155, "此页只展示局部，红线、道路及入口编号见第 1 页。", 18, DIM)
    c.showPage()


def flows(c, s, d, n, ids):
    p = Pen(c)
    header(
        p,
        n,
        s,
        s + "    " + d["project"]["commission"] + "    /    室内行程",
        "单任务全程，往返重合段按实际次数计长    ·    每条路线独立绘制",
    )
    bounds = union_all([box(*r) for r in d["plan"]["boxes"].values()]).bounds
    for i, idx in enumerate(ids):
        row = d["walks"][idx - 1]
        a = 94 + i % 2 * 1145
        y = 824 if i < 2 else 139
        color = [TEAL, "#b5532f", "#405cbe", "#924766"][i]
        p.text(a, y + 603, row["id"] + "     " + NAMES.get(row["role"], row["role"]), 28, color, True)
        p.text(a + 1032, y + 603, f"{row['indoor']:.1f} m", 28, color, True, "right")
        p.path([(a, y + 569), (a + 1032, y + 569)], "#bdcdd2", 1.5)
        m = Map(c, d, bounds, (a + 12, y + 87, 1007, 442))
        m.floor(False, False)
        m.route(row, color)
        names = [d["plan"]["names"][k] for k in row["stops"][1:-1]]
        gate = next(
            g["label"] for g in d["project"]["layout_site"]["entrance_anchors"] if g["id"] == row["gate"]
        )
        p.text(
            a + 516, y + 28, "  →  ".join([gate + "入口", *names, "原门返回"]), 20, INK, False, "mid", 1045
        )
    c.showPage()


def notes(c, cases, n):
    p = Pen(c)
    header(
        p,
        n,
        "LMS",
        "复核    /    同一任务书下的设计代价",
        "候选按各场地的试排版本单独编号    ·    统计取自正式选案",
    )
    cols = [75, 850, 1625]
    for x, (s, d) in zip(cols, cases.items()):
        i = d["info"]
        b = d["project"]["brief"]
        j = i["selected"]
        p.text(x, 1395, s + "   " + d["project"]["commission"], 33, INK, True)
        p.text(
            x,
            1320,
            f"试排第 {j['study_revision']} 版    /    候选 {j['candidate']}     ·     {i['rooms']} 间      {i['paths']} 条行程",
            21,
            TEAL,
            True,
        )
        p.path([(x, 1275), (x + 680, 1275)], TEAL, 2)
        rows = [
            ("峰时到达假设", f"{b['peak_hour']} 人次/h"),
            ("陪同系数  /  停留时间", f"{b['escorts']}    /    {b['dwell_minutes']} min"),
            ("厅内活动净面积假设", f"{b['per_person']} ㎡/人"),
            ("主厅下限  →  实测", f"{b['lobby']}   →   {i['hall']:.1f} ㎡"),
            ("任务净面积  →  房间实测", f"{b['room_net']:,}   →   {i['room_net']:,.1f} ㎡"),
            (
                "入口到达目标空间",
                f"{sum(e['matched'] for e in i['arrivals'].values())} / {len(i['arrivals'])}",
            ),
            ("调整位置的单元", f"{len(i['adjusted'])} / {len(d['project']['services'])}"),
            ("未贴墙柱  /  柱总数", f"{i['columns']['free_posts']} / {i['columns']['count']}"),
            ("封闭残洞  /  可疑凹口", f"{i['axes']} 处    /    {i['recess']:.1f} ㎡"),
        ]
        for m, (key, val) in enumerate(rows):
            yy = 1220 - m * 55
            p.text(x, yy, key, 22, DIM)
            p.text(x + 680, yy, val, 22, INK, True, "right")
        p.text(x, 665, "最长的三条任务", 23, TEAL, True)
        for m, t in enumerate(sorted(d["walks"], key=lambda t: -t["indoor"])[:3]):
            yy = 606 - 48 * m
            p.text(x, yy, t["id"] + "   " + NAMES.get(t["role"], t["role"]), 21, INK, True)
            p.text(x + 680, yy, f"{t['indoor']:.1f} m", 21, INK, True, "right")
        if i["batch"] == "frontage":
            issue = {
                "L": "急诊和留观分处两翼，转运绕行。污物门接公共通道。",
                "M": "补给与污物分门共厅，交接时仍可能交叉。",
                "S": "物资和污物两条路线均需绕经公共联系空间。",
            }[s]
            p.text(x, 456, issue, 20, RED, True, limit=680)
    p.rect(75, 139, W - 150, 280, BG)
    p.text(107, 365, "怎样读这些数字", 25, TEAL, True)
    for j, line in enumerate(
        [
            "实际占地按外墙外缘计算。任务净面积不含主厅及公共交通，房间实测扣除墙面和柱截面。主厅下限按高峰同时人数与人均活动面积向上取整。",
            "每项行程从指定建筑门到各站再回原门。入院、转运等回程用于检验返回联系，不表示患者实际折返。均值不按客流量加权，不含室外、排队、跨层段。",
            "目标命中只说明门开到预定的联系空间。共用走廊仍可能造成洁污交叉，柱网仍需与设备、房间复核。退线为实验假设，图中未设计车道、消防和无障碍细节。",
        ]
    ):
        p.text(107, 302 - j * 55, line, 22, INK, limit=2140)
    c.showPage()


def comparison(c, source):
    p = Pen(c)
    header(
        p,
        11,
        "M",
        "M    离线对照    /    柱网与保障交接厅",
        "同一早期试排复算    ·    与第 2 页的四智能体选案分开统计",
    )
    study = json.loads(Path(source).read_bytes())
    project = frozen("M")
    if study["project"] != fingerprint(project):
        raise ValueError("control schedule changed")
    bounds = union_all([box(*b) for t in study["stages"] for b in t["plan"]["boxes"].values()]).bounds
    for i, t in enumerate(study["stages"]):
        x = 90 + 1150 * i
        info = t["info"]
        p.text(x, 1400, ["初始柱网", "避让通行带并增设交接厅"][i], 32, TEAL, True)
        p.text(
            x,
            1340,
            f"走廊内柱 {info['interior_posts']} 根    /    入口接入目标 {sum(info['gates'].values())} 处    /    占地 {info['gross']:,.2f} ㎡",
            23,
            INK,
        )
        m = Map(
            c,
            dict(project=project, plan=t["plan"], clear=t["check"]["clear"]),
            bounds,
            (x + 40, 408, 960, 850),
        )
        m.floor()
        m.arrivals(False)
        p.text(x, 340, "15 条任务平均室内行程", 24, DIM)
        p.text(x + 1040, 340, f"{info['mean']:.2f} m", 35, TEAL, True, "right")
    p.path([(85, 279), (2300, 279)], TEAL, 1.2)
    p.text(
        85,
        232,
        "锁定同一场地、房间、行程、单元分配和尺寸控制，只复算柱网和保障接入。柱心落在走廊轴线边界向内 0.18 m 以深的区域，计为走廊内柱。",
        21,
        INK,
    )
    p.text(
        85,
        172,
        "右图南侧增设交接厅，补给与污物各有门位，内部仍共用交接空间。前后差异含两项几何改动，不能归为单一算法或智能体自主优化。",
        21,
        INK,
    )
    c.showPage()


def build(path, batches, control=None):
    cases = {s: read(s, b) for s, b in zip("LMS", batches, strict=True)}
    c = Canvas(str(path), pagesize=(W, H), pageCompression=1, invariant=1)
    c.setTitle("MediPlan  /  多边形场地与医疗建筑首层基准")
    for n, (s, data) in enumerate(cases.items(), 1):
        overview(c, s, data, n)
    detail(c, cases["L"], 4, True)
    detail(c, cases["L"], 5, False)
    for n, (s, ids) in enumerate(
        [("L", [1, 18, 19, 20]), ("L", [12, 13, 14, 25]), ("M", [1, 13, 11, 12]), ("S", [1, 7, 5, 6])], 6
    ):
        flows(c, s, cases[s], n, ids)
    notes(c, cases, 10)
    if control:
        comparison(c, control)
    c.save()


if __name__ == "__main__":
    build(Path(sys.argv[1]) / "测试平面图.pdf", sys.argv[2:5], sys.argv[5] if len(sys.argv) > 5 else None)
