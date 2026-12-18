"""Vector plates from the exact audited snapshots, including adverse cases and later edits."""

import sys
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf as pdf

from experiments.layout10.bench import get, write
from experiments.layout10.cad import write_dxf
from experiments.layout10.draw import (
    GREY,
    INK,
    PALE,
    RED,
    SEA,
    Canvas,
    bars,
    plan_view,
    sidebar,
)

from . import DOC, OUT, TMP
from .bench import folder

METHOD = {"growth": "组团沿厅廊生长", "slicing": "递归分区"}
SECTIONS = ["同题复测", "固定庭院与备选", "同地增量与连续修订", "真实模型选案", "冻结后新抽", "墙线协调"]


def catalog():
    for row in get(OUT / "historic/inputs.json"):
        key = row["id"]
        yield 0, key, OUT / "historic" / key / "r01.json"
    for key in ("court", "O4", "D4", "S04", "S05", "S08"):
        yield 1, key + "-02", OUT / "historic" / key / "r02.json"
    for key in ("briefO1", "briefD1", "briefO2", "expand", "door"):
        yield 2, key, OUT / "controls" / key / "r01.json"
    for step, label in [("pilot", "Pilot"), ("continuation", "Live")]:
        yield 3, label, OUT / "live" / step / "issued.json"
    for row in get(OUT / "heldout/inputs.json"):
        key = row["id"]
        yield 4, key, OUT / "heldout" / key / "r01.json"
    for path in sorted((OUT / "coordinate").glob("*/r01.json")):
        yield 5, path.parent.name, path


def cad(job):
    section, code, path = job
    target = OUT / "drawings" / f"{section + 1:02}-{code}.dxf"
    p = get(path)
    report = write_dxf(p, target, get(path.parent / "input.json")["project"])
    if not report["metres"]:
        raise ValueError("Drawing is not metric")
    return {
        "file": target.name,
        "digest": p["digest"],
        "sha256": sha256(target.read_bytes()).hexdigest(),
        **report,
    }


def export():
    (OUT / "drawings").mkdir(exist_ok=True)
    with ProcessPoolExecutor(6) as pool:
        reports = list(pool.map(cad, catalog()))
    write(OUT / "drawing-audit.json", reports)
    with ZipFile(DOC / "CAD.zip", "w", ZIP_DEFLATED) as z:
        for r in reports:
            z.write(OUT / "drawings" / r["file"], r["file"])
        z.write(OUT / "drawing-audit.json", "audit.json")
    with ZipFile(DOC / "CAD.zip") as z:
        if z.testzip() is not None:
            raise ValueError("CAD package checksum mismatch")
    print(len(reports), sum(r["arcs"] for r in reports), "arcs")


def header(doc, section, title, sub, code):
    g = Canvas(doc)
    g.rect(0, 0, 1720, 7, SEA)
    g.text(46, 43, "MEDIPLAN     /     LAYOUT 11       •       " + section, 17, SEA, True)
    g.text(44, 95, title, 39, INK, True, limit=1290)
    g.text(46, 131, sub, 18, GREY, limit=1350)
    g.text(1671, 88, code, 39, SEA, True, 1, 248)
    g.text(1671, 130, f"研究图    /    {g.page.number + 1:02}", 17, GREY, False, 1)
    for y in (151, 1054):
        g.line((46, y), (1673, y), PALE, 1.5)
    g.text(
        46,
        1092,
        "单层门诊概念研究     /     各图独立缩放     /     尺寸以米计     /     未作施工、消防或无障碍合规判定",
        16,
        GREY,
    )
    g.text(1673, 1092, "MEDIPLAN     +     2026.12", 16, SEA, True, 1)
    return g


def north(g, f):
    x, y = 1253, 1000
    dx, dy = (1, 0) if f.turn else (0, -1)
    g.path(
        [
            (x + dx * 17, y + dy * 17),
            (x - dx * 6 + dy * 6, y - dy * 6 - dx * 6),
            (x, y),
            (x - dx * 6 - dy * 6, y - dy * 6 + dx * 6),
        ],
        INK,
        1,
        INK,
        True,
    )
    g.text(x + dx * 31, y + dy * 31 + 5, "N", 15, INK, True, 0.5)


