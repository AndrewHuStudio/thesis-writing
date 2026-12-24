"""10B verified plates. Positions from attempts are never marked as accepted plans."""

from .plans10 import Pen, court, names, grey, ink, teal, brown, W as ROOT, p
from io import BytesIO
import json, pymupdf, datetime
from pathlib import Path

W = ROOT.parent / "10B-1224"
names["MAIN_branch"] = "厅内分配"


def load(k):
    return json.loads((W / (k + ".json")).read_bytes())


def view(t, turn=None):
    if turn is not None:
        pos = t["result"]["search"]["events"][turn]["position"]
        return t | dict(coarse=pos), False, "未通过 · 第 " + str(turn + 1) + " 次试排"
    if t["errors"]:
        return t, False, "仅粗排，整层失败" if "boxes" in t["coarse"] else "粗排无有效候选"
    return t, True, "房间级通过 · 86 间"


def mobile(n, title, items, notes):
    assert 1 <= len(items) <= 3
    with (W / "progress.md").open("a", encoding="utf8") as f:
        f.write(f"{datetime.datetime.now()} 第{n}轮 {title}。" + " ".join(notes) + "\n")
    with (W / f"plate{n:02}.json").open("x", encoding="utf8") as f:
        json.dump([n, title, items, notes], f, ensure_ascii=False)
    buf = BytesIO()
    h = 500 if len(items) < 3 else 390
    H = h * len(items) + 350
    q = Pen(buf, 850, H)
    q.text(
        30,
        48,
        f"MEDIPLAN    /    10B    +    {n:02}           离线试验    ·    中型门诊 86 间",
        20,
        teal,
        True,
        789,
    )
    q.text(30, 107, title, 34, ink, True, 785)
    for j, (k, turn, label) in enumerate(items):
        top = 139 + j * h
        t, ok, status = view(load(k), turn)
        q.line(30, top, 820, top, "#A8C4C4", 1.2)
        q.text(30, top + 50, k + "   " + label, 23, ink, True, 286)
        q.text(30, top + 93, status, 18, teal if ok else brown, True, 276)
        q.graph(t, 16, top + 121, 290, 158)
        q.text(
            33,
            top + 322,
            "患者公共图    /    " + ("四边留院" if t["concept"].get("court") else "树状分支"),
            17,
            grey,
            False,
            261,
        )
        if ok:
            ck = t["result"]["check"]
            q.text(
                30,
                top + 366,
                f"楼面 {ck['footprint']:.1f} ㎡   ·   {len(ck['legs'])} 行程",
                18,
                teal,
                True,
                275,
            )
        q.plan(t, 301, top + 10, 522, h - 21, detail=ok)
    q.line(30, H - 202, 820, H - 202, "#A8C4C4")
    for j, s in enumerate(notes):
        q.text(30, H - 154 + 35 * j, s, 20, ink, False, 790)
    q.text(30, H - 25, "研究者指定关系   /   求解器生成坐标   /   无模型调用及正式选案", 17, grey)
    q.c.showPage()
    q.c.save()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    png = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.35, 1.35))
    path = W / f"previews/round{n:02}.png"
    with path.open("xb") as f:
        f.write(png.tobytes("png"))
