"""Chinese tables for the Layout12 evaluation draft."""


LABELS = {
    "rooms": "实体房间", "clinics": "诊室", "net_m2": "任务净面积 m²", "footprint_m2": "占地 m²",
    "area_15_18_share": "15 或 18 m² 占比", "areas": "净面积种数", "area_error": "最大单间误差 m²",
    "entries": "入口", "patient_entries": "患者入口", "approach_m": "室外接驳 m", "lobby_m2": "大厅 m²",
    "lobby_short": "大厅短边 m", "lobby_links": "大厅联系", "lobby_services": "大厅服务", "lobby_info": "导询与自助",
    "lobby_usable": "大厅可用", "lobby_seats": "大厅座位", "seats": "座位总量", "windows": "服务窗",
    "open_stations": "开放分诊台", "stations": "分诊台", "traffic_share": "交通占比", "corridor_share": "走廊占比",
    "patient_m": "患者 m", "patient_max_m": "最远患者 m", "extended_m": "扩展路径 m", "exam_m": "检查路径 m",
    "full_m": "全程 m", "staff_m": "医护 m", "station_m": "分诊至诊室 m", "delivery_m": "物流 m",
    "clean_m": "清洁物资 m", "waste_m": "污物 m", "clean_soiled_overlap_m": "洁污共线 m",
    "staff_wait": "医护穿候诊", "staff_lobby": "医护穿大厅", "delivery_wait": "物流穿候诊",
    "waste_public": "污物经公共区", "clean_soiled_common_entry": "洁污共入口",
    "shared_staff_entry": "医护共享入口", "same_wait": "候诊两步内联系", "direct_wait": "直连候诊",
    "exposed": "临外墙诊室", "cycles": "独立环数", "junctions": "交叉节点", "back_corridors": "后场走廊",
    "longest_run": "最长连续排", "row6": "长排占比", "repeated": "重复占比", "holes": "孔洞",
    "corners": "轮廓角点", "near": "近错位", "compact": "紧凑度", "hull_fill": "凸包填充",
    "slit8": "窄隙 m²", "outside_m2": "越界 m²", "fixed_overlap_m2": "固定物冲突 m²", "collisions": "碰撞",
}


def fmt(x):
    if x is None:
        return "—"
    if isinstance(x, bool):
        return str(int(x))
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x).replace("|", "／").replace("\n", " ")


def table(header, rows):
    def line(items):
        return "| " + " | ".join(map(fmt, items)) + " |"
    return [line(header.split()), line(["---"]*len(header.split())), *map(line, rows), ""]


def ids(names):
    return "、".join(names) if names else "无"


def ratio(a, b):
    return f"{a}/{b}"


def totals(name, b):
    d = b["diversity"]
    return [name, ratio(b["first_ok"], b["total"]), ratio(b["passed"], b["trials"]),
            ratio(b["successes"], b["total"]), b["multiple"], ratio(d["structure"], d["structure_n"]),
            ids(b["failures"])]


def case_row(key, r):
    sel = r["ranked"]
    winner = sel[0] if sel else {}
    m = winner.get("metrics", {})
    cols = ("entries", "lobby_usable", "traffic_share", "patient_m", "full_m", "staff_m", "delivery_m",
            "clean_soiled_overlap_m", "cycles", "longest_run")
    return [key, r.get("requested_rooms"), r.get("requested_net_m2"), r["first_ok"],
            ratio(r["passed"], r["trial_count"]), winner.get("trial"), winner.get("form"),
            *(m.get(k) for k in cols)]


def details(name, b):
    c = b["cases"]
    lines = [f"## 批次 {name}（{b['mode']}）", "",
             f"归档于 {b['freeze']}。此批次 tools/layout12 源文件清单摘要为 `{b['engine']}`。", ""]
    if next(iter(c.values())).get("old"):
        preserved = sum(r.get("schedule_preserved") is True for r in c.values())
        lines += [(f"与 Layout11 原题逐项比对，{preserved}/{len(c)} 题在策划后保留完整清单与指定关系。"
                  "已校验原题文件、旧版首图哈希和新旧入选方案中每间任务空间的标识、科室、名称、类型、"
                  "目标净面积与净矩形。模型批次对照同一份 Y09 输入，仅另附候选关系。"), ""]
    lines += table("实体房间 首试 试排 选出首案 多案题 结构不同对 失败题",
                   (totals(scale,v) for scale,v in b["by_scale"].items()))
    lines += table("题号 房间 任务净面积 首试 通过/试排 首案序号 构思 入口 大厅可用 交通比 患者 全程 医护 物流 洁污共线 环数 最长排",
                   (case_row(k,r) for k,r in c.items()))
    failures = [(k, r["case_error"] or "、".join(f"{v}×{n}" for v,n in r["problems"].items()) or "无试排")
                for k,r in c.items() if not r["case_ok"]]
    if failures:
        lines += table("失败题 错误或各类问题涉及的试排次数", failures)
    if b["problems"]:
        lines += ["所有试排中，以下问题按每次试排每类至多记一次。同次试排可能有多项问题。", "",
                  "、".join(f"{fmt(v)} × {n}" for v,n in b["problems"].items()) + "。", ""]
    if b["metrics"]:
        lines += ["### 各题首案分布", "",
                  ("每题权重相同。二值项按 0 或 1 计，总和列只列二值项与穿行等事件数。"
                  "若某项路线未算出，相关列按该项自身的有效样本数汇总。"), ""]
        rows = []
        for k,label in LABELS.items():
            if k not in b["metrics"]:
                continue
            m = b["metrics"][k]
            show = isinstance(m["low"], bool) or k in {"staff_wait","delivery_wait","staff_lobby","waste_public"}
            rows.append([label, m["n"], m["median"], m["low"], m["high"], m["total"] if show else None])
        lines += table("指标 有效题 中位 最低 最高 总和", rows)
    if b["multiple"]:
        lines += ["### 同题入选方案间的差异", "",
                  "按每题入选方案两两配对，各项给出不同的对数。改变构思名称不计作结构改变。", ""]
        rows = []
        for k,r in c.items():
            d = r["diversity"]
            if d["pairs"]:
                forms = "、".join(x["form"] for x in r["ranked"])
                cols = ("structure","cycles","junctions","entries","lobby_links","direct_wait",
                        "same_wait","corners","holes","longest_run","back_corridors")
                rows.append([k, forms, d["pairs"], *(d[m] if d[m+"_n"] else None for m in cols)])
        lines += table("题号 按排名构思 配对数 公共网络 环数 交叉 入口 大厅联系 直候 两步内候诊 转角 孔洞 最长排 后场走廊", rows)
    return lines


