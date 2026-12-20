"""Reader's plates and an integrity-checked evidence archive for the Layout08 study."""

import json
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED
from copy import deepcopy
import pymupdf as pdf
from shapely import Polygon, union_all
from tools.medigraph import DATASETS
from experiments.layout07_atlas import Sheet, TEAL, MUTE, FAINT, WHITE, INK
from experiments.layout07bf.drawing import scale_bar
from experiments.layout07bf.run import get
from .atlas import data, plan, WAIT
from . import ROOT, DOC, OUT, TMP


def head(doc, tag, title, sub, foot):
    sh = Sheet(doc)
    sh.rect(0, 0, 1500, 7, TEAL)
    sh.text(48, 46, "MEDIPLAN     /     LAYOUT 08       +       空间组织读图笔记", 15, TEAL, True)
    sh.text(48, 101, title, 35, INK, True)
    sh.text(48, 138, sub, 17, MUTE)
    sh.text(1452, 62, tag, 27, TEAL, True, 1)
    sh.text(1452, 99, f"研究图解     /     {len(doc):02}", 15, MUTE, False, 1)
    sh.line([(48, 162), (1452, 162)], FAINT)
    sh.line([(48, 932), (1452, 932)], FAINT)
    sh.text(48, 967, foot, 15, MUTE)
    sh.text(1452, 967, "门诊建筑   /   生成方法研究", 15, TEAL, True, 1)
    return sh


def note(sh, x, y, index, title, lines):
    sh.text(x, y, index, 20, TEAL, True)
    sh.text(x + 54, y, title, 21, INK, True)
    for i, k in enumerate(lines):
        sh.text(x + 54, y + 39 + 30 * i, k, 16, MUTE, w=395)


def source(doc, key, title, sub, labels, notes):
    base = DATASETS
    manifest = (base / "manifest.json").read_bytes()
    assert sha256(manifest).hexdigest() == get(OUT / "survey.json")["manifest"]
    item = next(s for s in json.loads(manifest)["samples"] if s["sample_id"] == key)
    f = item["files"]["annotation"]
    raw = (ROOT.parent / f["path"]).read_bytes()
    assert sha256(raw).hexdigest() == f["sha256"]
    nodes = json.loads(raw.decode("utf-8-sig"))["spaces"]
    sh = head(
        doc,
        "样本  " + key,
        title,
        sub,
        "据本地标注多边形重绘。沿用原图方向，未按米制换算。图形接触不表示有门，右侧关系取自直接通行复核记录。",
    )
    geo = {n["id"]: Polygon(n["polygon_px"]) for n in nodes}
    a, b, c, d = union_all(list(geo.values())).bounds
    sc = min(888 / (c - a), 605 / (d - b))

    def pt(x, y):
        return 495 + (x - (a + c) / 2) * sc, 502 + (y - (b + d) / 2) * sc

    legend = [
        ("C5E5DD", "诊室、检查与治疗"),
        (WAIT, "大厅与候诊"),
        ("9FBDD9", "工作、登记与采血"),
        ("F1F1ED", "交通"),
        ("E2E7EC", "其他及未分类"),
    ]
    for n in nodes:
        k = n["type"]
        idx = 4
        if k in ("consultation", "examination", "imaging", "treatment"):
            idx = 0
        if k == "hall":
            idx = 1
        if k in ("nurse_station", "service_work_area", "registration", "laboratory"):
            idx = 2
        if k == "corridor":
            idx = 3
        sh.poly(geo[n["id"]], pt, legend[idx][0], "44606B", 0.88)
    for k, label in labels:
        x, y = pt(*geo[k].representative_point().coords[0])
        sh.dot((x, y), 13, INK)
        sh.text(x, y + 5, label, 14, WHITE, True, 0.5)
    for i, (color, label) in enumerate(legend):
        x = [50, 252, 413, 646, 769][i]
        sh.rect(x, 844, x + 16, 860, color, "8CA0A6", 0.4)
        sh.text(x + 24, 858, label, 15, INK)
    sh.line([(973, 205), (973, 881)], FAINT)
    for i, (tag, name, text) in enumerate(notes):
        note(sh, 1000, 247 + i * 214, tag, name, text)


