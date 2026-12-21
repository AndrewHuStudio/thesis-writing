"""Render the same reviewed scenes used by the V2 comparison panel."""

import argparse
from pathlib import Path
from statistics import mean

from tools.medigraph import TAXONOMY_PATH
from core.workspace import ROOT
from tools.reviewer import validate
from tools.reviewer.scene import PRIMARY

from .plates import Atlas, DIM, EDGE, FLOW, HEAT, INK, RED, SEA, ZONE, bound, mix
from .replay import ROTATED, read


def patient_mean(view, group):
    targets = {r["id"] for r in view["rooms"] if r["group"] == group}
    return mean(t["totalM"] for t in view["routes"] if t["role"] == "patient" and t["target"] in targets)


def findings(view, code):
    return [i for i in view["issues"] if i["code"] == code]


def overview(book, a, b):
    delta = a["metrics"]["total"] - b["metrics"]["total"]
    book.start("01     /     同题改选", f"患者平均往返缩短 {delta:.2f} 米，医护仍有 4 条路径穿过候诊区",
               "五科综合医院的首层设儿科、骨科各 7 间诊室。两案使用同一任务书和场地，按各诊室分配的入口计算室内与室外往返。")
    for x, data, title in [(44, a, "初案    /    01"), (610, b, "改选    /    07")]:
        book.text(x, 654, title, 17, INK, True)
        book.text(x + 540, 652, "%.2f m" % data["metrics"]["total"], 24, SEA, True, "right")
        book.plan(data, (x, 199, 546, 428), bounds=(4, -4, 128, 86), routes=["patient"], bar=True,
                  labels=[("brief:R001:1", "A"), ("brief:R019:1", "B")])
        for j, (idx, group) in enumerate([("A", "儿科"), ("B", "骨科")]):
            book.text(x + j * 265, 169, f"{idx}    {group}    {patient_mean(data, group):.2f} m", 14, INK, True)
    book.line([(44, 141), (1156, 141)], EDGE)
    book.text(44, 108, "改善集中在骨科", 16, SEA, True)
    book.text(212, 108, "骨科移到次入口一侧，平均往返缩短 89.47 m。儿科缩短 1.72 m。两科路线各占一半，未按门诊量加权。", 13)
    book.text(212, 80, "绿色为 14 条患者路径，空心点为场地出入口。A、B 标在对应候诊区。两图同向、同尺度。", 12, DIM)


def changes(book, a, b):
    book.start("02     /     几何叠加", "骨科入口移位，急诊转运略有缩短",
               "将两版几何还原到同一场地，沿同一间骨科诊室的就诊路线对读。比较时保留原始空间标识，不按图幅分别缩放。")
    key = "brief:R023:1"
    traces = [next(t for t in view["routes"] if t["target"] == key and t["role"] == "patient") for view in (a, b)]
    book.plan(b, (44, 165, 695, 493), bounds=(5, -2, 128, 84), selected=[t["id"] for t in traces],
              ghost=a, bar=True)
    for y, color, label in [(130, RED, "初案轮廓及患者路径"), (99, SEA, "改选患者路径")]:
        book.line([(47, y+4), (88, y+4)], color, 2, None, (5, 3) if color == RED else ())
        route = traces[int(color == SEA)]
        book.text(100, y, f"{label}     /     {route['totalM']:.2f} m", 13)
    book.text(766, 638, "同题指标", 17, bold=True)
    book.text(1020, 638, "初案", 13, DIM, True, "right")
    book.text(1156, 638, "改选", 13, SEA, True, "right")
    for n, (label, field) in enumerate([
        ("急诊到达与转运  /  m", "urgent"), ("医患共线总长  /  m", "staff_overlap"),
        ("患者室外最大绕行  /  m", "detour"), ("医护穿候诊  /  条", "staff_wait"),
        ("触及净物流的污物路径  /  条", "clean_pairs"), ("缺少无遮挡外窗的诊室  /  间", "blind"),
        ("交通面积占比", "share"), ("建筑占地  /  m²", None),
    ]):
        y = 593 - n * 48
        book.line([(766, y+26), (1156, y+26)], EDGE)
        book.text(766, y, label, 12)
        for x, view in [(1020, a), (1156, b)]:
            val = view["metrics"][field] if field else view["footprintM2"]
            book.text(x, y, f"{val:.2%}" if field == "share" else val, 14,
                      SEA if x == 1156 else DIM, True, "right")
    book.text(766, 195, "代价与未解决项", 15, RED, True)
    book.text(766, 162, "占地增加 31.15 m²，交通面积占比略有上升。", 13)
    book.text(766, 134, "4 间诊室没有外窗，仍需调整外墙分配。", 13)
    book.text(766, 99, "追踪空间    /    " + key, 11, DIM)


