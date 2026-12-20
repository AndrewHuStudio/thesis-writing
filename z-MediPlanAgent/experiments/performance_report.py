"""Make the compact Phase 1.5 evidence archive and charts from measured runs."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from contextlib import closing
import sqlite3
from pathlib import Path
from statistics import median
from zipfile import ZipFile, ZIP_DEFLATED

from core.workspace import ROOT
from experiments.performance_coordination import audit, coordination, supplemental
from experiments.performance_metrics import aggregate, disk, group_data, historical, quality
from experiments.performance_run import INPUT, OUT, dump, load, save

DOC = ROOT/"docs/phase1-performance"
CASES = "ABCDEFGI"
FOCUS = "BEFI"
PRIMARY = {k: ("release" if k in FOCUS else "verify") for k in CASES}
TRIALS = ("control", "baseline", "reference", "candidate", "pass2", "verify", "release", "repeat", "settled", "integration", "confirm", "routes1", "routes2")
FOLLOW = ("read", "B-revise", "B-compare", "B-return", "B-reselect", "B-final")


def raw(folder):
    return json.loads((OUT/folder).read_text("utf-8-sig"))


def rows(label):
    lines = (OUT/(label+".jsonl")).read_text("utf-8-sig").splitlines()
    return {x["case"]: x for x in map(json.loads, lines)}


def summary(key):
    with ZipFile(INPUT) as z:
        source = json.loads(z.read(key+".json"))
    report = source["review"]
    return dict(routes=len(report["routes"]), entries=len(report["entries"]), rooms=len(report["rooms"]),
                opening_kinds=dict(Counter(d["kind"] for d in source["floor_layout"]["plan"]["doors"])),
                functions=source["design_brief"]["ground_program"]["case"]["departments"],
                patient=report["indoor"]["patient"], brief_rows=len(source["design_brief"]["rooms"]),
                roles=dict(Counter(r["role"] for r in report["routes"])), geometry=report["planId"],
                findings={k: report["metrics"][k] for k in ("staff_wait", "clean_pairs", "waste_public")})


def checked(path):
    result = load(path/"result.json")
    cached = path/"independent.json"
    if result["status"] == "completed" and not cached.exists():
        save(cached, quality(path, path.parent.name))
    if cached.exists():
        return load(cached)
    return dict(status=result["status"], stop=result["stop_reason"])


def collect(old, *, partial=False):
    groups = {}
    for group in TRIALS:
        groups[group] = group_data(OUT/group)
        for key, row in groups[group].items():
            root = OUT/group/key
            for stage in row["stages"]:
                folder = root/stage["name"]
                setup = load(folder/"run.json")
                stage.update(commit=setup["commit"], input_sha256=setup.get("input_sha256"),
                             timing=load(folder/"timing.json"))
            row["quality"] = checked(root/row["stages"][-1]["name"])
    if partial:
        return groups
    base = historical(old)
    panel = {key: groups[g][key] for key, g in PRIMARY.items()}
    for k, row in panel.items():
        assert row["stages"][0]["commit"].startswith("5748f28"), k
        db = OUT/PRIMARY[k]/k/"project.sqlite3"
        with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
            history = []
            for rev, value in conn.execute("SELECT revision,value FROM artifact_revisions "
                                           "WHERE key='ground_study' ORDER BY revision"):
                study = json.loads(value)
                history.append(dict(version=rev, count=len(study["plans"]), seed=study["method"]["seed"],
                                    mode=study["method"]["mode"], sources=study["sources"]))
            row["studies"] = history
        base[k]["quality"] = summary(k)
    for g in ("release", "repeat"):
        for key in FOCUS:
            assert groups[g][key]["stages"][0]["commit"] == panel[key]["stages"][0]["commit"]
    follow = {}
    root = OUT/"pass2/B"
    for name in FOLLOW:
        folder = root/name
        answer = load(folder/"result.json")
        assert answer["task_id"] == load(root/"design/result.json")["task_id"]
        follow[name] = aggregate([folder])
        if name in ("B-revise", "B-return", "B-reselect"):
            follow[name]["quality"] = checked(folder)
        follow[name]["answer"] = answer["result"]
        follow[name]["input"] = load(folder/"run.json")["action"][3:]
    assert follow["B-return"]["quality"]["geometry"] == groups["pass2"]["B"]["quality"]["geometry"]
    assert follow["B-reselect"]["quality"]["geometry"] == follow["B-revise"]["quality"]["geometry"]
    replays = {k: rows(k) for k in ("formal0", "paths1", "formal1", "formal2", "formal3", "design1", "batch",
                                    "repair-old", "repair-new", "revision3", "revision4")}
    for label in ("formal1", "formal2", "formal3", "paths1", "design1", "batch"):
        for k, result in replays[label].items():
            assert all(replays["formal0"][k][f] == result[f] for f in ("report", "geometry", "assessment"))
    assert replays["repair-old"]["B"]["published"] == replays["repair-new"]["B"]["published"]
    assert replays["repair-old"]["B"]["report"] == replays["repair-new"]["B"]["report"]
    query = OUT/"release/B/read"
    quick = aggregate([query]) | {"answer": load(query/"result.json")["result"]}
    report = dict(phase1=base, primary=PRIMARY, groups=groups, follow=follow, read_only=quick,
                  multi_db=disk(root/"project.sqlite3"),
                  context=raw("context-final.json"), database=raw("packed.json"),
                  prediction=raw("prediction-pilot.json"), replay=replays,
                  source_archive=sha256(INPUT.read_bytes()).hexdigest())
    report["coordination"] = coordination(PRIMARY, FOLLOW)
    report["supplemental"] = supplemental(checked)
    for group in ("integration", "settled", "confirm", "routes1", "routes2"):
        for key, result in groups[group].items():
            result["coordination"] = audit([OUT/group/key/stage["name"] for stage in result["stages"]])
    report["final"] = {k: "confirm" if k in FOCUS else "integration" for k in CASES}
    return report


def archive(data):
    entries = {"measurements.json": dump(data).encode()}
    for filename in ("performance_run.py", "performance_metrics.py", "performance_replay.py",
                     "performance_coordination.py", "performance_report.py"):
        entries["experiments/"+filename] = Path(__file__).with_name(filename).read_bytes()
    manifest = {name: sha256(value).hexdigest() for name, value in entries.items()}
    with ZipFile(DOC/"evidence.zip", "w", ZIP_DEFLATED, compresslevel=9) as z:
        for path, blob in entries.items():
            z.writestr(path, blob)
        z.writestr("manifest.json", dump(manifest).encode())


def table(data):
    return {k: data["groups"][v][k] for k, v in data["primary"].items()}


def final_runs(data):
    panel = {k: data["groups"][group][k] for k, group in data["final"].items()}
    for key, row in panel.items():
        assert all(s["commit"].startswith("959ac05") for s in row["stages"])
        assert row["stages"][0]["input_sha256"] == table(data)[key]["stages"][0]["input_sha256"]
    return panel


def totals(group):
    return sum((Counter(r["totals"]) for r in group.values()), Counter())


def measured(row):
    return row["quality"]["status"] == "rechecked"


def combined(group):
    stats = totals(group)
    return dict(seconds=sum(r["seconds"] for r in group.values()), **stats)


def reduction(before, after):
    return f"{100*(1-after/before):.1f}%"


def context(data):
    return sum((Counter(v) for case in data["context"].values() for v in case.values()), Counter())


def pdf(data, verdict):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, file in (("ya", "msyh"), ("bold", "msyhbd")):
        pdfmetrics.registerFont(TTFont(name, "C:/Windows/Fonts/"+file+".ttc", subfontIndex=0))
    width, height = 900, 630
    c = Canvas(str(DOC/"Performance.pdf"), pagesize=(width, height))
    c.setTitle("MediPlan V2 | Phase 1.5 五智能体性能与稳定性验收")
    navy, muted, teal, orange = "#142D42", "#50677A", "#007668", "#AC461D"
    pale, line = "#E9F4F0", "#D3DFE4"
    def block(x, y, w, h, color):
        c.setFillColor(HexColor(color))
        c.rect(x, height-y-h, w, h, fill=1, stroke=0)

    def text(x, y, value, size=11, color=navy, bold=False, limit=None, align="left"):
        font = "bold" if bold else "ya"
        s = str(value)
        if limit:
            size = min(size, size*limit/max(1, pdfmetrics.stringWidth(s, font, size)))
        if size < 8.4 or (align == "left" and x+pdfmetrics.stringWidth(s, font, size) > width-20):
            raise ValueError(f"Text layout overflow: {s}")
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        draw = c.drawRightString if align == "right" else c.drawString
        draw(x, height-y, s)

    def page(i, title, subtitle):
        if i > 1:
            c.showPage()
        block(0, 0, width, 7, teal)
        text(42, 36, "MEDIPLAN   /   V2     +     PHASE 1.5", 11, teal, True)
        text(856, 36, f"后端性能与设计质量     {i:02d}   /   08", 10, muted, align="right")
        text(42, 78, title, 24, navy, True, 812)
        text(42, 105, subtitle, 11.5, muted, limit=810)
        block(42, 592, 816, 1, line)
        text(42, 612, "工程验收    /    Windows · Python 3.12 · DeepSeek V4.1 Flash 1214 / bd3", 9.5, muted)
        text(856, 612, "2026.12.20     主对照  123916c  →  5748f28", 9.5, muted, align="right")

    def grid(y, labels, sizes, rows, gap=31, colored=()):
        assert sum(sizes) <= 817
        for i, row in enumerate([labels]+rows):
            yy = y+i*gap
            block(42, yy, sum(sizes), gap, navy if i == 0 else ("#F0F5F7" if i % 2 else "#FFFFFF"))
            x = 42
            for col, (s, cell) in enumerate(zip(sizes, row, strict=True)):
                color = "#FFFFFF" if i == 0 else (teal if col in colored else navy)
                text(x+9, yy+gap/2+4, cell, 10.6 if i == 0 else 11.2, color,
                     i == 0 or col in colored, s-14)
                x += s
        block(42, y+(len(rows)+1)*gap, sum(sizes), 1, line)

    def note(y, title, lines):
        block(42, y, 4, 29+19*len(lines), teal)
        text(57, y+14, title, 13, teal, True)
        for idx, content in enumerate(lines):
            text(57, y+37+19*idx, content, 10.7, navy, limit=792)

    def bars(x, y, label, a, b, units, span=238):
        text(x, y, label, 12, navy, True)
        mx = max(a, b, 1)
        for idx, (val, color) in enumerate(((a, "#8297AB"), (b, teal))):
            top = y+12+idx*22
            block(x, top, (span-96)*val/mx, 12, color)
            text(x+span-2, top+11, f"{val:,.1f} {units}", 10.8, color, True, align="right")

    before, after = data["phase1"], table(data)
    old, new = combined(before), combined(after)
    done = sum(measured(r) for r in after.values())
    fresh = sum(measured(r) and len(r["stages"]) == 1 for r in after.values())
    page(1, f"八项首层设计完成 {done} 项，首轮预算内交付 {fresh} 项",
         "同题、同模型、同任务标准与步数上限。灰色为第一阶段，绿色为首次固定版。第 7 页核对协同恢复，第 8 页列出最终复测。")
    for i, (name, k, scale, units) in enumerate((("平均模型完成", "calls", 1, "次"),
                                                ("平均输入", "input_tokens", 10000, "万 Token"),
                                                ("平均端到端时间", "seconds", 1, "秒"))):
        bars(44+280*i, 142, name, old[k]/8/scale, new[k]/8/scale, units)
    cells = []
    for k in CASES:
        a, b = before[k], after[k]
        x, y = a["totals"], b["totals"]
        cells.append([k, f'{x["calls"]} → {y["calls"]}', f'{x["input_tokens"]/1e4:.1f} → {y["input_tokens"]/1e4:.1f}',
                      f'{a["seconds"]:.1f} → {b["seconds"]:.1f}', f'{x["read_artifact"]} → {y.get("read_artifact", 0)}',
                      ("续办完成" if len(b["stages"]) > 1 else "首轮完成") if measured(b) else "未交付"])
    grid(215, ["案例", "模型调用 / 次", "输入 / 万 Token", "用时 / 秒", "原文读取 / 次", "最终状态"],
         [65, 132, 174, 172, 148, 125], cells, 29, (3, 5))
    note(495, verdict, [
        "用时按命令启动至退出累计，包含续办进程。种子导入、人工等待和后验复算另计。未完成尝试只计消耗，不证明同等质量提速。",
        "开放策划的科室组合和候选选择可变。质量见第 3 页，固定方案下的计算节省见第 4 页，重复试验和失败见第 6 页。"])

    page(2, "调用与上下文开销从哪里来",
         "按子任务 ID 匹配模型完成与工具回执。模型请求时长为各角色调用累计值，委派包含子任务，不能与子任务耗时相加。")
    agents = ["lead", "analyst", "topology", "layout", "reviewer"]
    cells = []
    for role in agents:
        a, b = [sum((Counter(r["roles"].get(role, {})) for r in group.values()), Counter())
                for group in (before, after)]
        cells.append([role.title(), f'{a["calls"]} → {b["calls"]}',
                      f'{a["input_tokens"]/1e4:.1f} → {b["input_tokens"]/1e4:.1f}', f'{b["output_tokens"]:,}',
                      f'{b["cache_tokens"]/1e4:.1f}' if b["cache_reported"] else "未返回",
                      f'{b["request_seconds"]:.1f}', f'{a["artifact_only"]} → {b["artifact_only"]}'])
    grid(130, ["角色", "调用次数", "输入 / 万", "输出 Token", "缓存 / 万", "请求 / 秒", "仅取原文"],
         [104, 106, 166, 113, 105, 106, 116], cells, 32, (1, 6))
    text(43, 359, "固定历史的独立诊断   /   单位 MiB", 14, navy, True)
    ctx = context(data)
    for i, (name, k) in enumerate((("工具定义", "definitions"), ("历史原文回执", "tool/read_artifact"),
                                   ("知识检索目录", "tool/search_professional_knowledge"))):
        bars(44+280*i, 391, name, ctx["before/"+k]/2**20, ctx["after/"+k]/2**20, "")
    note(478, f'相同历史下，请求总字节数减少 {reduction(ctx["before/request"], ctx["after/request"])}', [
        f'共 {ctx["snapshots"]} 个待决策快照，包含暂停、失败与恢复边界。该数与 978 次模型完成的统计对象不同。',
        "只比较请求适配前后的字节，历史项目以版本引用代替动态快照。云端 Token 按服务回执统计，缓存命中包含在输入内。",
        f'八题原文读取 {old["read_artifact"]} → {new["read_artifact"]} 次，同结果重复读取 {old["identical_reads"]} → {new["identical_reads"]} 次，读取失败 {old["invalid_reads"]} → {new["invalid_reads"]} 次。'])

    page(3, "交付质量逐案复核", "从每次交付引用的确切版本重新检查任务书、组织和选案，并重新执行完整的几何与流线审查。")
    cells = []
    for k, row in after.items():
        oldq, q = before[k]["quality"], row["quality"]
        if not measured(row):
            cells.append([k, "未交付", "—", "—", "—", "—", "—", "—"])
            continue
        def change(a, b):
            return f"{a} → {b}"
        doors = sum(n for t, n in q["opening_kinds"].items() if t != "window")
        cells.append([k, change(oldq["brief_rows"], q["brief_rows"]), change(oldq["rooms"], q["rooms"]),
                      f'{q["entries"]} / {doors}', change(oldq["routes"], q["coverage"]["all_tasks"]),
                      change(oldq["findings"]["staff_wait"], q["findings"]["staff_wait"]),
                      change(oldq["findings"]["clean_pairs"], q["findings"]["clean_pairs"]), "/".join(str(s["count"]) for s in row["studies"])])
    grid(128, ["案例", "任务书行数", "空间对象", "入口 / 门洞", "路径任务", "医护穿候诊", "污物接触洁流", "候选"],
         [62, 113, 113, 112, 113, 116, 117, 70], cells, 31, (4,))
    note(425, "如何理解差异", [
        "空间对象含厅廊，门洞排除窗口。路径含主服务台对照。候选按试排版本排列，改案或恢复使用独立版本。",
        "同题模型可自主选择不同假设，尤其是只给场地的 E 与纯文字的 I。功能变化、分组增减和逐角色路径见精简证据。",
        "完整报告哈希复核只证明程序可重算。净宽、人流密度、医疗工艺与法规适用性仍需另验。",
        "穿候诊按医护路径计，洁污接触按碰到洁流的污物路径计。空间或任务变化时，不据此声称原设计质量不变。"])

    replay = data["replay"]
    page(4, "固定方案下，单独测量专业工具",
         "八个原版平面，依次执行选案、发布验证、Layout 与 Lead 复测、Reviewer 建报及发布验证。以下均不含模型等待和初始试排。")
    a, b = replay["formal0"], replay["formal1"]
    cells = []
    for key in CASES:
        x, y = a[key]["seconds"], b[key]["seconds"]
        values = [replay[r][key]["seconds"] for r in ("formal1", "formal2", "formal3") if key in replay[r]]
        cells.append([key, f"{x:.2f}", f"{y:.2f}", reduction(x, y),
                      f"{median(values):.2f}  [{min(values):.2f}, {max(values):.2f}]" if len(values)>1 else "单次",
                      f'{a[key]["rooms"]} / {a[key]["routes"]}', "吻合"])
    grid(126, ["案例", "原版 / 秒", "优化 / 秒", "降幅", "复测中位数与范围 / 秒", "空间 / 路径", "报告哈希"],
         [65, 107, 111, 99, 201, 131, 102], cells, 29, (2, 6))
    x, y = (sum(v["seconds"] for v in g.values()) for g in (a, b))
    note(412, f"选案至审查从 {x:.1f} 秒降到 {y:.1f} 秒，累计减少 {reduction(x, y)}", [
        "不同阶段分别计算。仅复用相同可通行面与端点的路径，以及相同阶段、算法、版本与输入的成功测量。每次重新构建审查报告。",
        "另按原始功能、组织、种子和设计参数重新生成三候选。八题全部方案与比较表一致。启用批量预测后再验六题也一致。",
        "F 的四次冻结推理在同机依次启动耗时 17.93 秒，双进程 8.97 秒，单进程批量 4.80 秒。三种方式原始排序结果一致。",
        "此为独立测量。机器负载和预热状态影响绝对秒数。子任务、计算与模型调用存在包含关系，不把分项节省加到端到端时间上。"])

    page(5, "恢复历史时，保留全部版本和审查依据", "以 B 多轮库验证存储开销，再用真实模型执行初案、查询、改案、回选和复验。")
    db = data["database"]
    p, q = db["before"], db["after"]
    for i, (name, k) in enumerate((("数据库文件", "file"), ("检查点载荷", "checkpoints"), ("写入记录", "writes"))):
        x, y = ((r[k] if k == "file" else r[k]["bytes"])/2**20 for r in (p, q))
        bars(44+280*i, 141, name, x, y, "MiB")
    text(44, 227, "原库只读，压缩副本与旧格式回退副本逐行比对。历史版本正文 3.95 MiB，未删消息、回执、检查点或正式成果。", 10.7, muted)
    cells = []
    for k, name in zip(("design", *FOLLOW), ("首层初案", "只读指标", "局部改案", "前后比较", "恢复第一版", "重选第二版", "最终核对")):
        r = data["groups"]["pass2"]["B"] if k == "design" else data["follow"][k]
        stats = r["totals"]
        quality_row = r.get("quality", {})
        v = quality_row.get("versions", {}).get("floor_layout")
        issues = quality_row.get("findings")
        summary_text = f'{issues["staff_wait"]} / {issues["clean_pairs"]}' if issues else "只读"
        cells.append([name, f'{r["seconds"]:.1f}', stats["calls"], f'{stats["input_tokens"]/1e4:.1f}',
                      f"r{v}" if v else "未改图", summary_text, quality_row.get("coverage", {}).get("all_tasks", "—")])
    grid(243, ["任务", "秒", "模型调用", "输入 / 万", "平面版本", "穿候诊 / 洁污接触", "路径数"],
         [132, 87, 109, 114, 113, 159, 102], cells, 29, (4, 5))
    note(494, "短查询与多轮解释的耗时差异明显", [
        "单次指标查询 7.0 秒，两个历史比较问题分别为 23.7 秒、22.8 秒。恢复与重选均发布新版本，原始几何逐一匹配。",
        f'这七个操作后的实验库为 {data["multi_db"]["file"]/2**20:.2f} MiB，轮次与旧库不同。文件节省只用上方相同内容副本核算。'])

    page(6, "在线重复试验与进入下一阶段的条件",
         "下表为前三轮探索和两次固定版对照，后续复测另列。时间单位为秒，含原授权范围内的续办。失败消耗另标。")
    cells = []
    for k in FOCUS:
        runs = []
        good = []
        for g in ("candidate", "pass2", "verify", "release", "repeat"):
            trial = data["groups"][g][k]
            success = measured(trial)
            if success and g in ("release", "repeat"):
                good.append(trial["seconds"])
            runs.append(f'{trial["seconds"]:.1f}' + ("" if success else " 失败"))
        span = f"{median(good):.1f}  [{min(good):.1f}, {max(good):.1f}]" if good else "无完成样本"
        cells.append([k, *runs, span, f"{len(good)}/2"])
    grid(130, ["案例", "探索一", "探索二", "探索三", "固定版一", "固定版二", "固定版成功样本中位与范围", "完成"],
         [57, 96, 96, 96, 96, 96, 209, 70], cells, 35, (4, 5))
    note(329, "固定版每题独立重复两次，完整尝试保留在证据内", [
        "探索期提示、摘要与工具呈现有变化。中位数只取固定版成功运行。主表固定使用首次，不以重复成功样本替换失败。",
        "此前两轮原版复跑受到服务账户额度限制，保留 403 和中断记录。主要对照采用第一阶段正式八题，未用失败记录抬高基准。",
        "B、E、F、I 的差异包括原文翻页、知识检索、临街面宽不足及主动修订。工程改善仍需在固定版本复跑中确认稳定性。"])
    note(464, verdict, [
        "建议将固定版本多次同题复测、功能保留、流线覆盖、只读响应和专业负责人抽验设为集成前检查项。",
        "保存完整的可核验交付版本及未解决的风险。仅在明确授权后再启动 Rhino 产品工作。",
        "复现实验、失败记录和逐次请求数据见同目录 README.md 与 evidence.zip。"])
    page(7, "五个智能体如何交接、返工及恢复", "固定版以实际创建的子任务和返回的回执逐一配对。主表不含后续中断试验。每条链均从 Lead 发起，结束后由 Lead 验收。")
    team = data["coordination"]["designs"]
    names = dict(analyst="策划", topology="拓扑", layout="布局", reviewer="审查")
    cells = []
    for k in CASES:
        t = team[k]
        chain = t["chain"]
        labels = " → ".join(names[s["role"]] for s in chain)
        checked = sum(r["checked"] for r in chain)
        feedbacks = sum(bool(r["receipt"]["feedback"]) for r in chain)
        cells.append([k, labels, f'{t["receipts_matched"]}/{t["unique_children"]}', checked,
                      feedbacks, len(t["lead_measurements"]), t["repeated_geometry"]])
    grid(123, ["案例", "按实际启动顺序排列的专业委派", "回执 / 任务", "子任务验收", "反馈批次", "Lead 复测", "同几何复测"],
         [53, 326, 90, 90, 81, 86, 90], cells, 26, (2, 5))
    note(372, "主对照中，40 次实际委派均有返回，39 个子任务通过验收", [
        "A 根据后勤问题调整空间组织，F 针对已有报告进行局部改案。I 尝试修复后退回相同几何，仍须审查新版本。",
        "C 的 Analyst 遇到模型断流，Lead 两次委派入参无效，随后重新交办完成。只读比较未启动子任务，B 改案只重派布局与审查。",
        "未发现同角色、同指令、同范围和相同前序回执版本的逐字重复。改写指令、原地回退和无收益的复核仍有成本。"])
    note(477, "中断恢复分开验收数据完整性和业务交付", [
        "原版 I 遇到 HTTP 403 后，在同一线程使用优化版续办，保留原有消耗，用到第 30 / 125 步完成。没有换模型或追加步数。",
        "首次主动中断 B 后，任务书哈希一致，恢复时只读委派无法发布报告。第 85 步暂停，续办到第 104 步返回阻塞。",
        "已向 Lead 标明旧任务版本和只读权限。重新交办与第二次真实中断的结果、调用计数及未消除的风险见下一页。"])

    page(8, "八题复验与 Rhino 集成判断", "在后端提交 959ac05 上重新运行八个原始输入。与第 1 页独立报告，保留失败、追加步数、开放功能差异和实际耗时。")
    final = final_runs(data)
    cells = []
    for key, trial in final.items():
        q = trial["quality"]
        t = trial["totals"]
        result = "首轮完成" if measured(trial) and len(trial["stages"]) == 1 else (
            "续办完成" if measured(trial) else q["status"])
        cells.append([key, result, f'{trial["seconds"]:.1f}', t.get("calls", 0), f'{t.get("input_tokens", 0)/1e4:.1f}',
                      t.get("delegated", 0), t.get("read_artifact", 0), q.get("rooms", "—"),
                      q.get("coverage", {}).get("all_tasks", "—")])
    grid(122, ["案例", "实测结果", "用时 / 秒", "模型调用", "输入 / 万", "委派事件", "原文读取", "空间数", "路径数"],
         [62, 132, 98, 95, 96, 92, 90, 76, 75], cells, 26, (1, 2))
    extra = data["supplemental"]
    first = extra["process_recovery"]["new_work"]
    second = extra["process_retest"]
    last = second.get("extension", second)
    budget = second.get("extension", {}).get("budget", second["final_budget"])
    status = {"completed": "完成", "failed": "失败", "blocked": "阻塞", "limit_reached": "耗尽",
              "needs_input": "等待输入"}
    one = first["stages"][-1]["status"]
    two = last["status"]
    note(374, "中断与只读复问的复测结果", [
        f'原阻塞线程剩余 66 步，重新提交相同委托后使用 {first["budget"]["used"]} 步，结果为{status.get(one, one)}。该记录属于新委托。',
        f'新库再中断，原线程恢复到第 {budget["used"]} / {budget["limit"]} 步，结果为{status.get(two, two)}。任务书与中断前的内容逐字校验。',
        "修正前，同题复问曾连续 27 次提交缺证答案。最终 B、I 四次查询用时 6.85 至 8.80 秒，均无专业委派。"])
    note(480, verdict, [
        "八份报告可重算。C 审查员用完角色预算，D 要求修改复审，F 改案委派范围不符。交付完成不代表专业审查通过。",
        "本轮平均调用 51.1 次、输入 54.70 万、用时 175.14 秒。共享主机分组并发，D、F 均超过 240 秒。",
        "后续 C 题专项复测另见 README。进入正式集成前，先复验长耗时、无收益返工和连续中断后的交付能力。"])
    c.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("--verdict", default="暂缓进入第二阶段 Rhino 产品集成")
    args = parser.parse_args()
    report = collect(args.original)
    pdf(report, args.verdict)
    archive(report)
