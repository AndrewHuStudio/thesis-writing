"""Assess checked project pages against the current design question and measured site."""
import re

from domain.inputs import DesignError
from domain.floor_draft import fingerprint
from integrations.ai import ask_json

FIT = """你是医院建筑师。对 candidates 每项按已核对的网页摘录评价，不补造图纸、规模或事实。
结合实际功能定位、首层规模、退线形状、空间组织、资料完整性和用户意见。全院床位和总建面不能换算首层面积。
返回 JSON {"reviews":[{"id":"原编号","grade":"直接参考|局部借鉴|不宜采用","quote":"highlight 或 scale_evidence 原文片段",
"reason":"为何匹配或不足","use":"可迁移的具体做法或无","limit":"尺度或资料局限","decision":"影响本项目哪项判断或排除什么"}]}。
use 直接说明当前项目能从该案例借鉴的最重要做法，只写一句，尽量在 60 字以内。
没有可迁移的组织证据时不宜采用；若高度重复，只保留最贴切的一例。直接参考须有相近首层尺度与功能证据。"""
GRADES = ("直接参考", "局部借鉴", "不宜采用")
FLOOR_SIZE = re.compile(r"(?:首层|一层|底层)(?:建筑)?(?:面积|建面)\s*(?:约为|约|为)?\s*([\d,]+(?:\.\d+)?)\s*(?:㎡|平方米|m²|m2)", re.I)


def assess(config, project, question, rows, *, failures=None):
    if not rows:
        return [], []
    inputs = [{k: row[k] for k in ("id", "name", "highlight", "scale_evidence") if k in row} for row in rows]
    data = ask_json(config, FIT, dict(project=project, question=question, candidates=inputs), structured_brief=True)
    reviews = data.get("reviews")
    if not isinstance(reviews, list):
        raise DesignError("案例评价未返回逐项结果；保留网页资料供重试。")
    by_id = {}
    for item in reviews:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_id.setdefault(item["id"], []).append(item)
    kept, rejected = [], []
    for row in rows:
        matches = by_id.get(row["id"], [])
        item = matches[0] if len(matches) == 1 else {}
        evidence = " ".join(row.get(k, "") for k in ("highlight", "scale_evidence"))
        fields = [k for k in ("quote", "reason", "use", "limit", "decision")
                  if not isinstance(item.get(k), str) or not item[k].strip()]
        if item.get("grade") not in GRADES:
            fields.append("grade")
        if "quote" not in fields and item["quote"] not in evidence:
            fields.append("quote")
        if fields:
            if failures is not None:
                fields = fields if len(matches) == 1 else ["id"]
                names = dict(id="原编号缺失或重复", grade="评价等级", quote="原页引文", reason="适用理由",
                             use="可借鉴做法", limit="资料局限", decision="设计判断")
                failures.append(dict(id=row["id"], url=row["url"], name=row["name"], fields=fields,
                                     reason="、".join(names[k] for k in fields) + "未通过校验"))
            continue
        fit = {key: item[key][:600] for key in ("grade", "quote", "reason", "use", "limit", "decision")}
        match = FLOOR_SIZE.search(evidence)
        cap = (project.get("site") or {}).get("buildable_area_m2")
        if fit["grade"] == GRADES[0] and (not match or cap and float(match[1].replace(",", "")) > cap):
            fit.update(grade=GRADES[1], limit="网页缺少可在本项目退线内核对的首层面积。" + fit["limit"])
        entry = dict(row, applicability=fit)
        (rejected if fit["grade"] == GRADES[2] else kept).append(entry)
    kept.sort(key=lambda row: GRADES.index(row["applicability"]["grade"]))
    return kept[:5], rejected


def raw_pages(report):
    report = report or {}
    return [r for r in (report.get("pages") or report.get("options") or [])
            if r.get("source") == "project_page" and r.get("url") and r.get("highlight")]


def case_receipt(report):
    pages = len(report.get("pages") or [])
    options = len(report.get("options") or [])
    status = report.get("status")
    if status == "not_requested":
        return "本轮未检索案例"
    if pages:
        summary = f"已核对 {pages} 个项目页"
        if failures := report.get("evaluation_failures"):
            return f"{summary}，筛出 {options} 个可参考案例，{len(failures)} 个评价未通过"
        if status == "pending":
            return summary + "，待评价"
        return summary + (f"，筛出 {options} 个可参考案例" if options else "，评价后无适用案例")
    if options:
        return f"已返回 {options} 个参考案例"
    if status == "search_failed":
        return "案例检索失败" + ("：" + report["gaps"][0] if report.get("gaps") else "")
    return next(iter(report.get("gaps") or []), "未检索到项目页") if not status else "未检索到项目页"


def assessed_report(config, project, message, pages, gaps, previous=None):
    assessment_version = fingerprint([project, message])
    unique = {r["url"]: {k: v for k, v in r.items() if k != "applicability"} for r in pages}
    rows = [dict(r, id=f"case-{i}", evidence_id=fingerprint(r["url"])) for i, r in enumerate(unique.values(), 1)][:16]
    previous = previous if previous and previous.get("assessment_version") == assessment_version else {}
    approved = {row["url"]: row["applicability"] for key in ("options", "rejected")
                for row in previous.get(key, []) if row.get("url") and row.get("applicability")}
    failures = []
    kept, rejected = assess(config, project, message, [row for row in rows if row["url"] not in approved],
                            failures=failures)
    for row in rows:
        if fit := approved.get(row["url"]):
            (rejected if fit["grade"] == GRADES[2] else kept).append(dict(row, applicability=fit))
    kept.sort(key=lambda row: GRADES.index(row["applicability"]["grade"]))
    return dict(status="offered", assessment_version=assessment_version, options=kept[:5], selected=[], rejected=rejected, pages=rows,
                evaluation_failures=failures,
                gaps=list(gaps) + [f"《{f['name']}》{f['reason']}，已保留原页。" for f in failures]
                + ([] if kept or failures else ["现有项目页不足以支持本次设计判断。"]))