def contrast(name, d):
    lines = [f"## 同题比较　{name}", "",
             (f"匹配 {d['matched']}/{d['total']}，缺少一方首案的题目有 {ids(d['unmatched'])}。"
             "差值按箭头右端减左端，逐题计算后取中位数。下降与上升只表示数值方向。"), ""]
    if "changed_schedule" in d:
        lines += [("先验开关对照剔除 Resize，逐题校验原始委托相同。"
                  f"策划后清单变化的题目为 {ids(d['changed_schedule'])}。"
                  f"首案公共网络指纹变化的题目为 {ids(d['changed_structure'])}。"
                  "当策划清单随开关改变时，比较反映策划和后续生成的共同作用。"), ""]
    rows = []
    for k,label in LABELS.items():
        if k in d["metrics"]:
            m = d["metrics"][k]
            rows.append([label, m["n"], m["left"], m["right"], m["delta"], m["down"], m["equal"], m["up"]])
    if rows:
        lines += table("指标 配对数 左中位 右中位 变化中位 降 平 升", rows)
    if d["matched"] > 1:
        keys = ("rooms", "net_m2", "traffic_share", "patient_m", "full_m", "staff_m", "delivery_m",
                "staff_wait", "clean_soiled_overlap_m", "cycles", "longest_run")
        lines += table("题号 Δ房间 Δ任务净面积 Δ交通比 Δ患者 Δ全程 Δ医护 Δ物流 Δ医护穿候诊 Δ洁污共线 Δ环数 Δ最长排",
                       ([k, *(v.get(m) for m in keys)] for k,v in d["delta_by_id"].items()))
    return lines


def render(summary):
    lines = ["# Layout12 实验量化复核", "",
             (f"共 {len(summary['batches'])} 批，明细表 {summary['rows']} 行。"
             "每批按发出委托统计，未产出首案仍计入分母。不同批次可重复使用同题，不能加总为独立样本。"), "",
             ("首试指 trial01，通过数以存档审查结果为准。首案只取 r01 和 review01，"
             "逐项核对入选名次、原试排记录及图纸摘要。试排通过仅代表该版本自动校验通过。"
             "实际服务能力、感染防控、规范符合性和建筑品质仍需专门审查。"), "",
             ("实体房间按清单剔除分科候诊厅计数，任务净面积包含候诊厅，排除另行生成的大厅、门斗和走廊。"
             "距离单位为 m，面积单位为 m²，比例按 0 至 1 记录。净矩形与目标逐间容差 0.01 m²，"
             "总净面积显示值因坐标取整允许小于 0.001 m² 的差异。路线指标沿用审查器定义。"
             "缺项用 — 表示。结构指纹用于识别公共通行图的组织变化，相同指纹不能证明两方案完全相同。"), ""]
    lines += table("批次 首试通过 通过/试排 选出首案 多案题 结构不同对 失败题",
                   (totals(name,b) for name,b in summary["batches"].items()))
    lines += [("CSV 中每次试排一行。没有试排时用 trial=0 保留失败委托。rank 仅记录入选排名，"
              "champion 标记首案。old_ 列为 Layout11 原首案经统一复核得到的对照值，在同题各行重复，"
              "统计时每题只计一次。old_input_sha256 与 old_plan_sha256 可核对原始文件。"
              "算法内部代价和先验距离不参与跨版本配对。"), ""]
    for name,b in summary["batches"].items():
        lines += details(name,b)
    for name,d in summary["comparisons"].items():
        lines += contrast(name,d)
    return "\n".join(lines)
