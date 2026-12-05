"""Propose entry types and apply an architect's complete entry selection."""

import copy
import math
import re

from domain.floor_draft import ENTRY_TOLERANCE_M, entry_boundary, entry_point_issue, fingerprint, marked_entries, site_areas
from domain.inputs import DesignError


def entry_audience(name):
    if re.search(r"污物|废物", name):
        return "污物收运人员、转运车辆"
    if re.search(r"后勤|补给|物资", name):
        return "后勤人员、物资"
    if re.search(r"急诊|急救", name):
        return "急诊患者、急救人员"
    if "住院" in name:
        return "住院患者、探视人员"
    if "员工" in name or "医护" in name:
        return "医护及工作人员"
    return "患者及陪同人员"


def independent_supply(draft):
    for row in draft["route_tasks"] + draft.get("design_notes", []):
        if row.get("source") in (None, "模型暂定"):
            continue
        for statement in re.split(r"[。；\n]", " ".join(row.get(k, "") for k in ("name", "instructions", "text"))):
            if (re.search(r"后勤|补给|物流|物资", statement) and re.search(r"独立|单独|专用|另设|分设", statement)
                    and re.search(r"入口|进场|进出|外部|对外", statement)
                    and not re.search(r"不设|无需|不宜|待确认|可选|是否|建议|拟设", statement)):
                return row["source"], statement
    return None


def suggest_entries(draft, history=()):
    site = draft["site"]
    existing = site["entries"]
    retired = site.get("retired_entries", [])
    taken = {row["id"] for row in existing + retired}
    marked = {row["id"] for row in marked_entries(site)}
    supply = independent_supply(draft)
    requests = " ".join(row.get("user", "") for row in history if isinstance(row, dict) and isinstance(row.get("user"), str))
    rows = []
    for row in existing + retired:
        name = row["name"]
        explicit = row.get("ref") and row.get("kind") not in ("suggestion", "architect")
        inferred_supply = any(word in name for word in ("后勤", "补给"))
        if explicit:
            basis = f"任务书 {row['ref']} · {row.get('description', '')}"
        elif inferred_supply and supply:
            basis = " · ".join(supply)
        elif inferred_supply and not supply:
            basis = "历史建议 · 独立补给进场的依据待确认"
        elif rid := row.get("ref"):
            basis = f"{rid} · {row.get('description', '')}"
        else:
            basis = "历史草稿入口 · 类型待复核"
        rows.append(dict(id=row["id"], name=name, audience=row.get("audience") or entry_audience(name),
                         basis=basis, selected=False,
                         reusable=row["id"] in marked))

    project = draft["project"]
    schedule = " ".join(project.get("departments", []) + [r["name"] for r in draft["spaces"]])
    outpatient = bool(re.search(r"门诊|诊室", schedule))
    stated_scope = requests + " " + str(project.get("hospital_type") or "")
    only_outpatient = bool(re.search(r"仅.{0,4}门诊|只.{0,4}门诊|门诊专用|独立门诊", requests))
    full_hospital = bool(re.search(r"综合医院|综合性医院", stated_scope) and not only_outpatient)
    categories = (
        ("outpatient", "门诊出入口", r"门诊|主入口", outpatient, "门诊功能需要患者到达。"),
        ("emergency", "急诊／急救出入口", r"急诊|急救", full_hospital or (not only_outpatient and "急诊" in schedule), "核对急诊到达和救护车进场条件。"),
        ("inpatient", "住院出入口", r"住院|病房", full_hospital or (not only_outpatient and bool(re.search(r"住院|病房", schedule))), "核对住院与探视到达。"),
        ("staff", "医护及工作人员出入口", r"医护|员工|工作人员", outpatient or full_hospital, "核对医护和员工是否独立到达。"),
        ("supply", "物资供应出入口", r"物资|后勤|物流|补给", full_hospital or bool(supply), "核对物资进场及卸货流线。"),
        ("waste", "污物外运出口", r"污物|医疗废物|医废", full_hospital, "核对污物外运路线及与洁净流线的分隔。"),
    )
    optional = []
    for key, name, pattern, applicable, basis in categories:
        rid = f"entry-option-{key}"
        excluded = re.search(rf"(?:不设|没有|无需|不含|暂不考虑)\s*(?:独立|专用)?\s*(?:{pattern})", requests)
        if rid in taken or excluded or any(re.search(pattern, row["name"]) for row in rows):
            continue
        relevant = applicable or re.search(pattern, requests)
        if key == "supply" and supply:
            basis = " · ".join(supply)
        target = rows if relevant else optional
        target.append(dict(id=rid, name=name, audience=entry_audience(name),
                           basis=basis if relevant else "备选入口 · 按场地与运营需求采用",
                           selected=False, reusable=False))
    return rows + optional


