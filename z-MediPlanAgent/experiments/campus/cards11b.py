"""Local mobile proofs from closed stores, using the project's floor drawing convention."""

from io import BytesIO
import sys, pymupdf
from .plans10 import Pen, ink, grey, teal, brown, p, pale
from .bridge11b import W, read, log, public_network, BRIEF

assert p == read(W / "input.json")[BRIEF]["problem"]
labels = {"O": "关接面目标", "E": "等权", "R": "顺序加权"}
rounds = {1: [], 2: ["TE", "TR", "TO"], 3: ["CE", "CR", "CO"], 4: ["TE2", "TR2"]}


def source(k):
    folder = W / k
    study = read(folder / "study1.json")
    trial = study["trials"][0]
    d = read(folder / "handoff1.json")["compiled"]
    r = study["search"][0]["solver"]
    t = dict(
        result=trial,
        coarse=r["coarse"],
        concept=d["concept"],
        errors=trial["errors"],
        links=list(public_network(d["graph"]).edges()),
        variant=d["variant"],
        search=r,
    )
    if not trial["errors"]:
        assert trial["check"]["plan_id"] == read(folder / "passed.json")["plan_id"]
    return t


def fixture(q, x, y, w, h, test):
    z = test["plan"]
    s = min(w / 8, h / 5)
    a = x + w / 2 - 2 * s
    b = y + (h + 5 * s) / 2
    for k, (l, d, r, u) in z["boxes"].items():
        q.rect(
            a + l * s,
            b - u * s,
            (r - l) * s,
            (u - d) * s,
            dict(L="#E9EFF2", A="#B4E1D8", B="#F8E4B6", R="#E9EFF2")[k],
            ink,
            1.2,
        )
        q.text(
            a + (l + r) * s / 2,
            b - (d + u) * s / 2 + 6,
            dict(L="西", R="东").get(k, k),
            18,
            ink,
            True,
            48,
            1,
        )
    for door in z["doors"]:
        l, d = door["point"]
        q.line(a + l * s, b - (d + 0.55) * s, a + l * s, b - (d - 0.55) * s, brown, 6)


def draw(n):
    buf = BytesIO()
    q = Pen(buf, 900, 1240)
    q.c.setTitle("11B · 接面作用 · " + str(n))
    q.text(
        38, 53, "MEDIPLAN      /     11B     •     FREQUENCY                  0" + str(n), 20, teal, True
    )
    title = [
        "",
        "接面能改变朝向，不能替代门",
        "树状分配  /  三组独立试排",
        "庭廊分流  /  三组独立试排",
        "树状分配  /  复算核验",
    ][n]
    q.text(37, 114, title, 38, ink, True)
    q.line(38, 143, 862, 143, teal, 2)
    if n == 1:
        q.text(38, 191, "几何小样  ·  合成权重  ·  不用于推断模型效果", 24, grey)
        for j, test in enumerate(read(W / "fixture.json")):
            y = 223 + 219 * j
            fixture(q, 37, y, 297, 177, test)
            q.text(
                366,
                y + 38,
                ["关闭接面目标", "两边等权", "东侧权重略高", "西侧患者门必须保留"][j],
                26,
                teal,
                True,
            )
            q.text(
                366,
                y + 88,
                [
                    "保留 A 在西、B 在东。",
                    "接触任一侧均得 120，保留原向。",
                    "A 翻到东侧，得 180。",
                    "A 保留在西侧，得 170。",
                ][j],
                22,
            )
            q.text(
                366,
                y + 135,
                [
                    "红线是 A 与 B 的医护门。",
                    "权重只作用于共墙。",
                    "A 与东侧共墙，没有新增门。",
                    "高分东接面与西侧必要通行冲突。",
                ][j],
                21,
                grey,
            )
        q.text(38, 1134, "固定 4 × 5 米组团，两个房间尺寸不变。第 4 行单独测试患者门。", 21, ink)
    else:
        keys = rounds[n]
        rows = [source(k) for k in keys]
        good = [v for v in rows if not v["errors"]]
        same = len(good) == len(keys) and all(
            v["result"]["plan"] == good[0]["result"]["plan"] for v in good
        )
        if n == 4:
            same = same and all(
                source(k[0:2])["result"]["plan"] == v["result"]["plan"] for k, v in zip(keys, rows)
            )
        q.text(
            38,
            191,
            "86 间  ·  冻结六项评议  ·  " + ("逐项复核平面一致" if same else "各组结果见表"),
            24,
            grey,
        )
        q.plan(good[0] if good else rows[0], 35, 217, 823, 623)
        q.text(
            37,
            860,
            ("上图为 " + keys[0] + " 的完整试排" if good else "未通过，图示仅作诊断")
            + "     /     "
            + ("独立复算" if n == 4 else "三种权重设定"),
            22,
            teal,
            True,
            804,
        )
        for j, (k, v) in enumerate(zip(keys, rows)):
            y = 924 + 63 * j
            q.rect(36, y - 31, 826, 51, pale if j % 2 == 0 else "#F4F6F7")
            q.text(48, y, k + "  " + labels[k[1]], 21, ink, True)
            if v["errors"]:
                q.text(316, y, str(v["errors"][:2]), 20, brown, True, 530)
                continue
            t = v["result"]
            q.text(310, y, t["check"]["plan_id"][:16], 20, ink)
            walls = v["search"]["contacts"]["choice"]["after"]["detail"]
            q.text(
                602,
                y,
                f"接面 {sum(e['wall_dm']>=18 for e in walls.values())}/4    {t['seconds']:.1f} 秒",
                21,
                teal,
                True,
                244,
            )
        q.text(38, 1123, "四条候选同分，顺序权重包含原评议顺序。接面只计共墙达到 1.8 米。", 21, grey, 817)
    q.line(36, 1160, 862, 1160, teal)
    q.text(
        37,
        1204,
        "离线验证    /    "
        + ("CP-SAT 互斥小样" if n == 1 else "模拟决策回复，实际角色工具与几何求解，未选案"),
        20,
        grey,
    )
    q.c.showPage()
    q.c.save()
    pdf = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    png = pdf[0].get_pixmap(matrix=pymupdf.Matrix(1.25, 1.25))
    log(f"图证 round{n:02} {title}")
    with (W / f"previews/round{n:02}.png").open("xb") as f:
        f.write(png.tobytes("png"))


if __name__ == "__main__":
    for n in sys.argv[1:]:
        draw(int(n))
