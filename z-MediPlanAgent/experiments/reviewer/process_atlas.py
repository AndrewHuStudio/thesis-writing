"""Indoor review plates from the same six rechecked runs as the interactive process."""

from core.workspace import ROOT
from tools.reviewer import validate
from tools.reviewer.changes import verify

from .plates import Atlas, DIM, EDGE, FLOW, INK, PALE, RED, SEA, bound
from .process import EXAMPLE
from .replay import read


def patient(run, i):
    return run["flows"][i]["patient"]["meanM"]


def overview(book, runs):
    totals = [sum(r["pair"]["before"]["metrics"][k] for r in runs) for k in ("staff_wait", "clean_pairs")]
    trips = sum(len(r["pair"]["before"]["routes"]) for r in runs)
    book.start("01     /     复验总览", f"六份首层平面中，{sum(totals)} 条路径的两类冲突均已消除",
               f"复验保留 {trips} 条路径任务，含补充情景。原案中 {totals[0]} 条医护路径穿越候诊，"
               f"{totals[1]} 条污物路径接触净物流。患者室内行程和交通面积占比均有增加。",
               "Layout18    /    六案定向调整     ·     首层")
    xs = [44, 325, 475, 706, 924, 1154]
    fields = ["平面", "医护穿候诊 / 条", "洁污接触 / 条", "患者平均往返 / m", "医患共线 / m", "交通面积占比"]
    for x, tag in zip(xs, fields):
        book.text(x, 654, tag, 13, SEA, True, "right" if x > 44 else "left")
    for j, r in enumerate(runs):
        y = 601 - j * 54
        if not j % 2:
            book.rect(40, y-18, 1120, 49, PALE)
        a, b = [r["pair"][k]["metrics"] for k in ("before", "after")]
        values = [r["name"] + "   /   " + r["key"], f'{a["staff_wait"]} → {b["staff_wait"]}',
                  f'{a["clean_pairs"]} → {b["clean_pairs"]}', f'{patient(r,0):.2f} → {patient(r,1):.2f}',
                  f'{a["staff_overlap"]:.2f} → {b["staff_overlap"]:.2f}', f'{a["share"]:.2%} → {b["share"]:.2%}']
        for i, (x, value) in enumerate(zip(xs, values)):
            color = RED if i == 4 and b["staff_overlap"] > a["staff_overlap"] else SEA if i in (1, 2) else INK
            book.text(x, y, value, 15, color, i < 3, "right" if i else "left")
    book.line([(44, 292), (1156, 292)], EDGE)
    for i, (title, note) in enumerate([
        ("生成", "按归档位姿和冻结关系候选重建原案，逐案核对平面指纹。路径起止取建筑外门，室外接近段不计入行程。"),
        ("审查", "Reviewer 记录穿越候诊的路径段及洁污中心线接触位置。每条污物任务只计一次，交点数可能更多。"),
        ("调整", "Layout 重排诊室接入廊和门洞，Topology 按外运门调整后勤用房顺序。每案最多试排三次，保留失败记录。"),
        ("复验", "独立重算几何、门洞和可达路径。斜向平面的医患共线增加 7.13 m，仍需优化。其余专项按各页列示。"),
    ]):
        y = 247 - 49*i
        book.text(44, y, "0%d    %s" % (i+1, title), 15, SEA, True)
        book.text(191, y, note, 14, INK, limit=955)


def show(book, run, changes, row, *, detail=False):
    a, b = run["pair"]["before"], run["pair"]["after"]
    refs = [q["evidence"] for q in changes]
    routes = {key for ev in refs for key in ev["routeIds"]}
    tasks = {(r["role"], r["target"]) for r in a["routes"] if r["id"] in routes}
    marks = [i for i in a["issues"] if i["id"] in {ev["finding"] for ev in refs}]
    spaces = {k for ev in refs for k in ev["roomIds"] + [ev["targets"][0]]}
    bounds = bound([p for v in (a,b) for r in v["rooms"] if not detail or r["id"] in spaces
                    for p in r["points"]], 3 if detail else 2)
    for i, (x, view) in enumerate([(44, a), (609, b)]):
        chosen = [r for r in view["routes"] if (r["role"], r["target"]) in tasks]
        y, height = row
        pt = book.plan(view, (x, y, 547, height), bounds=bounds, selected=[r["id"] for r in chosen],
                       issues=[] if i else marks, indoor=True, bar=True)
        if detail:
            role = "staff" if changes[0]["code"] == "staff_wait" else "waste"
            route = next(r for r in chosen if r["role"] == role)
            for room in view["rooms"]:
                if room["id"] not in spaces and room["id"] not in refs[0]["targets"] and not (
                    role == "staff" and room["id"].endswith(":access") and room["id"].startswith("儿科")
                ):
                    continue
                if room["id"].endswith(":rail"):
                    continue
                a0, b0, a1, b1 = bound(room["points"])
                dx, dy = pt(((a0 + a1)/2, (b0 + b1)/2))
                title = room["name"].replace("儿科", "").replace("普通诊室", "诊室").replace("诊室接入廊", "接入廊")
                if y + 10 < dy < y + height - 10:
                    book.text(dx, dy-3, title, 10, INK, True, "center", limit=30)
            value = f'{FLOW[role][0]}路径    {route["indoorM"]:.2f} m'
        else:
            m = view["metrics"]
            value = f'穿候诊  {m["staff_wait"]}    /    洁污接触  {m["clean_pairs"]}'
        book.text(x, y+height+12, "改案" if i else "原案", 15, SEA if i else INK, True)
        book.text(x+547, y+height+12, value, 13, SEA if i else DIM, True, "right")