def sheet(doc, section, key, path):
    p = get(path)
    c = get(path.parent / "input.json")
    m = p["metrics"]
    label = METHOD[p["params"]["method"]]
    note = f"同科直达候诊 {m['direct_wait']} / {m['clinics']} 间诊室    ·    最长连续排列 {m['longest_run']} 间    ·    墙端近错位 {m['near']} 处    ·    建筑内孔 {m['holes']} 处"
    if section == 1:
        note = f"备选 02    ·    内孔共 {m['inside']:.1f} m²    ·    扣除固定物后余 {m['unassigned']:.1f} m²    ·    未将剩余面积计作可用庭院"
    if section == 2:
        note = {
            "expand": "F 第二版    ·    全科库房净面积从 15 增至 18 m²    ·    其余空间不动",
            "door": "F 第三版    ·    全科第一诊室门洞加宽 0.10 m    ·    第二版 63 个空间的边界不变",
        }.get(key, "保持场地与接近点    ·    首科增加 4 间诊室和 2 间治疗室    ·    各房单间面积不变")
    if section == 3:
        note = (
            "开发期试点    ·    试算两组意图    ·    右栏使用选案几何复算值"
            if key == "Pilot"
            else "冻结后真实委托    ·    首轮 48 步后由同一检查点续办    ·    右栏使用选案几何复算值"
        )
    if section == 5:
        note = f"另存协调版    ·    保留厅廊拓扑及净面积    ·    近错位 {m['near']} 处    ·    不替代首案"
    title = f"{m['rooms']} 间实体用房    /    {label}"
    g = header(doc, f"{section + 1:02}    /    " + SECTIONS[section], title, note, key)
    f = plan_view(g, p, (42, 169, 1302, 965), extra=True)
    bars(g, f, 57, 1023)
    north(g, f)
    g.text(
        348, 1021, "主图依指北针定向    /    右侧总图上北    /    交通、候诊不计入实体房间数", 15, GREY
    )
    sidebar(g, p, c)
    g.finish()
    return title


def cover(doc):
    g = Canvas(doc)
    g.rect(0, 0, 1720, 1120, "F4F7F4")
    g.rect(0, 0, 1720, 12, SEA)
    g.text(
        62,
        82,
        "MEDIPLAN     /     ARCHITECTURAL STUDIES                                      2026.12",
        19,
        SEA,
        True,
    )
    g.text(57, 202, "门诊空间的组织与生长", 66, INK, True)
    g.text(61, 264, "Layout 11     /     场地、候诊组团与交通网络的联合生成", 29, GREY)
    g.text(1648, 200, "11", 139, SEA, True, 1)
    g.line((64, 325), (1650, 325), SEA, 1)
    for i, (code, rank, caption) in enumerate(
        [("F", 1, "候诊与诊疗"), ("O4", 2, "固定庭院周边"), ("S05", 1, "多方向组团")]
    ):
        x = 65 + i * 539
        p = get(OUT / "historic" / code / f"r{rank:02}.json")
        g.text(x, 376, f"{code}    /    " + caption, 21, SEA, True)
        plan_view(g, p, (x, 404, x + 490, 820), text=False, marks=False)
        g.text(
            x,
            870,
            f"{p['metrics']['rooms']} 间    ·    " + ("冻结首案" if rank == 1 else "庭院备选"),
            19,
            INK,
        )
    g.line((64, 914), (1650, 914), SEA, 1)
    g.text(
        64,
        983,
        "26 份历史同题    /    21 份独立新抽    /    2 份真实模型委托    /    含备选及修订版",
        25,
        INK,
        True,
    )
    g.text(
        64,
        1058,
        "单层概念研究。原图外廓代理与合成退界、接近点仅作实验使用。请配合验收报告阅读。",
        17,
        GREY,
    )
    g.finish()


