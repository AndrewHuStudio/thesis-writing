"""Search the architect's standards folder and check matching clauses against the original PDF."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from integrations.ai import NoRedirect
from domain.inputs import DesignError


from domain.standard_evidence import (LIBRARY_SOURCE, ORIGINAL, REVIEWED_CLAUSES,
                                      applicability_gaps, clause_record, project_conditions, site_review_items)


class KnowledgeBaseError(DesignError):
    def __init__(self, stage, detail):
        super().__init__(detail)
        self.stage = stage


def ima_api(operation, body):
    script = Path(os.environ.get("IMA_API_SCRIPT", Path.home() / ".agents/skills/ima-skill/ima_api.cjs"))
    try:
        result = subprocess.run(["node", str(script), "openapi/wiki/v1/" + operation, json.dumps(body)],
                                capture_output=True, encoding="utf-8", timeout=45, check=True)
        data = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise KnowledgeBaseError(operation, "项目自建知识库连接失败，请检查本机接入配置和网络。") from None
    if not isinstance(data, dict):
        raise KnowledgeBaseError(operation, "项目自建知识库响应格式无效。")
    if data.get("code") != 0:
        code = data.get("code")
        detail = f"（错误码 {code}）" if type(code) is int else ""
        raise KnowledgeBaseError(operation, f"项目自建知识库请求失败{detail}，请检查访问权限。")
    if not isinstance(payload := data.get("data"), dict):
        raise KnowledgeBaseError(operation, "项目自建知识库响应缺少结果。")
    return payload


def pages(operation, key, **params):
    cursor = ""
    seen = set()
    while cursor not in seen:
        seen.add(cursor)
        result = ima_api(operation, dict(params, cursor=cursor))
        items = result.get(key, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise KnowledgeBaseError(operation, "项目自建知识库返回的条目格式无效。")
        yield from items
        if result.get("is_end") is True or not result.get("next_cursor"):
            return
        cursor = result["next_cursor"]
    raise KnowledgeBaseError(operation, "项目自建知识库重复返回同一页，检索结果尚不完整。")



def locate_standard(topics):
    base = [r for r in pages("search_knowledge_base", "info_list", query="医院建筑设计", limit=20)
            if r.get("kb_name") == "医院建筑设计" and r.get("base_type") == "个人知识库"]
    if len(base) != 1:
        raise KnowledgeBaseError("search_knowledge_base", "未能唯一定位项目自建知识库「医院建筑设计」。")
    kb = dict(knowledge_base_id=base[0]["kb_id"])
    folders = [r for r in pages("get_knowledge_list", "knowledge_list", **kb, limit=50)
               if r.get("title") == "医院设计规范" and r.get("media_type") == 99]
    if len(folders) != 1:
        raise KnowledgeBaseError("get_knowledge_list", "未唯一定位「医院设计规范」文件夹。")
    files = {r["media_id"]: r for r in pages("get_knowledge_list", "knowledge_list", **kb,
                                             folder_id=folders[0]["media_id"], limit=50)}
    matches = {}
    for query in dict.fromkeys(["综合医院建筑设计", "51039", *topics]):
        for hit in pages("search_knowledge", "info_list", query=query, **kb):
            key = hit.get("media_id")
            if key in files and "51039" in files[key]["title"] and files[key]["title"].lower().endswith(".pdf"):
                matches[key] = files[key]
    if not matches:
        raise DesignError("文件夹内缺少匹配的综合医院建筑设计标准原件。")
    if len(matches) != 1:
        raise DesignError("命中多个版本，需核对实施日期和修订覆盖关系。")
    return next(iter(matches.values()))


def original_pdf(item):
    folder = Path(os.environ.get("LOCALAPPDATA", Path.home()/".cache")) / "OutpatientRhino/standards"
    folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(item["media_id"].encode()).hexdigest()
    path = folder / (key + ".pdf")
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == ORIGINAL:
        return path
    info = ima_api("get_media_info", dict(media_id=item["media_id"])).get("url_info") or {}
    url = urlsplit(info.get("url", ""))
    if url.scheme != "https" or not (url.hostname or "").endswith(".myqcloud.com"):
        raise DesignError("项目自建知识库中的规范原件无法读取，请检查 PDF 的访问权限。")
    with build_opener(NoRedirect()).open(Request(url.geturl(), headers=info.get("headers") or {}), timeout=60) as response:
        blob = response.read(112 * 1024 * 1024 + 1)
    if not blob.startswith(b"%PDF") or len(blob) > 112 * 1024 * 1024:
        raise DesignError("原件不是可读取的 PDF，或超过缓存大小。")
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(blob)
    Path(tmp.name).replace(path)
    return path


def read_pages(path, selected):
    import pymupdf
    from rapidocr_onnxruntime import RapidOCR
    engine = None
    result = {}
    with pymupdf.open(path) as pdf:
        for page_no in sorted({row[1] for row in selected}):
            page = pdf[page_no - 1]
            text = page.get_text().strip()
            if not text:
                cache = path.with_suffix(f".{ORIGINAL[:12]}.p{page_no}.txt")
                if cache.exists():
                    text = cache.read_text(encoding="utf-8")
                else:
                    if engine is None:
                        engine = RapidOCR(intra_op_num_threads=3, inter_op_num_threads=2)
                    img = page.get_pixmap(matrix=pymupdf.Matrix(2.6, 2.6))
                    rows, _ = engine(img.tobytes("png"))
                    text = "\n".join(row[1] for row in rows or [])
                    if text:
                        with tempfile.NamedTemporaryFile(dir=cache.parent, mode="w", encoding="utf-8", delete=False) as f:
                            f.write(text)
                        Path(f.name).replace(cache)
            result[page_no] = "".join(text.split())
    return result


def retrieve_standards(project_context, topics):
    topics = list(dict.fromkeys(term.strip() for term in topics if isinstance(term, str) and term.strip()))
    conditions = project_conditions(project_context)
    gaps = applicability_gaps(conditions)
    report = dict(source=LIBRARY_SOURCE, topics=topics, clauses=[], gaps=gaps, project_conditions=conditions,
                  applicability="pending" if gaps else "awaiting_architect",
                  status="missing_conditions", search_attempted=False)
    if not topics:
        gaps.append("请指定要检索的空间或问题，例如候诊、诊室或药房。")
        return report
    selected = [row for row in REVIEWED_CLAUSES if row[0] in topics]
    stage = "knowledge_search"
    try:
        report.update(status="searched_no_evidence", search_attempted=True)
        item = locate_standard(topics)
        stage = "pdf_access"
        path = original_pdf(item)
        if hashlib.sha256(path.read_bytes()).hexdigest() != ORIGINAL:
            raise DesignError("原件或修订版本发生变化，须重新核对页码、实施日期与修订内容。")
        report["cached_file"] = path.name
        unmapped = [topic for topic in topics if not any(row[0] == topic for row in selected)]
        if unmapped:
            gaps.append("未定位可核对原文的专题：" + "、".join(unmapped))
        if not selected:
            return report
        stage = "pdf_read"
        text = read_pages(path, selected)
        for row in selected:
            _, page, article, anchor, *_ = row
            if anchor not in text[page]:
                report["gaps"].append(f"{article} PDF 第{page}页未定位原文，需复核。")
                continue
            report["clauses"].append(clause_record(row, item["title"]))
            report["status"] = "page_checked"
    except KnowledgeBaseError as exc:
        report.update(status="connection_failed", failure_stage=exc.stage)
        gaps.append(str(exc))
    except (ValueError, OSError, RuntimeError, ImportError, KeyError, IndexError) as exc:
        # HTTP exceptions can contain signed URLs. Only our own safe diagnostics leave this module.
        report["failure_stage"] = stage
        gaps.append(str(exc) if isinstance(exc, DesignError) else "无法读取或识别项目自建知识库中的规范原页，请重试。")
    report["site_review_items"] = site_review_items(report)
    return report