def originals(doc):
    source(
        doc,
        "60",
        "重复的诊室之间，留给谁工作？",
        "113 个房间，40 间诊室。左侧三片诊区有相似的平面节奏，右下的一组围绕另一个工作区重新组织。",
        [("S040", "A"), ("S055", "A"), ("S070", "A"), ("S024", "B"), ("S138", "C")],
        [
            (
                "A",
                "开放工作区贯穿两端",
                [
                    "S040、S055、S070 都能通往北侧横道，",
                    "也都连到大厅。两侧诊室成排，内部保留",
                    "了一条与外侧公共通道不同的工作空间。",
                ],
            ),
            (
                "B",
                "同一大厅服务三片诊区",
                [
                    "S024 直接联系四条纵向通道及三个工作区。",
                    "它同时承担报到与分流。诊室从各自的",
                    "局部通道进入，大厅没有直通诊室的门。",
                ],
            ),
            (
                "C",
                "侧向接入的第四组",
                [
                    "S138 接到东西两侧通道。图中朝向变化",
                    "来自它所服务的边界。08 可从相邻边开口，",
                    "尚未生成这样贯通两侧的开放工作区。",
                ],
            ),
        ],
    )
    source(
        doc,
        "73",
        "一处共享候诊，三种局部关系",
        "54 个房间，只有 4 间诊室。左侧是围绕护士站布置的治疗区，中部连接采血和登记，右上为影像检查。",
        [("S024", "A"), ("S067", "B"), ("S060", "B"), ("S061", "B"), ("S038", "C")],
        [
            (
                "A",
                "转角服务治疗室",
                [
                    "护士站 S024 位于转角内侧。复核记录给出",
                    "它与西侧治疗走廊 S022 的连接。短通道",
                    "绕过工作站，治疗室沿外围分布。",
                ],
            ),
            (
                "B",
                "候诊连接登记与采血",
                [
                    "共享候诊 S067 直接通往 S060、S061、",
                    "主大厅和两条走廊。可把需要频繁访问的",
                    "小房间放在厅边，缩短来回找路的距离。",
                ],
            ),
            (
                "C",
                "有独立步骤的影像区",
                [
                    "S038 是更衣后等候区。它与中央共享候诊",
                    "承担不同步骤。08 的服务行程只指定一处",
                    "候诊，尚未覆盖分阶段等候。",
                ],
            ),
        ],
    )


def scale_pair(doc, a, b):
    sh = head(
        doc,
        "F   /   50",
        "包围盒缩小了，实际占用面积却增加了",
        "两案同向、同尺度，统一标红连续四间及以上的房间。细灰框是各自的最小轴向包围盒。",
        "面积均按净空间多边形计算。两案的任务书面积一致，面积增量主要来自入口、公共大厅、诊区内廊和医务通道。",
    )
    sc = 9.1
    for x, bundle, name in [(48, a, "07 BF   /   第 1 顺位"), (879, b, "08   /   第 1 顺位")]:
        m = bundle[2]
        mass = union_all([Polygon(t["polygon"]["exterior"]) for t in bundle[1]["spaces"]])
        u, v, r, t = mass.bounds
        w, h = (r - u) * sc, (t - v) * sc
        sh.text(x, 221, name, 21, TEAL, True)
        sh.text(x, 254, f"外包尺寸   {r - u:.2f} × {t - v:.2f} m", 16, MUTE)
        y = 520 - h / 2
        sh.rect(x, y, x + w, y + h, "F7F9F9", FAINT, 0.9)
        drawn, _ = plan(sh, bundle, (x, y, w, h), "rows")
        assert abs(drawn - sc) < 0.001
        scale_bar(sh, x, 797, sc)
        sh.text(
            x,
            863,
            f"占用   {m['occupied']:,.1f} m²      /      周长   {m['perimeter']:.1f} m",
            21,
            INK,
            True,
        )
        sh.text(
            x,
            900,
            f"交通   {m['traffic_share']:.1%}        轮廓填充   {m['fill']:.1%}        连续四间及以上   {bundle[-1]['row4']:.1%}",
            16,
            MUTE,
        )