def journeys(book, view, roles, second=False):
    if second:
        book.start("04     /     补充情景", "集中柜台会增加患者行程",
                   "集中柜台对照与实际分配路径分开统计。四类补充情景均按同一场地坐标绘制，不叠加到六类主路径热力中。")
    else:
        book.start("03     /     六类主路径", "沿场地入口、实际门洞和服务点复核流线",
                   "每张图只显示一类路径。空心点为场地出入口，污物路径由室内收集点通往场外。长度包含室外接近段，服务窗不作通行门。")
    for j, key in enumerate(roles):
        col, row = j % 3, j // 3
        if second and j == 3:
            col = 0
        x, y = 44 + col * 378, 390 - row * 302
        name, color = FLOW[key]
        summary = view["flows"][key]
        book.text(x, y+268, name, 15, color, True)
        book.text(x+350, y+268, f"{summary['count']} 条     均长 {summary['meanM']:.2f} m", 12, DIM, align="right")
        book.plan(view, (x, y, 356, 249), routes=[key], doors=False)
    if second:
        book.text(457, 305, "同一批 14 间诊室", 19, bold=True)
        for x, key in [(457, "patient"), (791, "main_counter")]:
            book.text(x, 251, "实际分配" if key == "patient" else "全部经集中柜台", 14, DIM)
            book.text(x, 204, "%.2f m" % view["flows"][key]["meanM"], 28, SEA, True)
        book.text(457, 149, "分散办理情景的平均往返短 24.86 m。这里没有计算排队时间或柜台处理能力。", 13)
        book.text(457, 118, "上楼路径只核对首层到电梯的接入。家庭服务与医技路径分别按指定服务点计算。", 12, DIM)


