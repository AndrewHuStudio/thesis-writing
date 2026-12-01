"""Retrieve a small, page-checked set of layout clauses from the architect's IMA folder."""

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


from domain.standard_evidence import CLAUSES, LIBRARY_SOURCE, ORIGINAL, clause_record


def ima_api(operation, body):
    script = Path(os.environ.get("IMA_API_SCRIPT", Path.home() / ".agents/skills/ima-skill/ima_api.cjs"))
    result = subprocess.run(["node", str(script), "openapi/wiki/v1/" + operation, json.dumps(body)],
                            capture_output=True, encoding="utf-8", timeout=45)
    if result.returncode:
        raise DesignError("项目自建知识库连接失败，请检查本机接入配置和网络。")
    data = json.loads(result.stdout)
    if data.get("code") != 0:
        raise DesignError(f"项目自建知识库请求失败（错误码 {data.get('code')}），请检查访问权限。")
    return data["data"]


def pages(operation, key, **params):
    cursor = ""
    seen = set()
    while cursor not in seen:
        seen.add(cursor)
        result = ima_api(operation, dict(params, cursor=cursor))
        yield from result.get(key, [])
        if result.get("is_end") is True or not result.get("next_cursor"):
            return
        cursor = result["next_cursor"]
    raise DesignError("项目自建知识库重复返回同一页，检索结果尚不完整。")



def locate_standard(topics):
    base = [r for r in pages("search_knowledge_base", "info_list", query="医院建筑设计", limit=20)
            if r.get("kb_name") == "医院建筑设计" and r.get("base_type") == "个人知识库"]
    if len(base) != 1:
        raise DesignError("未能唯一定位项目自建知识库「医院建筑设计」。")
    kb = dict(knowledge_base_id=base[0]["kb_id"])
    folders = [r for r in pages("get_knowledge_list", "knowledge_list", **kb, limit=50)
               if r.get("title") == "医院设计规范" and r.get("media_type") == 99]
    if len(folders) != 1:
        raise DesignError("未唯一定位「医院设计规范」文件夹。")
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
    report = dict(source=LIBRARY_SOURCE, topics=list(topics), clauses=[], gaps=[])
    fields = ("hospital_type", "location", "construction", "floor")
    missing = [k for k in fields if not project_context.get(k)]
    if missing:
        names = dict(hospital_type="医院类型", location="项目所在地", construction="新建或改扩建", floor="设计楼层")
        report["gaps"].append("核对标准适用条件：" + "、".join(names[key] for key in missing))
    if project_context.get("hospital_type") not in (None, "", "综合医院"):
        report["gaps"].append("现有已定位条文覆盖综合医院，该项目类型的适用依据尚待核对。")
    if report["gaps"]:
        return report
    selected = [row for row in CLAUSES if row[0] in topics]
    if not selected:
        report["gaps"].append("本版尚无对应专题的已定位条文。")
        return report
    try:
        item = locate_standard(topics)
        path = original_pdf(item)
        if hashlib.sha256(path.read_bytes()).hexdigest() != ORIGINAL:
            raise DesignError("原件或修订版本发生变化，须重新核对页码、实施日期与修订内容。")
        report["cached_file"] = path.name
        text = read_pages(path, selected)
        for row in selected:
            _, page, article, anchor, *_ = row
            if anchor not in text[page]:
                report["gaps"].append(f"{article} PDF 第{page}页未定位原文，需复核。")
                continue
            report["clauses"].append(clause_record(row, item["title"]))
    except (ValueError, OSError, RuntimeError, ImportError, subprocess.SubprocessError, KeyError, IndexError) as exc:
        # HTTP exceptions can contain signed URLs. Only our own safe diagnostics leave this module.
        report["gaps"].append(str(exc) if isinstance(exc, DesignError) else "无法读取或识别项目自建知识库中的规范原页，请重试。")
    return report