def detail(doc, bundle):
    sh = head(
        doc,
        "F   /   B",
        "内科候诊厅的六个开口",
        "入口、内廊、两间初诊、心电检查和分诊分别占用厅的四个方向。相邻房间的开间受候诊区和通道共同影响。",
        "仅取内科局部。缺口表示与图外的公共大厅或医护通道相接。席位、诊室家具及门段来自已发布方案，不包含门扇开启包络。",
    )
    c, f, m, a, s, paths, ind = deepcopy(bundle)
    keys = {
        "brief:" + k + "B:1" for k in ("wait", "first", "clinic", "p0", "p1", "p2", "s0", "s1", "s2")
    }
    keys.update(["brief:firstB:2", "brief:clinicB:2", "brief:clinicB:3", "topology:pod1:1"])
    f["spaces"] = [t for t in f["spaces"] if t["id"] in keys]
    assert len(f["spaces"]) == len(keys)
    a["audit"]["openings"] = [
        d for d in a["audit"]["openings"] if keys.intersection([d["from_id"], d["to_id"]])
    ]
    for k in ("furniture", "waiting"):
        a[k] = {t: v for t, v in a[k].items() if t in keys}
    a["interfaces"] = []
    sc, _ = plan(sh, (c, f, m, a, s, paths, ind), (64, 202, 695, 645), "rooms")
    scale_bar(sh, 140, 896, sc)
    sh.text(481, 883, "从门诊大厅进入", 16, TEAL, True, 0.5)
    sh.line([(807, 206), (807, 882)], FAINT)
    items = [
        (
            "01",
            "初诊转向候诊厅",
            ["两间初诊面向东侧的候诊厅，净开间约 4.04 m，", "进深约 4.46 m。两间均能布置检查床和诊桌。"],
        ),
        (
            "02",
            "转角给采血留出位置",
            [
                "三间普通诊室和采血室的南北尺寸均为 5.06 m。",
                "采血位于西侧诊室和内廊短边之间，向侧面开门。",
            ],
        ),
        (
            "03",
            "检验与处置共用另一侧",
            [
                "北侧检验室的进深约 4.51 m，开间约 7.77 m。",
                "面宽差异保留在同一组团内，门向与对侧诊室相反。",
            ],
        ),
        (
            "04",
            "一条仍需处理的医患交叉",
            [
                "内科没有任何诊室接触建筑外轮廓。西侧医护门",
                "通向内廊，取消权限后可绕过候诊厅到普通诊室。",
            ],
        ),
    ]
    for i, (tag, title, body) in enumerate(items):
        note(sh, 873, 261 + i * 169, tag, title, body)


