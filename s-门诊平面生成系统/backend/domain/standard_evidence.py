STANDARD = "GB 51039-2014"
LIBRARY_SOURCE = "项目自建知识库 / 医院建筑设计 / 医院设计规范"
EDITION = "2024年局部修订"
ORIGINAL = "f7b2ca55623d8054960e8d2726d0035daa0e3ae0a8c13d819e06681cb866cdc6"
# PDF page numbers in the visually checked revision section of this specific combined edition.
# OCR locates the passage. The text of deleted/boxed fragments must not be inferred by OCR.
CLAUSES = [
    ("儿科", 24, "5.2.6 第1款", "自成一区", "儿科门诊应自成一区，可设单独出入口。", "zoning", "required"),
    ("急诊", 26, "5.3.1 第1款", "应单独设置", "急诊应自成一区并单独设置出入口。", "dedicated_access", "required"),
    ("急诊", 27, "5.3.1 第3款", "便捷的联系", "急诊与门诊、医技、手术部应有便捷联系。", "route_review", "qualitative"),
    ("抢救", 27, "5.3.4 第1款", "每床", "抢救用房每床面积不应小于 30 m²。", "net_area_per_bed", "required"),
]


def clause_record(row, title):
    topic, page, article, _, rule, kind, strength = row
    clause = dict(id=f"{STANDARD}/{article}", standard=STANDARD, edition=EDITION, effective="2025-02-01",
                  edition_notice="https://wjw.fj.gov.cn/jggk/csxx/ghyxxc/gzdt/202412/t20241231_6600821.htm",
                  article=article, pdf_page=page, printed_page=page-8, file=title, pdf_sha256=ORIGINAL,
                  topic=topic, applies_to=f"综合医院的{topic}用房", constraint=rule, kind=kind, strength=strength,
                  evidence_status="page_checked", review_status="awaiting_architect")
    if kind == "net_area_per_bed":
        clause["minimum_m2_per_bed"] = 30
    return clause


def evidence_matches(records, topics):
    expected = [c for c in CLAUSES if c[0] in topics]
    by_id = {r["id"]: r for r in records}
    if not expected or len(records) != len(expected):
        return False
    for row in expected:
        saved = by_id.get(f"{STANDARD}/{row[2]}", {})
        if not saved.get("file"):
            return False
        original = clause_record(row, saved["file"])
        if any(saved.get(k) != v for k, v in original.items() if k != "review_status"):
            return False
    return True


def display_gap(message):
    # Older drafts retain their original retrieval report and approval fingerprint.
    if message.startswith("ima ") and "调用失败" in message:
        return "项目自建知识库连接失败，请检查本机接入配置和网络。"
    if message.startswith("ima ") and " 返回 " in message:
        return "项目自建知识库请求失败，请检查访问权限。"
    return (message.replace("读取 ima 原件", "读取项目自建知识库原件")
            .replace("ima 原件", "项目自建知识库原件")
            .replace("ima 分页游标重复", "项目自建知识库重复返回同一页")
            .replace("未唯一定位个人库", "未能唯一定位项目自建知识库"))
