from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
import pymupdf
from io import BytesIO

for face in ("msyh", "msyhbd"):
    pdfmetrics.registerFont(TTFont(face, "C:/Windows/Fonts/" + face + ".ttc", subfontIndex=0))


def card():
    global buf, c
    buf = BytesIO()
    c = Canvas(buf, pagesize=(720, 880), invariant=True)


def txt(x, y, t, n=19, col="#193849", bd=False, maxw=648, align="left"):
    face = "msyhbd" if bd else "msyh"
    c.setFont(face, min(n, n * maxw / max(1, pdfmetrics.stringWidth(t, face, n))))
    c.setFillColor(HexColor(col))
    (c.drawString if align == "left" else c.drawCentredString)(x, 880 - y, t)


def rect(x, y, u, v, col):
    c.setFillColor(HexColor(col))
    c.rect(x, 880 - y - v, u, v, fill=1, stroke=0)


def export(path):
    assert not path.exists()
    c.showPage()
    c.save()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    doc[0].get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6)).save(str(path))


def initial(folder):
    from .scale_run import load

    r = load(folder / "ledger.json")
    p = load(folder / "input.json")["project"]
    assert not r["accepted"] and r["rooms"] == 0
    card()
    txt(36, 50, "MEDIPLAN    /    09      +      01       真实委托首轮", 19, "#08746B", True)
    txt(36, 116, p["commission"] + "   ·   策划未发布", 34, bd=True)
    txt(36, 164, "300 床医院    /    本层 1,500–2,500 ㎡    /    自主策划", 21)
    rect(36, 202, 648, 226, "#EFF4F3")
    txt(56, 245, "Analyst   →   program_ground_floor", 22, bd=True)
    txt(56, 295, "候选房表中的第一项", 18)
    txt(56, 345, r["errors"][0][-1].split(" 格式")[0], 29, "#AB3E2F", True)
    txt(56, 395, "门厅已由 lobby 字段表达，不能重复作为房间。", 20)
    for j, (k, v) in enumerate(
        [
            ("Analyst", str(len(r["errors"])) + " 次相同拒收"),
            ("Topology", "尚未形成图谱"),
            ("Layout", "未启动，无平面"),
            ("Lead", "主动停止空转，保留失败"),
        ]
    ):
        y = 493 + j * 57
        txt(39, y, k, 21, bd=True)
        txt(247, y, v, 21)
        rect(36, y + 17, 648, 1, "#D3DBDE")
    txt(36, 758, "下一轮  /  分开公共厅和房间，逐项返回错误与改法。", 21, "#08746B", True)
    txt(
        36,
        812,
        f"请求 {r['requests']} 次，完成 {sum(r['completed'].values())} 次。未完成请求未计入用量。",
        18,
    )
    txt(36, 851, "依据   medium / 1 / cold / events.jsonl     ·     未选案", 16)
    export(folder.parents[1] / "previews/round01.png")


from .campaign09 import BATCH
from .audit09 import history
from .scale_run import load
from tools.group_brief import BRIEF, ORG, STUDY, PROJECT
from hashlib import sha256

COLORS = dict(
    PUB="#F9E4C1",
    RX="#E6D6EA",
    CARE="#F5D9D3",
    DX="#C1DFE6",
    LAB="#C1DFE6",
    OPS="#DADDE2",
    TEAM="#DFDDEA",
    CORE="#DBE4ED",
    MEP="#DADDE2",
)
USE = dict(
    PUB="门诊服务",
    RX="药事",
    CARE="护理治疗",
    DX="检查",
    LAB="采血检验",
    OPS="后勤",
    TEAM="医护",
    CORE="垂直交通",
    MEP="设备",
    IM="内科",
    SU="外科",
    ORT="骨科",
    ENT="耳鼻喉",
    EYE="眼科",
    GP="全科",
)
GATE = dict(main="公众", staff="医护", waste="污物", logistics="补给")


def data(label, replay=None):
    f = BATCH / label
    r = load(f / "ledger.json")
    assert r["database"] == sha256((f / "project.sqlite3").read_bytes()).hexdigest()
    h = history(f)

    def last(k):
        return h.get((k, r["versions"].get(k)), {})

    b = last(BRIEF)
    p = b.get("problem", h[PROJECT, 1])
    o = last(ORG).get("intent", {})
    s = last(STUDY)
    if replay:
        s = load(f / replay)
        o = h[ORG, s["sources"][ORG]]["intent"]
        b = h[BRIEF, s["sources"][BRIEF]]
        p = b["problem"]
    t = s.get("trials", [{}])[0]
    plan = t.get("plan")
    if r["accepted"] and not replay:
        assert plan == load(f / "cold/handoff.json")["floor"]["plan"]
    options = [a["solver"] for a in s.get("search", [])]
    z = next(
        (a for a in reversed(options) if a.get("initial")),
        next((a for a in options if a.get("events")), options[0] if options else {}),
    )
    boxes = plan["boxes"] if plan else z.get("coarse", {}).get("boxes", {})
    status = (
        "离线复算通过"
        if replay and plan
        else (
            "正式选案"
            if plan and r["accepted"]
            else "完成试排，未选案" if plan else "组团预排，未通过" if boxes else "没有可用几何"
        )
    )
    return dict(
        r=r, p=p, o=o, b=b, s=s, z=z, t=t, plan=plan, boxes=boxes, status=status, replay=replay, label=label
    )