def layers(book, view):
    taxonomy = read(TAXONOMY_PATH)["functional_zones"]
    book.start("05     /     分区与热力", "骨科医护通道承载 70 条主路径，公共服务廊承载 65 条",
               "热力按室内路径经过的空间计数。同一条路线往返经过同一空间只计一次。颜色表示试排路径覆盖，不能据此判断实际拥堵程度。")
    for x, layer, title in [(44, "zone", "功能分区"), (610, "heat", "空间路径覆盖")]:
        book.text(x, 655, title, 16, INK, True)
        book.plan(view, (x, 241, 546, 391), layer=layer, bounds=(14, 0, 123, 84), bar=True)
    for i, key in enumerate(sorted({r["zone"] for r in view["rooms"]})):
        x, y = 44 + 182 * (i % 3), 207 - 33 * (i // 3)
        book.rect(x, y-1, 11, 11, mix(ZONE[key], .66))
        book.text(x+17, y, key + "  " + taxonomy[key]["label"], 10.5, limit=159)
    for i, label in enumerate(("0", "1–4", "5–9", "10–19", "20–49", "≥50 条")):
        x = 610 + 91*i
        book.rect(x, 207, 86, 11, HEAT[i])
        book.text(x, 184, label, 11)
    top = sorted(view["rooms"], key=lambda r: -r["heat"])[:4]
    for j, room in enumerate(top):
        x, y = 610 + j % 2 * 270, 137 - j // 2 * 33
        book.text(x, y, room["name"], 13)
        book.text(x+224, y, f"{room['heat']} 条", 14, SEA, True, "right")


def detail(book, data):
    book.start("06     /     问题定位", "两处候诊区仍有医护穿行，儿科后勤廊有两处洁污交点",
               "橙底为受影响空间，红色标出候诊区内穿行段或实际交点。两处交点来自同一条污物路径，按路径计为 1 条。")
    for j, key in enumerate(["brief:R001:1", "brief:R019:1", "儿科:rail"]):
        marks = [i for i in data["issues"] if key in i["roomIds"] and i["code"] in ("staff_wait", "clean_soiled_contact")]
        ids = [k for i in marks for k in i["routeIds"]]
        space = next(r for r in data["rooms"] if r["id"] == key)
        x = 44 + j * 378
        book.text(x, 647, space["name"], 17, INK, True)
        book.text(x, 620, key, 11, DIM)
        book.plan(data, (x, 274, 356, 326), bounds=bound(space["points"], 5), selected=ids, issues=marks, bar=True)
        book.text(x, 245, "    /    ".join(ids), 11, DIM)
        book.text(x, 201, "空间拓扑   ·   核实交接点" if j == 2 else "平面生成   ·   调整医护入口", 14, RED, True)
        if j < 2:
            book.text(x, 164, "蓝线为两条医护路径，部分路段重合。", 12)
            book.text(x, 137, "试排独立后场接入后，复查候诊区穿行条数。", 12)
        else:
            book.text(x, 164, "紫线为污物外运，绿线为净物流。", 12)
            book.text(x, 137, "核实交接时序，再比较分流或分时组织。", 12)
        x0, y0, x1, y1 = bound([p for i in marks for g in i["geometry"] for p in g["points"]])
        book.text(x, 92, f"定位范围    X  {x0:.2f}–{x1:.2f}     Y  {y0:.2f}–{y1:.2f} m", 11, DIM)


def diagonal(book, data):
    issues = findings(data, "emergency_waste_gate")
    gate = issues[0]["geometry"][0]["points"][0]
    book.start("07     /     旋转场地", "急诊和污物共用一个场地入口",
               "斜向用地的推定出入口集中于同一点。室内分流仍需结合场外到达条件复核，场地入口与建筑外门要分开判断。",
               "Layout18  /  Diagonal     ·     首层     /     单位  m")
    book.plan(data, (44, 99, 699, 558), routes=["emergency", "waste"], issues=issues, bar=True)
    book.text(773, 628, "场地坐标还原", 18, SEA, True)
    for j, (label, value) in enumerate([
        ("排布局部轴回转", "%.4f°" % data["frame"]["basis"]["ccw_deg"]),
        ("场地共用点", f"({gate[0]:.2f}, {gate[1]:.2f})"),
        ("急诊建筑外门", "1 处"), ("污物建筑外门", "2 处"),
    ]):
        y = 567 - j * 53
        book.line([(773, y+29), (1156, y+29)], EDGE)
        book.text(773, y, label, 13)
        book.text(1156, y, value, 14, bold=True, align="right")
    for y, k in [(345, "emergency"), (310, "waste")]:
        book.line([(773, y+4), (816, y+4)], FLOW[k][1], 2)
        book.text(830, y, FLOW[k][0] + "路径", 12)
    book.text(773, 245, "需由空间拓扑和需求分析共同核实", 15, RED, True)
    for i, line in enumerate(["先确认场地是否允许增加后勤入口，再复验", "急救车辆与污物转运的接入方式。红圈仅标记",
                              "几何共址，未模拟时间冲突或车辆转弯。"]):
        book.text(773, 204-i*28, line, 13)


def ledger(book, records):
    rows = [(k, v) for k, v in records.items() if k != "study-Medium-1"]
    book.start("08     /     复算索引", "24 份展示方案的 13 项指标与归档结果一致",
               "每份均按原任务书重跑几何、门洞与路径检查。下表按展示方案列出关键结果。Campus 含同题变体，另复算的 Medium 初案未重复计入。",
               "Layout18  /  handoff     ·     24 份展示成果")
    for j, (key, r) in enumerate(rows):
        col, row = divmod(j, 12)
        x = 44 + 571*col
        if not row:
            for dx, name in zip((0, 210, 313, 426, 534), ("方案", "路径数", "往返 / m", "医护穿候诊", "洁污接触")):
                book.text(x+dx, 647, name, 12, SEA, True, "right" if dx else "left")
        y = 605 - 39*row
        book.line([(x, y+24), (x+539, y+24)], EDGE)
        m = r["metrics"]
        for dx, value in zip((0, 210, 313, 426, 534),
                             (key[6:], r["routes"], f"{m['total']:.2f}", m["staff_wait"], m["clean_pairs"])):
            book.text(x+dx, y, value, 12, INK, key == "study-Medium", "right" if dx else "left")
    book.text(44, 125, "路径数含补充情景。往返为患者平均全程。洁污接触按与净物流相交或共线的污物路径计数。", 13, DIM)
    book.text(44, 92, "数据来源    /    Layout18 封存证据包中的 handoff.json 与同题候选。独立脚本复算，未调用在线模型，未核验 Rhino 视窗。", 12, DIM)


def main(folder):
    pair = validate(read(folder / "comparison.json"))
    a, b = pair["before"], pair["after"]
    rotated = validate(read(folder / (ROTATED + ".json")))
    records = read(folder / "manifest.json")["records"]
    if len(records) != 25 or (a["candidate"], b["candidate"]) != (1, 7):
        raise ValueError("Expected complete Layout18 handoff plus Medium 01")
    target = ROOT / "../docs/reviewer/Reviewer.pdf"
    target.parent.mkdir(exist_ok=True)
    book = Atlas(target)
    overview(book, a, b)
    changes(book, a, b)
    journeys(book, b, PRIMARY)
    journeys(book, b, ["upper", "family", "diagnosis", "main_counter"], True)
    layers(book, b)
    detail(book, b)
    diagonal(book, rotated)
    ledger(book, records)
    book.c.save()
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    main(parser.parse_args().folder)