def entry_scope(draft):
    site = draft["site"]
    areas = site_areas((site.get("redline") or {}).get("ring_m"), (site.get("setback") or {}).get("ring_m"))
    return dict(areas, target_floor_m2=(draft.get("budget") or {}).get("total_m2"))


def confirm_entries(draft, request, *, review_types):
    site = draft["site"]
    boundary = entry_boundary(site)
    current = {row["id"]: row for row in site["entries"]}
    retired = {row["id"]: row for row in site.get("retired_entries", [])}
    available = {row["id"]: row for row in suggest_entries(draft, request.get("history") or [])}
    reusable = {row["id"] for row in marked_entries(site)}
    selection = request.get("entries") if review_types else [{"id": rid} for rid in current]
    clear_saved = (review_types and request.get("clear_saved_entries") is True and
                   bool(reusable) and not selection)
    if not isinstance(selection, list) or len(selection) > 24 or not selection and not (
            review_types and request.get("no_entries") is True or clear_saved):
        raise DesignError("请选择入口，或明确确认本阶段不设置入口。")
    points = request.get("entry_points", {})
    if not isinstance(points, dict):
        raise DesignError("入口坐标需要按入口编号提交。")
    rows = []
    names, ids = set(), set()
    for item in selection:
        rid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(rid, str) or rid in ids:
            raise DesignError("平面入口编号缺失或重复。")
        if rid in available:
            candidate = available[rid]
            if item.get("name", candidate["name"]) != candidate["name"]:
                raise DesignError("入口建议已变更，请重新确认类型。")
            row = copy.deepcopy(current.get(rid) or retired.get(rid)) or dict(
                id=rid, name=candidate["name"], audience=candidate["audience"], point_m=None,
                kind="suggestion", ref="需求分析建议", description=candidate["basis"])
        else:
            name, audience = item.get("name"), item.get("audience")
            if not re.fullmatch(r"entry-[0-9a-f]{32}", rid) or not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                raise DesignError("新增入口需要唯一编号和有效名称。")
            if audience is None:
                audience = entry_audience(name)
            if not isinstance(audience, str) or not 1 <= len(audience.strip()) <= 120:
                raise DesignError("请填写新增入口的服务对象。")
            row = dict(id=rid, name=name.strip(), audience=audience.strip(), point_m=None,
                       kind="architect", ref="建筑师补充", description="建筑师补充的平面入口。")
        if row["name"] in names:
            raise DesignError("平面入口类型重复。")
        ids.add(rid)
        names.add(row["name"])
        if rid in points:
            if row.get("point_m") is not None and (row.get("status") != "confirmed" or row["point_m"] != points[rid]):
                row.setdefault("brief_point_m", row["point_m"])
                row.setdefault("previous_position", dict(point_m=row["point_m"], adopted_from=row.get("adopted_from")))
            row.update(point_m=points[rid], adopted_from="architect", status="confirmed")
        elif rid not in reusable:
            raise DesignError(f"请先标记「{row['name']}」。")
        if issue := entry_point_issue(row, boundary):
            raise DesignError(issue)
        if any(math.dist(row["point_m"], prior["point_m"]) <= ENTRY_TOLERANCE_M for prior in rows):
            raise DesignError("不同平面入口的位置重合，请重新点选。")
        rows.append(row)
    if set(points) - ids:
        raise DesignError("收到未选择的入口坐标。")
    site["entries"] = rows
    if clear_saved:
        site.pop("entry_policy", None)
    else:
        site["entry_policy"] = "marked" if rows else "none"
    omitted = [row for rid, row in (retired | current).items() if rid not in ids]
    if omitted:
        site["retired_entries"] = omitted
    else:
        site.pop("retired_entries", None)


def apply_site_entries(draft, rows, history):
    if not isinstance(rows, list) or any(not isinstance(row, dict) or
                                        not isinstance(row.get("id"), str) or row.get("point_m") is None
                                        for row in rows):
        raise DesignError("入口标记缺少有效编号或坐标。")
    if not rows:
        return
    confirm_entries(draft, dict(entries=rows, history=history,
                                entry_points={row["id"]: row["point_m"] for row in rows}), review_types=True)
    if "approvals" in draft:
        draft["approvals"]["site"] = fingerprint(draft["site"])


def site_entry_action(request):
    site = dict(redline={"ring_m": request.get("site_redline")},
                setback={"ring_m": request.get("building_setback")}, entries=[])
    draft = dict(site=site, route_tasks=[], project={}, spaces=[])
    history = request.get("history") or []
    entry_boundary(site)
    apply_site_entries(draft, request.get("site_entry_selection", []), history)
    if request["action"] == "suggest_entries":
        return dict(status="entry_suggestions", entry_suggestions=suggest_entries(draft, history),
                    entry_tolerance_m=ENTRY_TOLERANCE_M)
    confirm_entries(draft, request, review_types=True)
    return dict(status="site_entries_marked", site_entry_selection=site["entries"])