def groups(d):
    o = d["o"]
    return o.get("building", {}).get("public", []) + o.get("building", {}).get("back", [])


def crop(boxes, x, y, w, h):
    l = min(z[0] for z in boxes.values())
    r = max(z[2] for z in boxes.values())
    u = max(z[3] for z in boxes.values())
    b = min(z[1] for z in boxes.values())
    scale = min(w / (r - l), h / (u - b))

    def xy(a, b1):
        return x + w / 2 + (a - (r + l) / 2) * scale, y + h / 2 + ((u + b) / 2 - b1) * scale

    return scale, xy


def details(d, k):
    meta = d["z"].get("compiled", {}).get("nodes", {})
    r = d["p"].get("rooms", {}).get(k)
    info = meta.get(k, {})
    if r:
        return r["name"], "#FFDF99" if r["kind"] == "hall" else COLORS.get(r["service"], "#DCEAF6")
    if info:
        return info["name"], (
            "#A5DCCA" if info["group"] == "public" else "#D9CFEC" if info["group"] == "back" else "#EEECE1"
        )
    ids = [k1 for k1, v in meta.items() if v["group"] == k and k1 in d["p"]["rooms"]]
    if not ids:
        return k, "#DFE6EA"
    u = d["p"]["rooms"][ids[0]]["service"]
    return USE.get(u, u), COLORS.get(u, "#DCEAF6")


def picture(d):
    boxes = d["boxes"]
    if not boxes:
        return
    scale, xy = crop(boxes, 48, 225, 624, 385)
    for k, r in boxes.items():
        x, y = xy(r[0], r[3])
        a, b = xy(r[2], r[1])
        name, color = details(d, k)
        c.setStrokeColor(HexColor("#344F60"))
        c.setLineWidth(0.7)
        c.setFillColor(HexColor(color))
        c.rect(x, 880 - b, a - x, b - y, stroke=1, fill=1)
        if b - y > 9 and a - x > 10:
            txt(
                (a + x) / 2,
                (b + y) / 2 + 3.2,
                name,
                min(13, (b - y) * 0.73),
                "#133348",
                False,
                a - x - 2,
                "center",
            )
    if d["plan"]:
        for e in d["plan"]["doors"]:
            x, y = xy(*e["point"])
            col = (
                "#AB3D27"
                if e["kind"] == "interface"
                else (
                    "#AD6817"
                    if e["kind"] == "window"
                    else "#117BB0" if "patient" in e["roles"] else "#80599B"
                )
            )
            dx, dy = e["axis"] * scale * e["width"] / 2, (1 - e["axis"]) * scale * e["width"] / 2
            c.setLineWidth(1.6)
            c.setStrokeColor(HexColor(col))
            c.line(x - dx, 880 - y - dy, x + dx, 880 - y + dy)
            if e["kind"] == "interface":
                k = e["axis"]
                sign = -1 if abs(e["point"][k] - boxes[e["a"]][k]) < 0.01 else 1
                txt(
                    x + (1 - k) * sign * 17,
                    y - k * sign * 13 + 4,
                    GATE[e["b"][1:]],
                    11,
                    col,
                    True,
                    31,
                    "center",
                )


def mobile(dst, d, no, caption, note):
    card()
    p, r, o = d["p"], d["r"], d["o"]
    txt(
        36,
        46,
        f"MEDIPLAN     /     09         第 {no:02} 轮    ·    " + ("离线" if d["replay"] else "真实测试"),
        18,
        "#08746B",
        True,
    )
    txt(36, 99, p["commission"], 32, bd=True)
    txt(
        36,
        140,
        d["status"]
        + "     /     "
        + str(len(p.get("rooms", {})))
        + " 间     /     "
        + str(p["commission09"]["beds"])
        + " 床背景",
        20,
        "#08746B" if d["plan"] else "#A7432A",
        True,
    )
    rect(33, 165, 654, 1, "#CCD6D5")
    txt(36, 195, caption, 19, bd=True)
    if d["boxes"]:
        picture(d)
    else:
        y = 275
        for u in groups(d)[:8]:
            txt(
                42,
                y,
                u["name"]
                + "   /   "
                + "、".join(USE.get(k, GATE.get(k, k)) for k in u.get("services", u.get("gates", []))),
                20,
            )
            y += 42
        if not groups(d):
            txt(40, y, "尚无组织发布。", 23)
            for e in r["errors"][-4:]:
                y += 50
                txt(40, y, e[0] + "   /   " + e[-1][:36], 18)
    rect(34, 644, 652, 1, "#CCD6D5")
    txt(
        36,
        684,
        "组织提案    /    " + str(o.get("typology_review", {}).get("pattern", "未形成")),
        21,
        "#08746B",
        True,
    )
    names = "    ·    ".join(u["name"] for u in groups(d) if "services" in u)
    txt(36, 723, names, 20)
    for j, line in enumerate(note):
        txt(36, 768 + j * 32, line, 19)
    txt(36, 855, "研究概念    /    设备、消防及室外路径待核    /    " + d["label"], 15, "#526575")
    export(dst)
