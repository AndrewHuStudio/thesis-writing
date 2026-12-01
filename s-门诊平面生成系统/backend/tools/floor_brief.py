"""Read a departmental first-floor schedule in document order, retaining source locators."""

import hashlib
from io import BytesIO
import re
from pathlib import Path

from docx import Document
from docx.table import Table

from domain.inputs import DesignError


class MissingFloorInventory(DesignError):
    """A floor heading exists, but its tables cannot supply the typed inventory."""


def quantity(value, *, integer=False):
    clean = value.strip().replace(",", "")
    pattern = r"\d+" if integer else r"\d+(?:\.\d+)?"
    if not re.fullmatch(pattern, clean) or float(clean) <= 0:
        return None
    return int(clean) if integer else float(clean)


def corners(text):
    points = re.findall(r"[(（]\s*(-?\d+(?:\.\d+)?)\s*[,，]\s*(-?\d+(?:\.\d+)?)\s*[)）]", text)
    if "西南角" in text and "东北角" in text and len(points) == 2:
        (x, y), (xx, yy) = [tuple(map(float, p)) for p in points]
        if xx > x and yy > y:
            return [[x, y], [xx, y], [xx, yy], [x, yy], [x, y]]
    return None


def site_row(site, cells, ref):
    name, location, detail = cells[:3]
    source = {"ref": ref, "description": location + "。" + detail}
    if "红线" in name or ("首层" in name and "边界" in name):
        ring = corners(location)
        key = "redline" if "红线" in name else "footprint"
        site[key] = dict(source, ring_m=ring, name=name)
    elif "入口" in name:
        xy = re.search(r"[(（]\s*(-?\d+(?:\.\d+)?)\s*[,，]\s*(-?\d+(?:\.\d+)?)\s*[)）]", location)
        site["entries"].append(dict(source, id=f"entry-{len(site['entries']) + 1}", name=name,
                                    point_m=[float(x) for x in xy.groups()] if xy else None))


def requirements(subject, statement, check, rooms, ref):
    """Keep explicit multiplicity and interpret only supported, evidenced predicates."""
    ids = re.findall(r"(?<![A-Za-z0-9])[A-Z]\d{2,}(?!\d)", subject)
    items = []

    def add(kind, strength, targets, scope, evidence):
        items.append(dict(kind=kind, strength=strength, targets=targets, scope=scope, evidence=evidence))

    if "共墙" in statement and "工作门" in statement and not re.search(r"(?:不得|禁止|不应|不宜).{0,8}(?:共墙|工作门)", statement):
        add("staff_door", "required", ids, "at_least_one_pair" if "至少一组" in statement else "as_written", statement)
    if "另设患者入口" in statement:
        target = [r["id"] for r in rooms if r["id"] in ids and "处置" in r["name"]]
        add("separate_patient_access", "required", target, "as_written", statement)
    if "宜靠近" in statement:
        targets = [r["id"] for r in rooms if ids and r["department"] == re.sub(r"\d+$", "", ids[0])
                   and r["name"].endswith("诊室") and r["name"][:1] in subject]
        add("near", "preference", ids + targets, "assigned_groups", statement)
        if "独立进入" in statement:
            add("public_access", "required", targets, "each_instance", statement)
    if "交接窗口" in statement:
        add("transfer_window", "required", ids, "non_walkable", statement)
        if "工作通道" in statement:
            add("staff_route", "required", ids, "controlled_access", statement)
    if "推床路线" in statement:
        add("stretcher_route", "required", ids, "continuous_path", statement)
        if "不得穿过" in statement:
            excluded = [r["id"] for r in rooms if r["name"] in statement.split("不得穿过", 1)[1]]
            add("route_exclusion", "required", ids + excluded, "first_two_endpoints_then_exclusions", statement)
        if "电梯" in statement:
            add("vertical_transfer", "required", ids[:1], "inpatient_and_surgery", statement)
    if "发药面" in statement:
        pharmacy = [r["id"] for r in rooms if any(x in r["name"] for x in ("发药窗口", "调剂室", "候药区"))]
        add("service_frontage", "required", pharmacy, "outpatient_and_night_emergency", statement)
    return dict(source=ref, subject=subject, statement=statement, check=check, items=items,
                interpretation="structured" if items else "review_required")


def project_context(paragraphs, facts, departments):
    overview = next((p for p in paragraphs if "医院" in p and ("新建" in p or "改扩建" in p)), "")
    beds = re.search(r"(\d+)\s*床", overview)
    city = re.search(r"(?:位于|拟在|选址于)([\u4e00-\u9fff]{2,10}?)(?:市|某|的)", overview)
    return dict(floor="首层", hospital_type="综合医院" if "综合医院" in overview else None,
                location=city[1] if city else None, beds=int(beds[1]) if beds else None,
                construction=next((x for x in ("改扩建", "新建") if x in overview), None),
                departments=[d["name"] for d in departments], overview=overview, facts=facts)


