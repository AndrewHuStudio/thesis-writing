"""Render verified study artifacts, never archived geometry."""

from .plans10 import Pen, ink, grey, teal, brown, names, p, fmt
from .bridge11 import W, read, log
from layout_engine.form_intent import public_network
import pymupdf, sys
from io import BytesIO


def source(folder, rev=1, *, complete=False):
    base = W / folder
    h = read(base / f"handoff{rev}.json")
    d = h["compiled"]
    net = public_network(d["graph"])
    t = dict(
        links=list(net.edges()),
        concept=d["concept"],
        variant=d["variant"],
        intent=h["organization"]["intent"],
        folder=folder,
        rev=rev,
    )
    if complete:
        s = read(base / f"study{rev}.json")
        trial = s["trials"][0]
        assert s["intent"]["binding"] == t["intent"]["binding"] and not trial["errors"]
        assert trial["check"]["plan_id"] == read(base / "passed.json")["plan_id"]
        t.update(
            result=trial,
            errors=[],
            review=s.get("clinical_review"),
            coarse=s["search"][0]["solver"]["coarse"],
        )
    return t


def header(q, n, title):
    q.text(
        36,
        52,
        "MEDIPLAN    /    11     •     0" + str(n) + "          86 间    ·    离线模拟角色回复",
        20,
        teal,
        True,
    )
    q.text(36, 119, title, 35, ink, True, 814)
    q.line(36, 153, 852, 153, teal, 2)


def draw(q, n):
    if n == 1:
        header(q, n, "同一服务归属，发布两种公共通行图")
        for j, k in enumerate(("preA", "preCourt")):
            t = source(k)
            y = 212 + 423 * j
            q.text(42, y, ["街巷分支    /    直接分配", "四边庭廊    /    绕院分流"][j], 25, ink, True)
            q.graph(t, 110, y + 30, 680, 302)
            q.text(
                42,
                y + 371,
                [
                    "分诊承接内科、外科、耳鼻喉，药事接回到达厅。",
                    "增加院廊和联廊，预留 7.6–13 米的室外院心。",
                ][j],
                21,
                grey,
                False,
                805,
            )
        q.text(42, 1098, "Topology 工具已发布，两条路径使用同一份冻结房表。", 23, teal, True)
        q.text(42, 1153, "这里只展示交接前的通行图，尚无房间级几何。", 22, brown, True)
    elif n == 2:
        header(q, n, "分诊南侧冲突从 Layout 回到 Topology")
        t = source("cycleA")
        r = read(W / "cycleA/feedback_seen.json")
        x = r["attempts"][0]["feedback"]["structure"]
        a = x["conflicts"][0]
        q.graph(t, 129, 194, 615, 265)
        q.text(50, 491, "r1    整层预留    /    " + x["status"], 25, brown, True)
        for i, line in enumerate(
            [
                f"受影响的外科单元 {a['unit']}，接面 {a['relations'][0]}。",
                "、".join(a["rooms"]),
                f"单侧进深 {a['available_m']:.1f} 米，最大必要短边加墙厚至少 {a['lower_bound_m']:.1f} 米。",
                "不能压低房间下限。首次求解在整层预留处停止。",
            ]
        ):
            q.text(50, 552 + i * 55, line, 22, ink, False, 788)
        q.line(50, 775, 831, 775, "#BBCDCA")
        q.text(50, 841, "r2    模拟回复读取了反馈    /    " + r["receipt"][:12], 24, teal, True)
        for i, line in enumerate(
            [
                "分诊服务进深上限由 0.375 跨改为 3 跨。",
                "保持外科方位、门表要求、人员权限及公共通行图。",
                "旧试排已过期，旧组织版本不能再用于生成。",
                "本页为受控冲突，r1 无平面。",
            ]
        ):
            q.text(50, 904 + i * 66, line, 23, ink, False, 779)
    elif n in [3, 4]:
        folder, rev = ("cycleA", 2) if n == 3 else ("courtA", 1)
        t = source(folder, rev, complete=True)
        header(q, n, ["树状分配  /  修订版从空坐标生成", "庭廊分配  /  四边室外留院"][n - 3])
        q.graph(t, 129, 168, 622, 185)
        q.plan(t, 30, 371, 820, 695, True)
        ck = t["result"]["check"]
        q.text(
            42,
            1118,
            f"组织 r{rev}   ·   86 间   ·   {len(ck['legs'])} 项行程   ·   计墙 {ck['footprint']:.3f} ㎡",
            23,
            teal,
            True,
            795,
        )
        q.text(42, 1173, "房间级几何通过，未选案。指纹 " + ck["plan_id"][:20], 20, ink, False, 800)
    elif n == 5:
        header(q, n, "固定候选预算，哪条软关系发生了变化")
        items = [source(k)["intent"]["selection"] for k in ("preOff", "preA")]
        for j, (left, right) in enumerate(zip(*items)):
            y = 311 + j * 91
            x = left["id"]
            changed = left["disposition"] != right["disposition"]
            if changed:
                q.rect(36, y - 47, 807, 74, "#E5F4EF")
            cells = [x, " / ".join(left["endpoints"]), f"{left['score']:.4f}"]
            for side in [left, right]:
                cells.append(
                    str(side["weight"])
                    if side["weight"]
                    else ("拒绝" if side["disposition"] == "reject" else "候补")
                )
            for m, v in enumerate(cells):
                q.text([50, 145, 432, 590, 747][m], y, v, 21, teal if changed else ink, changed)
        for x, v in zip((50, 145, 432, 590, 747), ("编号", "两端", "分值", "等权", "排序")):
            q.text(x, 222, v, 22, grey, True)
        for j, v in enumerate(
            [
                "相同 7 条评议，2 条明确拒绝，最多选 4 条。",
                "开启排序后，护理候诊与影像候诊的接面进入选择。",
                "护理候诊与便民服务转为候补。必需关系保持一致。",
                "仅验证候选选择改变，建筑质量增益未知。",
            ]
        ):
            q.text(42, 984 + j * 63, v, 22, teal if j == 0 else ink, j == 0, 807)
    else:
        raise ValueError(n)
    q.line(36, 1210, 852, 1210, teal)
    q.text(
        38, 1257, "研究者给出结构与修订   /   原角色工具与本地 Store   /   无外部调用", 18, grey, False, 810
    )
    q.c.showPage()


def mobile(n):
    assert read(W / "input.json")["design_brief"]["problem"] == p
    buf = BytesIO()
    q = Pen(buf, 890, 1290)
    draw(q, n)
    q.c.save()
    doc = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    png = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.35, 1.35))
    log(
        f"图证 round{n:02} "
        + [
            "",
            "接口预检，图谱已发布，未求解。",
            "受控冲突，r1 无几何，r2 已收反馈。",
            "修订版整层几何。",
            "庭廊整层几何。",
            "固定候选同预算对照。",
        ][n]
    )
    with (W / f"previews/round{n:02}.png").open("xb") as f:
        f.write(png.tobytes("png"))


if __name__ == "__main__":
    for n in sys.argv[1:]:
        mobile(int(n))
