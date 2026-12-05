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

REFERENCE_CLAUSES = [
    ("门诊", 21, "5.2.1", "医技用房邻近", "门诊部靠近医院交通入口，并考虑与医技、急诊的交通联系。", "layout_reference", "qualitative"),
    ("候诊", 22, "5.2.3 第2款", "单侧候诊", "利用走道候诊时，区分单侧和双侧布置核对走道净宽。", "layout_reference", "required"),
    ("诊室", 22, "5.2.3A 第4款", "一医一患一诊室", "门诊基本诊疗单元宜采用一医一患一诊室。", "layout_reference", "recommended"),
    ("药房", 21, "5.2.2A 第1款", "门诊药房", "门诊药房宜布置在门诊公共区域。", "layout_reference", "recommended"),
]
REVIEWED_CLAUSES = CLAUSES + REFERENCE_CLAUSES
TOPIC_TERMS = tuple(dict.fromkeys(row[0] for row in REVIEWED_CLAUSES)) + (
    "无障碍", "疏散", "防火", "感染控制", "通风", "给排水", "检查室", "治疗室", "卫生间", "分诊", "出入口", "走廊", "流线",
)
PROJECT_FIELDS = dict(hospital_type="医院类型", location="项目所在地", construction="新建或改扩建", floor="设计楼层")


def topics_in(text):
    text = text.replace("诊查室", "诊室").replace("诊疗室", "诊室").replace("取药", "药房")
    return [topic for topic in TOPIC_TERMS if topic in text]


def project_conditions(project):
    unknown = {"", "待确认", "待核对", "待补充", "未明确", "未定", "未知", "不详"}
    return {key: value.strip() for key in PROJECT_FIELDS
            if isinstance(value := project.get(key), str) and value.strip() not in unknown}


def applicability_gaps(conditions):
    missing = [name for key, name in PROJECT_FIELDS.items() if key not in conditions]
    gaps = ["适用性待核对：" + "、".join(missing)] if missing else []
    if conditions.get("hospital_type") not in (None, "综合医院"):
        gaps.append("该项目类型的适用依据尚待核对。当前资料为综合医院标准。")
    return gaps


def standards_caption(report):
    if report.get("status") == "not_requested":
        return "本轮未检索规范"
    if report.get("status") in ("missing_conditions", "conditions_checked"):
        return "缺少检索条件"
    if report.get("status") == "connection_failed":
        return "知识库连接失败"
    count = len(report.get("clauses") or [])
    return f"已核对 {count} 条原文" if count else "已检索，未找到可核对条文"


def site_review_items(report):
    topics = {"门诊", "儿科", "急诊", "出入口", "疏散", "无障碍"}
    rows = [row for row in report.get("clauses", []) if row.get("evidence_status") == "page_checked"
            and row.get("topic") in topics]
    rows.sort(key=lambda row: row.get("strength") != "required")
    return [dict(row, title=row["constraint"], required=row.get("strength") == "required") for row in rows[:5]]


def clause_record(row, title):
    topic, page, article, _, rule, kind, strength = row
    scope = {"门诊": "综合医院门诊部", "候诊": "综合医院门诊部利用走道布置的候诊区",
             "诊室": "综合医院门诊基本诊疗单元的诊室", "药房": "综合医院门诊公共区域的门诊药房"}
    clause = dict(id=f"{STANDARD}/{article}", standard=STANDARD, edition=EDITION, effective="2025-02-01",
                  edition_notice="https://wjw.fj.gov.cn/jggk/csxx/ghyxxc/gzdt/202412/t20241231_6600821.htm",
                  article=article, pdf_page=page, printed_page=page-8, file=title, pdf_sha256=ORIGINAL,
                  topic=topic, applies_to=scope.get(topic, f"综合医院的{topic}用房"), constraint=rule, kind=kind, strength=strength,
                  evidence_status="page_checked", review_status="awaiting_architect")
    if kind == "net_area_per_bed":
        clause["minimum_m2_per_bed"] = 30
    return clause


def evidence_matches(records, topics, *, full_catalogue=False):
    catalogue = REVIEWED_CLAUSES if full_catalogue else CLAUSES
    expected = [c for c in catalogue if c[0] in topics]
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


def report_matches(report, topics, project):
    if "project_conditions" not in report:
        return evidence_matches(report["clauses"], topics)
    conditions = project_conditions(project)
    covered = set(topics) & {row[0] for row in REVIEWED_CLAUSES}
    checked = set(report.get("topics") or [])
    return (report.get("status") == "page_checked" and not applicability_gaps(conditions)
            and report["project_conditions"] == conditions and covered <= checked
            and evidence_matches(report["clauses"], checked, full_catalogue=True))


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