def pair(doc, k, sub):
    g = header(doc, "对照    /    相同输入", "从同一份清单重新求解", sub, k)
    for i, p in enumerate([get(folder(k) / "r01.json"), get(OUT / "historic" / k / "r01.json")]):
        x = 48 + 825 * i
        m = p["metrics"]
        g.text(
            x,
            207,
            f"Layout {10 + i}    /    " + ("整列闭合" if not i else METHOD[p["params"]["method"]]),
            23,
            SEA,
            True,
        )
        plan_view(g, p, (x, 230, x + 785, 894), text=False)
        g.line((x, 917), (x + 785, 917), PALE)
        g.text(
            x,
            960,
            f"普通患者往返    中位 {m['patient_m']:.1f} m    /    最远 {m['patient_max_m']:.1f} m",
            21,
            INK,
            True,
        )
        g.text(
            x,
            1007,
            f"员工穿候诊 {m['staff_wait']} 条    /    环路 {m['cycles']}    /    交通 {m['traffic_share']:.1%}",
            18,
            GREY,
        )
    g.finish()


def trip(doc, k):
    path = OUT / "historic" / k
    p = get(path / "r01.json")
    t = max(get(path / "routes.json")["patient"], key=lambda a: a["length_m"])
    g = header(
        doc,
        "复核    /    真实门段",
        "最远普通患者往返",
        f"{t['length_m']:.2f} m    /    从入口经候诊至诊室，再返回入口    /    折线取自开门状态下的可达点路径",
        k,
    )
    f = plan_view(g, p, (42, 169, 1302, 965), text=False)
    line = list(map(f, t["points"]))
    g.path(line, "FFFFFF", 5)
    g.path(line, RED, 2.5)
    for key in t["stops"][1:3]:
        r = next(r for r in p["rooms"] if r["id"] == key)
        x, y, u, v = r["approach"]
        g.dot(f(((x + u) / 2, (y + v) / 2)), 5, RED, "FFFFFF")
    bars(g, f, 57, 1023)
    north(g, f)
    sidebar(g, p, get(path / "input.json"))
    g.finish()