def is_floor_schedule(path):
    from docx.opc.exceptions import PackageNotFoundError
    from zipfile import BadZipFile
    try:
        document = Document(path)
    except (PackageNotFoundError, BadZipFile) as exc:
        raise DesignError("无法读取任务书 DOCX。") from exc
    headings = [p.text for p in document.paragraphs]
    return any("首层空间清单" in p for p in headings) or (any("首层" in p for p in headings) and any(
        t.rows and t.rows[0].cells[0].text.strip() == "部门或项目" for t in document.tables))


def read_floor(path, sources=None):
    from zipfile import BadZipFile
    from docx.opc.exceptions import PackageNotFoundError
    path = Path(path)
    if path.suffix.lower() != ".docx":
        raise DesignError("整层配置表目前支持含首层空间清单的 DOCX。")
    try:
        source_bytes = path.read_bytes()
        document = Document(BytesIO(source_bytes))
    except (PackageNotFoundError, BadZipFile) as exc:
        raise DesignError("无法读取任务书 DOCX。") from exc
    departments, rooms, relations, routes, pending, facts = [], [], [], [], [], []
    site = dict(redline=None, footprint=None, entries=[])
    budget = dict(department_gross_m2=None, shared_m2=None, total_m2=None, net_m2=None)
    paragraphs, notes, errors = [], [], []
    section = ""
    floor_scope = None
    table_no = 0
    for block in document.iter_inner_content():
        if not isinstance(block, Table):
            line = block.text.strip()
            if not line:
                continue
            paragraphs.append(line)
            if sources is not None:
                sources[f"正文段{len(paragraphs)}"] = line
            floor_heading = re.match(r"^(首层|一层|二层|三层|四层|五层|六层|地下一层)(?:空间清单|功能分区)", line)
            if floor_heading:
                floor_scope = floor_heading[1]
            if "使用场景" in line and len(line) < 25:
                section = "routes"
            elif section == "routes" and "　" in line and " /" not in line and "建筑方案设计委托" not in line:
                name, _, statement = line.partition("　")
                routes.append(dict(name=name.strip(), instructions=statement.strip(), source=f"正文段{len(paragraphs)}"))
            elif section == "routes":
                section = ""
            if len(line) > 35:
                notes.append(dict(text=line, source=f"正文段{len(paragraphs)}"))
            match = re.search(r"部门合计分配建筑面积\s*([\d,]+)", line)
            if match:
                budget["department_gross_m2"] = quantity(match[1])
            continue
        table_no += 1
        rows = [[c.text.strip() for c in row.cells] for row in block.rows]
        if not rows:
            continue
        header = rows[0]
        if sources is not None:
            for n, cells in enumerate(rows, 1):
                sources[f"表{table_no}第{n}行"] = " | ".join(cells)
        for i, cells in enumerate(rows[1:], 2):
            ref = f"表{table_no}第{i}行"
            if header[:2] == ["空间", "数量"]:
                if floor_scope not in (None, "首层", "一层"):
                    continue
                for j in range(0, len(cells), 3):
                    group = cells[j:j + 3]
                    if not any(group):
                        continue
                    m = re.fullmatch(r"([A-Z]+)(\d{2,})\s+(.+)", group[0])
                    if not m or len(group) != 3:
                        errors.append(f"{ref}空间编号或数量、面积列缺失")
                        continue
                    count, area = quantity(group[1], integer=True), quantity(group[2])
                    rooms.append(dict(id=m[1]+m[2], department=m[1], name=m[3], count=count,
                                      target_net_m2=area, source=f"{ref}第{j+1}–{j+3}列"))
            elif header[0] == "部门或项目":
                if floor_scope not in (None, "首层", "一层"):
                    continue
                m = re.fullmatch(r"([A-Z]+)\s+(.+)", cells[0])
                if m:
                    departments.append(dict(id=m[1], name=m[2], gross_m2=quantity(cells[1]),
                                            net_m2=quantity(cells[2]), description=cells[3], source=ref))
                elif "共享交通" in cells[0]:
                    budget["shared_m2"] = quantity(cells[1])
                elif "首层合计" in cells[0]:
                    budget.update(total_m2=quantity(cells[1]), net_m2=quantity(cells[2]))
            elif header[0] == "控制对象":
                site_row(site, cells, ref)
            elif header[0] == "关系主体":
                relations.append((cells, ref))
            elif header[1:2] == ["待确认事项"]:
                pending.append(dict(owner=cells[0], question=cells[1], impact=cells[2], source=ref))
            elif header[0] in ("项目", "楼层", "成果"):
                facts.append(dict(label=cells[0], values=cells[1:], source=ref))
    if not rooms and not departments:
        raise MissingFloorInventory("未识别整层部门面积表或带编号的首层空间清单。")
    relations = [requirements(*cells[:3], rooms, ref) for cells, ref in relations]
    return dict(schema_version="floor_requirements.v1", source=dict(name=path.name,
                sha256=hashlib.sha256(source_bytes).hexdigest()), project=project_context(paragraphs, facts, departments),
                departments=departments, spaces=rooms, budget=budget, site=site, relations=relations,
                route_tasks=routes, design_notes=notes, pending=pending, extraction_issues=errors)
