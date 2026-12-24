"""Every drawing takes its geometry from a verified floor_layout exported by mediplan.py."""

from io import BytesIO
import sys, pymupdf
from .plans10 import Pen, p, ink, grey, teal, brown, pale, names
from .audit12 import history, lines
from .delivery12 import read, W, log, FLOOR, BRIEF, STUDY, ORG
from layout_engine.validation import fingerprint


def source(label):
    folder = W / label
    record = read(folder / "verified.json")
    out = read(folder / "handoff.json")
    h = history(folder)
    floor = out["floor"]
    t = h[STUDY, record["delivery"]["study_revision"]][0]
    plan = floor["plan"]
    assert h[FLOOR, 1] == (floor, False)
    assert fingerprint(plan) == record["full_plan"] and plan == t["trials"][0]["plan"]
    assert out["check"]["plan_id"] == record["check"]
    assert h[BRIEF, 1][0]["problem"]["rooms"] == p["rooms"]
    i = floor["intent"]
    return dict(
        label=label,
        record=record,
        result=dict(plan=plan, check=out["check"]),
        errors=[],
        links=i["building"]["structure"]["routes"],
        concept=i["concept"],
        variant=t["search"][0]["variant"],
    )


def draw(n):
    buf = BytesIO()
    q = Pen(buf, 920, 1280)
    title = [
        "",
        "恢复后保留原任务书",
        "重复委派被拒绝",
        "树状方案  /  修订后交付",
        "庭廊方案  /  首次交付",
        "重新打开项目，逐项核对",
    ][n]
    q.c.setTitle("MediPlan 12 | " + title)
    q.text(
        40,
        52,
        f"MEDIPLAN   /   12     •     CLI                              0{n}   ·   离线模拟回复",
        20,
        teal,
        True,
    )
    q.text(40, 116, title, 39, ink, True, 838)
    q.line(38, 143, 880, 143, teal, 2)

    def row(y, k, note):
        q.text(43, y, k, 25, teal, True, 832)
        q.text(43, y + 53, note, 22, ink, False, 830)
        q.line(42, y + 89, 880, y + 89, "#CBDAD9")

    if n == 1:
        snap = read(W / "preflight/inspect.json")
        pending = read(W / "preflight/pending.json")
        assert snap["status"] == "blocked" and not snap["delivery"]["current"]
        h = history(W / "preflight")
        assert h[BRIEF, 1] and (FLOOR, 1) not in h
        row(216, "01   输入仅含模拟委托", "300 床中型综合医院门诊，内科、外科和耳鼻喉科。")
        row(378, "02   Analyst 发布 design_brief r1", "86 间，原 9 条行程保留，另有 3 条医护行程。")
        row(
            540, "03   模拟回复中断", "重新打开检查点，待处理节点为 " + str(pending["pending_nodes"]) + "。"
        )
        row(702, "04   恢复同一任务", "任务书和预测逐项保留。按预检范围停止，没有选案。")
        errors = read(W / "negative.json")
        row(864, "05   独立失败小样", "拒绝错版、失效来源、越界候选和不一致的组织。")
        q.text(
            45, 1050, " / ".join([errors["revision"], errors["obsolete"], errors["alien"]]), 23, brown, True
        )
        q.text(45, 1135, "预检 · 无几何     /     " + snap["task_id"], 22, grey)
    if n == 2:
        z = history(W / "tree")
        e = lines(W / "tree/failure.jsonl")[0]
        assert e["error"]["code"] == "duplicate_assignment" and (FLOOR, 1) not in z
        a = z[STUDY, 1][0]["response"][0]["feedback"]["structure"]
        x = a["conflicts"][0]
        row(218, "Topology   /   研究者设置受控冲突", "外科位于分诊南侧，进深上限设为 0.375 跨。")
        row(
            398,
            "Layout   /   " + a["status"],
            f"可用 {x['available_m']} 米，单间必要下界 {x['lower_bound_m']} 米。",
        )
        row(578, "涉及 SU01 至 SU09", "冲突关系 " + x["relations"][0] + "，未获得可接受的整层粗排。")
        row(758, "Lead   /   " + e["error"]["code"], "同一目标的重复委派被挡回。本库未发布平面。")
        row(938, "下一次改动仅在模拟回复", "新库按回执、冲突区域和修订目标重新委派，保留防重规则。")
        q.text(45, 1135, "失败保留    /    tree    /    无几何", 23, brown, True)
    if n in (3, 4):
        k = "treeA" if n == 3 else "court"
        t = source(k)
        r = t["record"]
        rev = r["delivery"]["study_revision"]
        q.graph(t, 160, 166, 590, 146)
        q.plan(t, 47, 327, 822, 630)
        q.text(
            40,
            1015,
            f"组织 r{rev}    →    试排 r{rev}    →    Lead 选案    →    floor_layout r1",
            26,
            teal,
            True,
            837,
        )
        q.text(
            40,
            1076,
            f"86 间     ·     计墙 {r['area']:.1f} ㎡     ·     12 条行程     ·     {r['steps']['used']} 步",
            23,
        )
        q.text(
            40,
            1146,
            "选案后中断，再恢复到同一成果。" if n == 3 else "两条公共路线，室外院心保留，未发生修订。",
            22,
        )
    if n == 5:
        for j, k in enumerate(("treeA", "court")):
            t = source(k)
            r = t["record"]
            x = 40 + j * 425
            q.text(x + 200, 220, "树状" if j == 0 else "庭廊", 27, teal, True, 355, 1)
            q.plan(t, x, 242, 400, 492)
            q.text(x + 200, 784, r["check"][:16], 23, ink, True, 359, 1)
        row(
            873, "inspect 与 handoff 在新进程重开", "两项的完整 JSON 与第一次导出逐项相同，未增加成果版本。"
        )
        row(
            1037,
            "篡改测量、篡改几何、错版与来源不符均拒绝",
            "仅验证工程交付。护理、药事、标本和建筑形体仍需复核。",
        )
    q.line(40, 1190, 875, 1190, teal)
    q.text(41, 1239, "正式角色工具与版本库    /    无外部调用    /    未评定医疗或建设合规", 20, grey)
    q.c.showPage()
    q.c.save()
    pdf = pymupdf.open(stream=buf.getvalue(), filetype="pdf")
    png = pdf[0].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2))
    log(f"图证 round{n:02} {title}")
    with (W / f"previews/round{n:02}.png").open("xb") as f:
        f.write(png.tobytes("png"))


if __name__ == "__main__":
    for n in sys.argv[1:]:
        draw(int(n))