def sensitivity(doc):
    from experiments.layout10.draw import site_view

    g = header(
        doc,
        "对照    /    每次改变一个条件",
        "同一份 34 间房清单如何响应场地",
        "同一搜索种子、任务书和后勤接近点。每幅左侧为平面，右侧为上北的总图。三次改变均得到不同于基准的公共通行图。",
        "34",
    )
    for i, (key, label) in enumerate(
        [
            ("base", "基准矩形用地"),
            ("entry", "患者由东侧接近"),
            ("boundary", "东北角退让"),
            ("fixed", "新增 9 × 7 m 保留庭院"),
        ]
    ):
        x, y = 48 + (i % 2) * 817, 175 + (i // 2) * 432
        path = OUT / "sensitivity" / key
        p = get(path / "r01.json")
        m = p["metrics"]
        g.text(x, y + 25, f"{i + 1:02}    /    {label}", 21, SEA, True)
        plan_view(g, p, (x, y + 34, x + 543, y + 415), text=False)
        site_view(g, p, get(path / "input.json")["project"], (x + 561, y + 44, x + 770, y + 226))
        g.text(x + 571, y + 273, f"患者中位 {m['patient_m']:.1f} m", 17, INK, True)
        g.text(x + 571, y + 307, f"直达候诊 {m['direct_wait']} 间", 16, GREY)
        g.text(x + 571, y + 341, f"公共环路 {m['cycles']} 个", 16, GREY)
        g.line((x, y + 424), (x + 789, y + 424), PALE)
    g.finish()


def precedents(doc, large):
    from core.workspace import ROOT

    if large:
        number, key = "15", "S08"
        group = "长短翼、共享空间与庭院"
        left = "盐城市妇幼保健院    /    318 间标注房间"
        right = "221 间实体房    /    S08 组团生长备选"
        note1 = "横纵厅廊衔接长短翼，标注中有中庭与多处景观空隙。"
        note2 = "组团已转向，多个候诊单元仍高度相似，没形成同类公共核心。"
    else:
        number, key = "73", "F"
        group = "围绕工作站和候诊厅展开的诊疗空间"
        left = "哈灵顿医院门诊医疗楼    /    54 间标注房间"
        right = "50 间实体房    /    F 首案"
        note1 = "左下围绕护士站布置治疗室，右上在影像检查之间嵌入更衣。"
        note2 = "候诊厅可横纵布置。护士站仍是普通房间，缺少围绕它的医护工作区。"
    g = header(
        doc,
        "原图对读    /    组织关系",
        group,
        "不同项目之间只比较组织方式。原图来自本机标注试样，统计范围以标注为准，图面不同比例。",
        number + "  /  " + key,
    )
    src = next(ROOT.parent.glob("p-*/标注试样/" + number + "_*/*原图*"))
    g.page.insert_image(pdf.Rect(46, 230, 822, 909), filename=str(src), keep_proportion=True)
    plan_view(
        g,
        get(OUT / "historic" / key / ("r02.json" if large else "r01.json")),
        (864, 230, 1670, 909),
        text=False,
    )
    for x, title, body in [(48, left, note1), (875, right, note2)]:
        g.text(x, 209, title, 22, SEA, True)
        g.line((x, 934), (x + 775, 934), PALE)
        g.text(x, 985, body, 19, INK, limit=772)
    g.finish()


def atlas():
    TMP.mkdir(exist_ok=True, parents=True)
    doc = pdf.open()
    cover(doc)
    toc = [[1, "门诊空间的组织与生长", 1]]
    for k, sub in [
        ("F", "分散围厅缩短了患者往返。员工经候诊进入诊室的情况仍需复核。"),
        ("S08", "递归分区在场地一侧转向，仍有长排和重复分支。候选 02 见后文。"),
    ]:
        pair(doc, k, sub)
        toc.append([1, k + " 同题比较", len(doc)])
    trip(doc, "S05")
    toc.append([1, "S05 最远患者行程", len(doc)])
    last = None
    records = []
    for section, k, path in catalog():
        if section != last:
            toc.append([1, SECTIONS[section], len(doc) + 1])
        title = sheet(doc, section, k, path)
        toc.append([2, k + "    " + title, len(doc)])
        records.append(
            {"page": len(doc), "section": section, "id": k, "file": path.relative_to(OUT).as_posix()}
        )
        last = section
    sensitivity(doc)
    toc.append([1, "三个单因素对照", len(doc)])
    for large in (False, True):
        precedents(doc, large)
        toc.append([1, "原图对读    /    " + ("15 与 S08" if large else "73 与 F"), len(doc)])
    doc.set_toc(toc)
    doc.set_metadata({"title": "Layout 11 门诊空间的组织与生长", "author": "MediPlan"})
    name = DOC / "Layout11.pdf"
    doc.save(name, garbage=4, deflate=True)
    doc.close()
    write(OUT / "pages.json", records)
    with pdf.open(name) as check:
        assert len(check) == len(records) + 7
        for i, page in enumerate(check):
            assert "研究" in page.get_text()
            pix = page.get_pixmap(matrix=pdf.Matrix(0.38, 0.38))
            pix.save(TMP / f"p{i + 1:02}.png")
            if i in (0, 1, 3, 4) or (
                4 <= i < len(records) + 4
                and (records[i - 4]["section"], records[i - 4]["id"])
                in [(0, "S05"), (0, "S08"), (1, "O4-02"), (3, "Live")]
            ):
                page.get_pixmap(matrix=pdf.Matrix(2.6, 2.6)).save(DOC / f"plate{i + 1:02}.png")
        print(len(check), name.stat().st_size)


if __name__ == "__main__":
    {"cad": export, "atlas": atlas}[sys.argv[1]]()