def chart(doc):
    sh = head(
        doc,
        "E   /   08",
        "八道留出题的收益和代价",
        "相同任务书与红线，两代各取第一顺位。灰色点为 07 BF，青色点为 08，连线表示同一道题的变化。各列使用自己的横轴。",
        "连续比例按房间的开门墙面计。组团覆盖取候诊厅和诊室面积除以其凸包面积。室内距离不含室外接近线。",
    )
    pairs = get(OUT / "validation/paired.json")
    sh.text(49, 235, "题号  /  房间", 16, MUTE)
    for j, (label, key, lower, upper) in enumerate(
        [
            ("四间及以上连续比例", "row4", 0, 1),
            ("组团覆盖", "clinical_coverage", 0.5, 0.85),
            ("交通面积占比", "traffic_share", 0.2, 0.4),
            ("最远往返距离", "longest_m", 60, 145),
        ]
    ):
        x = 201 + 317 * j

        def axis(z):
            return x + 258 * (z - lower) / (upper - lower)

        def fmt(z):
            return f"{z:.1%}" if j != 3 else f"{z:.1f} m"

        sh.text(x, 213, label, 19, INK, True)
        sh.text(x, 248, fmt(lower), 14, MUTE)
        sh.text(x + 258, 248, fmt(upper), 14, MUTE, False, 1)
        sh.line([(x, 259), (x + 258, 259)], FAINT)
        for i, (k, v) in enumerate(pairs.items()):
            y = 296 + 73 * i
            a, b = [v[version][key] for version in ("07", "08")]
            if not j:
                sh.text(48, y + 12, k, 18, TEAL, True)
                sh.text(113, y + 12, v["07"]["rooms"], 18, INK)
            sh.line([(x, y), (x + 258, y)], "E0E7E5", 2)
            sh.line([(axis(a), y), (axis(b), y)], "8DA49F", 3.3)
            sh.dot((axis(a), y), 6, "96A4AB")
            sh.dot((axis(b), y), 5.7, TEAL)
            sh.text(x, y + 28, fmt(a), 15, MUTE)
            sh.text(x + 98, y + 28, fmt(b), 15, TEAL, True)
    sh.text(
        48,
        892,
        "8 题均缩短总体排长。组团覆盖也在 8 题中下降。交通占比上升、下降各 4 题，最远往返有 6 题缩短。",
        19,
        INK,
        True,
    )


def study():
    doc = pdf.open()
    originals(doc)
    left, right = [data("final", "F", e) for e in ("07", "08")]
    scale_pair(doc, left, right)
    detail(doc, right)
    chart(doc)
    doc.set_metadata(dict(title="Layout08  /  空间组织读图笔记", author="MediPlan V2"))
    doc.subset_fonts()
    doc.save(DOC / "Study.pdf", garbage=4, deflate=True)


def archive():
    from .bench import files
    from tools.layout_geometry.audit import fingerprint

    assert fingerprint(files()) == get(OUT / "validation/lock.json")["source"]
    payload = {}
    for series in ["final", "validation", "independent", "replay", "development"]:
        base = OUT / series
        for path in base.rglob("*.json"):
            if series != "development" or path.parent == base:
                payload[path.relative_to(OUT).as_posix()] = path
    for path in [
        *OUT.glob("*.json"),
        *OUT.glob("*.log"),
        *(OUT / "independent").glob("*-v1.*"),
        OUT / "replay.pdf",
    ]:
        payload[path.relative_to(OUT).as_posix()] = path
    for path in [
        *ROOT.glob("tools/layout08/*.py"),
        *ROOT.glob("experiments/layout08/*.py"),
        ROOT / "tests/test_layout08.py",
        ROOT / "tools/layout07/__init__.py",
        ROOT / "tools/layout07/proposal.py",
        ROOT / "tools/layout_use.py",
        ROOT / "tools/layout_quality.py",
    ]:
        payload["source/" + path.relative_to(ROOT).as_posix()] = path
    for folder, page in [
        ("startD", 1),
        ("r2M", 1),
        ("r3T", 1),
        ("r3M", 1),
        ("r4T", 3),
        ("r4D", 4),
        ("r5M", 2),
        ("r6F", 5),
        ("r6L", 1),
        ("r7XL", 1),
        ("formal", 4),
    ]:
        img = TMP / folder / f"proof{page}.png"
        if img.is_file():
            payload[f"drafts/{folder}-{page}.png"] = img
    payload["pairs.csv"] = DOC / "pairs.csv"
    sums = []
    dest = DOC / "evidence.zip"
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=7) as z:
        for name, path in sorted(payload.items()):
            content = path.read_bytes()
            sums.append(sha256(content).hexdigest() + "  " + name)
            z.writestr(name, content)
        z.writestr("SHA256SUMS.txt", "\n".join(sums) + "\n")
    with ZipFile(dest) as z:
        assert not z.testzip()
        for row in z.read("SHA256SUMS.txt").decode().splitlines():
            digest, name = row.split("  ", 1)
            assert sha256(z.read(name)).hexdigest() == digest
    print(len(payload), dest.stat().st_size)


if __name__ == "__main__":
    study()
    archive()
