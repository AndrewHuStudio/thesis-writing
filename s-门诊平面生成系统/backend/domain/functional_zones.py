"""Functional zoning of floor schedules, independent of department and model vocabulary."""

import re

from domain.quantities import NUM, number

ZONES = ("公共服务区", "门诊诊察区", "检查检验区", "治疗处置区", "药事服务区", "医辅后勤区", "公共交通区")
UNASSIGNED = "归属待核对"

# Used for imported schedules without an agent assignment. Ambiguous uses stay open.
IMPORT_TERMS = (
    ("医辅后勤区", ("员工卫生间", "医护", "护士站", "工作室", "值班", "设备", "物品", "物资", "污物", "保洁", "污洗", "废物", "更衣", "耗材", "周转库房")),
    ("公共服务区", ("卫生间", "母婴", "候诊", "候检", "候药", "等候", "挂号", "收费", "服务", "登记", "分诊", "导医", "门厅", "接待")),
    ("药事服务区", ("药房", "药品", "调剂", "发药", "取药")),
    ("治疗处置区", ("治疗", "处置", "抢救", "留观", "观察", "注射", "雾化", "换药", "清创")),
    ("检查检验区", ("采血", "检验", "标本", "检查", "心电", "阅片", "超声")),
    ("门诊诊察区", ("诊室", "诊察", "会诊")),
    ("公共交通区", ("走廊", "医疗街", "电梯厅", "楼梯", "前室")),
)


def imported_zone(row):
    if row.get("functional_zone") in ZONES:
        return row["functional_zone"]
    name = row.get("name") or ""
    return next((zone for zone, words in IMPORT_TERMS if any(word in name for word in words)), UNASSIGNED)


def circulation_zone(node):
    kind = node.get("kind")
    if kind in ("service_corridor", "staff_corridor"):
        return "医辅后勤区"
    if kind in ("entry", "site_entry", "public_corridor", "corridor", "stretcher_corridor", "stairs", "elevator"):
        return "公共交通区"
    return None


def documented_count(name, count, data):
    """A named brief requirement alone supplies no room count."""
    texts = [data.get("message", ""), *data.get("previous_user_requests", {}).values(),
             data.get("materials", {}).get("brief", "")]
    clauses = [part for text in texts if isinstance(text, str)
               for part in re.split(r"[。；;\n]", text) if name in part]
    if not clauses or count is None:
        return count
    room = re.escape(name)
    quantity = rf"({NUM})\s*(?:间|处|个)"
    for clause in clauses:
        if re.search(rf"{room}\s*[，,：:]?\s*(?:数量|间数)?\s*(?:待定|待确认|未定|未明确)", clause):
            return None
    for clause in reversed(clauses):
        match = re.search(rf"{quantity}\s*(?:独立的?|专用的?)?{room}", clause)
        if not match:
            match = re.search(rf"{room}\s*[（(：:,，]?\s*(?:共|设|设置|数量为|数量|各)?\s*{quantity}", clause)
        if match:
            return count if number(match[1]) == count else None
    brief = data.get("materials", {}).get("brief", "")
    named_requirement = any(re.search(rf"(?:设立|设置|新增|增加|加入|增设|需要|配备|设有)\s*(?:一个|一项)?{room}", c)
                            for c in clauses)
    if data.get("provisional_quantities"):
        return count
    return None if (isinstance(brief, str) and name in brief) or named_requirement else count
