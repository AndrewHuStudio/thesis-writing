"""Render the Markdown report from frozen inputs and scored API responses."""

from collections import Counter
from pathlib import Path
from urllib.parse import quote

from run import HERE, MODELS, WORK
from score import read

OUT = HERE.parents[3] / "docs/knowledge/VLM模型选型测试报告.md"
ARTIFACTS = "../../z-MediPlanAgent/workspace/acceptance/vlm-model-selection"
LABELS = dict(zip(MODELS, ("Gemini 3.8 Flash", "Gemini 4 Carbon", "Qwen4-Max")))
METRICS = {"n": "数值", "s": "空间语义", "t": "表格", "u": "证据边界", "structure": "结构"}


def link(label, path, base=ARTIFACTS):
    return f"[{label}]({base}/{quote(path, safe='/.-_')})"


def value(number, decimals=2):
    return f"{number:,.{decimals}f}" if number is not None else "—"


def score_table(data):
    lines = [
        "## 评分与排名", "",
        "| 模型 | 数值 /25 | 空间语义 /25 | 表格 /15 | 证据边界 /15 | 结构 /10 | 估算成本 /5 | 速度 /5 | 质量与速度 /95 | 综合 /100 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    ranking = []
    for model, item in data["summary"].items():
        parts = [item["quality"][kind] * data["weights"][kind] for kind in METRICS]
        cost, speed, total = (item["weighted_cost_out_of_5"], item["weighted_speed_out_of_5"],
                              item["total_out_of_100"])
        subtotal = item["weighted_quality_out_of_90"] + speed
        ranking.append((subtotal if total is None else total, model))
        lines.append("| " + " | ".join([LABELS[model], *(value(x) for x in parts + [cost, speed, subtotal, total])]) + " |")
    ranking.sort(reverse=True)
    has_cost = all(item["total_out_of_100"] is not None for item in data["summary"].values())
    label = "综合排序" if has_cost else "按已计分项暂排"
    lines.extend(["", label + "为 " + "、".join(f"{i}. {LABELS[m]}" for i, (_, m) in enumerate(ranking, 1)) + "。", ""])
    if not has_cost:
        gap = ranking[0][0] - ranking[1][0]
        lines.extend([f"前两名差 {gap:.2f} 分。"
                      + ("超过成本项 5 分。" if gap > 5 else "完整成本项可能改变前两名顺序。"), ""])
    return lines


def metrics_table(data):
    lines = [
        "## 调用耗时、Token 和成本", "",
        "| 模型 | 有回答 | 尝试 / 失败 | 严格 JSON / 可恢复对象 | 成功中位数 / P90 秒 | 尝试累计秒 | 输入 / 输出 Token | 用量回执 | 公开价估算 USD |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model, r in data["summary"].items():
        lines.append(f"| {LABELS[model]} | {r['successful_samples']} | {r['http_attempts']} / {r['failed_attempts']} "
                     f"| {r['strict_json']} / {r['recoverable_objects']} "
                     f"| {value(r['successful_median_s'])} / {value(r['successful_p90_s'])} "
                     f"| {value(r['attempt_total_s'])} | {value(r['input_tokens'], 0)} / {value(r['output_tokens'], 0)} "
                     f"| {r['reported_token_attempts']} / {r['http_attempts']} "
                     f"| {value(r['reported_usage_est_usd'], 4)} |")
    lines.extend(["", "| 模型 | 输入 | 输出 | 缓存读取 |", "| --- | ---: | ---: | ---: |"])
    for model, r in data["public_usd_per_million"].items():
        lines.append(f"| {LABELS[model]} | {r['input']:g} | {r['output']:g} | {r['cached']:g} |")
    lines.extend([
        "",
        "单价单位为 USD／百万 Token，按 APIYI 公示 Default 分组倍率。估算只计有用量的正式请求，"
        "缺少缓存数据时按未命中估算。账户的逐笔账单需日志读取令牌，本轮环境只提供模型调用凭据，"
        "实际扣费和无回执请求的费用未知。"
        "探针单列。P90 采用最近秩，尝试耗时包含重试的 HTTP 时间，不含排队及退避等待。"
        + link("定价快照", "pricing.json") + " · "
        "[APIYI 账单读取说明](https://docs.apiyi.com/api-capabilities/log-query)", "",
    ])
    for model in MODELS:
        rows = [r for r in data["rows"] if r["model"] == model]
        errors = Counter(
            f"HTTP {a['status']}" if a["status"] not in (None, 200) else (a["failure"] or "未知")
            for row in rows for a in row["attempts"] if not a["ok"]
        )
        ids = "、".join(row["id"] for row in rows if not row["response_available"])
        identities = sorted({a["response_model"] for row in rows for a in row["attempts"] if a["response_model"]})
        error_types = "、".join(f"{k} ×{v}" for k, v in sorted(errors.items()))
        lines.append(f"- **{LABELS[model]}**。失败类型 {error_types or '无'}。"
                     f"缺回答样本 {ids or '无'}。回执模型字段 {'、'.join(identities) or '未知'}。")
    paired = data["paired_success_sample_ids"]
    if paired:
        lines.extend(["", f"三模型均有回答和完整用量回执的配对样本共 {len(paired)} 个（{'、'.join(paired)}）。"
                      "下表只比较这些样本成功回执的用量，超时及重试的费用未计入这一配对比较。", "",
                      "| 模型 | 配对估算 USD | 成功中位秒 |", "| --- | ---: | ---: |"])
        for model, r in data["paired_success"].items():
            lines.append(f"| {LABELS[model]} | {value(r['success_only_est_usd'], 4)} | {value(r['median_s'])} |")
    return lines + [""]


def sample_details(data, samples):
    lines = ["## 原图、局部与三模型输出", "",
             "每项嵌入实际发送的局部截图，并链接同分辨率原页。模型链接内有回答和尝试元数据。", ""]
    rows = {(r["id"], r["model"]): r for r in data["rows"]}
    for sample in samples:
        ID = sample["id"]
        pages = "、".join(str(e["pdf_page"]) for e in sample["evidence"])
        source = sample["source_pdf"]
        lines.extend([
            f"### {ID} {sample['name']}", "",
            f"{sample['category']}。PDF 第 {pages} 页。"
            + link(Path(source).stem, source, "../documents") + " · "
            + " · ".join(link(f"第 {e['pdf_page']} 页全图", e["original"]) for e in sample["evidence"]), "",
        ])
        for asset in sample["images"]:
            if "-detail" in asset["file"]:
                lines.extend(["!" + link(f"{ID} {sample['name']}局部", asset["file"]), ""])
        lines.extend(["| 模型 | 回执 | 核查点命中 |", "| --- | --- | --- |"])
        for model in MODELS:
            row = rows[ID, model]
            checks = " · ".join(f"{METRICS[k]} {sum(c['pass'] for c in entries)}/{len(entries)}"
                                for k, entries in row["checks"].items())
            model_link = link(LABELS[model], f"raw/{ID}/{model}/result.json")
            status = "严格 JSON" if row["strict_json"] else "收到文本" if row["response_available"] else "无回答"
            lines.append(f"| {model_link} | {status} | {checks} |")
        lines.append("")
    return lines


def main():
    data = read(WORK / "evaluation.json")
    if not data["complete"]:
        raise RuntimeError("Formal requests are still running")
    samples = read(WORK / "samples.json")
    protocol = read(WORK / "protocol.json")
    audit = read(WORK / "pdf-audit.json")
    findings = (HERE / "findings.md").read_text("utf-8").strip()
    lines = [
        "# MediPlan VLM 模型选型测试报告", "", findings, "",
        "## 实验环境与一致性", "",
        f"- APIYI {protocol['host']} OpenAI Chat Completions。模型 ID 为 "
        + "、".join(MODELS) + "。环境为 Windows 和 Python 3.12，2026 年 12 月 6 日起运行。",
        "- 六并发，按样本轮换模型提交顺序。非流式、请求推理档 medium、max_tokens 16384。"
        "不同供应商的推理强度实现可能不同。连线超时 20 秒、读取超时 120 秒。指定的瞬时错误最多重试一次。",
        f"- 共 {len(samples)} 个样本、{len(samples) * len(MODELS)} 个正式样本与模型组合。"
        f"{len(audit)} 张高清原页均已按相同 DPI 从原 PDF 复渲染并核对像素一致。"
        "图纸组发送全页与局部，表格组发送目标区域和适用续页。关联正文取自已有解析，结构化答案留在评测端。",
        "- 同一样本三个模型的输入哈希一致。图纸和表格提示词从 Markdown 动态加载。"
        f"图纸哈希 {protocol['prompts']['drawing']}，表格哈希 {protocol['prompts']['table']}。"
        + link("实验协议", "protocol.json") + " · "
        + link("建筑图纸提示词", "vlm_drawing.md", "../../prompts/knowledge") + " · "
        + link("表格提示词", "vlm_table.md", "../../prompts/knowledge"),
        "- 当前账户能列出三款指定模型。三者均从无文字提示的 PNG 读出字符序列 Z7K4Q，"
        "其中 Carbon 插入换行。"
        + link("账户模型列表", "model-list.json") + " · "
        + " · ".join(link(LABELS[m], f"raw/probe/{m}/result.json") for m in MODELS),
        "",
        "## 评分口径", "",
        "- 由原 PDF 和图面事实建立核查点，按数值、空间语义、表格行列、证据边界分别求适用样本等权平均。"
        "无回答按该样本未命中计。证据边界专项抽查来源归属、缺失值和不确定性表达，只有核查点覆盖的陈述参与计分。",
        "- 文字核查采用宽窄字符与排版归一化，人工纠正具有原始回答证据的匹配误判。"
        "表格核查检查同一行的数量、规格、单位与对应关系，覆盖预先登记的代表行。",
        "- 结构分由原始严格 JSON（45%）、约定字段覆盖（45%）、非空语义总结（10%）构成。"
        "内容评价允许从围栏和包含控制字符的 JSON 文本恢复字段，严格 JSON 项依据原始输出。",
        "- 速度分取最快模型的尝试累计耗时除以该模型同值，再乘 5。"
        "成本分使用三款均成功且有完整用量的配对样本，以最低估算费用除以各模型同一组样本费用再乘 5。"
        "配对样本的费用用于评分，全批次的实际扣费未知。",
        "- " + link("参考答案", "reference.md", "../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark") + " · "
        + link("核查点", "checks.json", "../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark") + " · "
        + link("人工复核记录", "review.json", "../../z-MediPlanAgent/knowledge/evaluation/vlm_benchmark") + " · "
        + link("逐样本计分", "evaluation.json") + " · " + link("原 PDF 核对", "pdf-audit.json"),
        "",
    ]
    lines.extend(score_table(data) + metrics_table(data) + sample_details(data, samples))
    lines.extend([
        "## 复现与留档", "",
        "从仓库根目录运行。依赖为 requests、python-dotenv、Pillow、PyMuPDF。"
        "重新评分与生成报告可离线执行。已记录结果会跳过，开始独立复测前应保留现有工作目录。"
        "原始 HTTP 正文保留在每个样本和模型下的 attempt-N.body，超时仅留存尝试元数据。",
        "", chr(96) * 3 + "powershell",
        *["python -X utf8 z-MediPlanAgent/knowledge/evaluation/vlm_benchmark/" + command
          for command in ["prepare.py", "prepare.py --verify-pdf", "run.py --probe",
                          "run.py --workers 6", "score.py", "report.py"]],
        chr(96) * 3, "",
        link("原始响应目录", "raw") + " · " + link("样本、完整上下文与输入图像哈希", "samples.json"),
        "",
    ])
    OUT.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