def detail(book, run):
    book.start("02     /     局部证据", "儿科诊室改从接入廊开门，污物间移至外运端",
               "同一任务在同尺度下对读。蓝线为医护路径，红色为穿候诊段或洁污交点。下图绿色为净物流，紫色为污物外运。")
    for code, y, title in [("staff_wait", 428, "Layout"), ("clean_soiled_contact", 136, "Topology")]:
        q = next(q for q in run["requests"] if q["code"] == code)
        show(book, run, [q], (y, 220), detail=True)
        ev = q["evidence"]
        book.text(44, y-24, title + "     /     " + ev["request"], 13, INK, True)
        book.text(1154, y-24, "   ·   ".join(ev["routeIds"]), 12, DIM, align="right")
    book.text(44, 75, "洁污接触按中心线相交或共线识别。两个交点对应同一条污物路径。图中不判断同时通行或感染风险。", 12, DIM)


def plate(book, run, i):
    a, b = run["pair"]["before"], run["pair"]["after"]
    delta = patient(run, 1) - patient(run, 0)
    changes = run["requests"]
    edits = run["edits"]
    aisles = [e for e in edits if e["kind"] == "access"]
    rails = [e for e in edits if e["kind"] == "service"]
    names = {r["id"]: r["name"] for r in b["rooms"]}
    changed = run["pair"]["comparison"]["rooms"]
    text = f'重排 {len(rails)} 组后勤用房' if rails else "保留后勤顺序，原案无洁污接触"
    book.start(f'{i:02d}     /     {run["name"]}平面',
               f'{run["name"]}平面经 {len(run["trials"])} 次试排，患者平均往返增加 {delta:.2f} m',
               f'新增 {len(aisles)} 条诊室接入廊，{text}。调整 {len(changed["changed"])} 个原有空间，复验保留 {len(a["routes"])} 条任务。',
               'Layout18  /  ' + run["key"] + "     ·     首层     /     单位  m")
    show(book, run, changes, (237, 406))
    for j, (title, color) in enumerate([("医护", FLOW["staff"][1]), ("净物流", FLOW["logistics"][1]),
                                        ("污物", FLOW["waste"][1]), ("原案冲突", RED)]):
        x = 44 + 121*j
        book.line([(x, 210), (x+25, 210)], color, 2.5)
        book.text(x+34, 206, title, 12)
    book.text(1156, 206, "仅绘制原案涉及冲突的任务及其改案路径。空心端点为建筑外门。", 12, DIM, align="right")
    book.line([(44, 183), (1156, 183)], EDGE)
    for y, title, value in [
        (149, "Layout", "、".join(e["aisle"].split(":")[0] for e in aisles) +
         "增设 2.1 m 接入廊。" + ("调整诊廊边界 0.72 m，解决前往骨科卫生间时新增的穿候诊问题。" if
                               any(e["junction"] for e in aisles) else "调整诊室门洞与相邻房间，重新核对净空和候诊席位。")),
        (116, "Topology", "，".join(names[e["waste"]] + "靠近外运门 " + e["exit"] for e in rails) if rails else
         "复核净物配送和污物外运关系，无需移动污物间。"),
        (83, "Reviewer", f'仍有 {b["metrics"]["blind"]} 间诊室缺少无遮挡外窗，'
         f'{b["metrics"]["supply"]} 条净物流路径经过公共区，{b["metrics"]["waste_public"]} 条污物路径经过公共区。'),
    ]:
        book.text(44, y, title, 13, SEA, True)
        book.text(177, y, value, 13, limit=975)


def main():
    runs = read(EXAMPLE)["cases"]
    if len(runs) != 6 or runs[0]["key"] != "Medium":
        raise ValueError("Expected the six-case acceptance package")
    for run in runs:
        pair = validate(run["pair"])
        result = verify(pair["before"], pair["after"], run["requests"])
        if result != run["recheck"] or result["open"]:
            raise ValueError("Recheck the acceptance conclusion")
    target = ROOT / "../docs/reviewer/Reviewer-process.pdf"
    book = Atlas(target)
    book.c.setTitle("门诊首层审查 | 医护穿候诊与洁污交叉 · 六案复验")
    overview(book, runs)
    detail(book, runs[0])
    for i, run in enumerate(runs, 3):
        plate(book, run, i)
    book.c.save()
    print(target)


if __name__ == "__main__":
    main()
