"""Coordinate a first-floor requirements draft and the versioned topology intake."""

import hashlib
import json
import math
import re

from shapely.geometry import Point, Polygon

from domain.functional_zones import imported_zone
from domain.floor_routes import route_stages
from domain.standard_evidence import CLAUSES, REVIEWED_CLAUSES, display_gap, report_matches, topics_in
from domain.inputs import DesignError, xy


VERSION = "floor_requirements.v1"
ENTRY_TOLERANCE_M = 1e-6


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def valid_ring(points):
    if not isinstance(points, list) or not 4 <= len(points) <= 101:
        raise DesignError("红线或建筑轮廓需要 3–100 段闭合折线。")
    coords = [xy(pt) for pt in points]
    if coords[0] != coords[-1]:
        raise DesignError("轮廓未闭合，请选择闭合折线。")
    if len(set(map(tuple, coords[:-1]))) != len(coords) - 1:
        raise DesignError("轮廓包含重合顶点，请检查或重选。")
    poly = Polygon(coords)
    if not math.isfinite(poly.area) or poly.convex_hull.area <= 0:
        raise DesignError("轮廓没有有效面积，请检查是否退化为直线。")
    if not poly.is_valid:
        raise DesignError("轮廓存在自交，请检查或重选。")
    return poly


def site_boundary_issues(site):
    if site.get("pending_redline_m"):
        return ["请核对当前用地红线与 Rhino 选中的用地红线。"]
    if site.get("pending_footprint_m"):
        return ["请确认采用任务书还是 Rhino 选中的建筑外轮廓。"]
    if site.get("pending_setback_m"):
        return ["请先核对建筑退线。"]
    try:
        poly = valid_ring((site.get("redline") or {}).get("ring_m"))
        site_areas((site.get("redline") or {}).get("ring_m"), (site.get("setback") or {}).get("ring_m"))
        fp = site.get("footprint")
        if fp and not poly.covers(valid_ring(fp.get("ring_m"))):
            return ["固定建筑外轮廓超出所选用地红线。"]
        setback = (site.get("setback") or {}).get("ring_m")
        if fp and setback and not valid_ring(setback).covers(valid_ring(fp.get("ring_m"))):
            return ["固定建筑外轮廓超出所选建筑退线。"]
        if not setback:
            return ["请先选定建筑退线，再标记平面入口。"]
    except DesignError as exc:
        return [str(exc)]
    return []


def entry_boundary(site):
    if issues := site_boundary_issues(site):
        raise DesignError(" ".join(issues))
    return valid_ring(site["setback"]["ring_m"]).boundary


def entry_point_issue(row, boundary):
    try:
        point = Point(xy(row.get("point_m")))
    except DesignError:
        return f"请为「{row['name']}」点选有效的平面入口位置。"
    if boundary.distance(point) > ENTRY_TOLERANCE_M:
        return f"「{row['name']}」须落在建筑退线上。"
    return None


def marked_entries(site, *, legacy_approved=False):
    try:
        boundary = entry_boundary(site)
    except DesignError:
        return []
    redline = valid_ring(site["redline"]["ring_m"]).boundary if legacy_approved else None
    entries = [row for row in site["entries"] if row.get("adopted_from") == "architect"
               and row.get("status", "confirmed" if legacy_approved else "pending") == "confirmed"
               and not entry_point_issue(row, boundary)
               and (row.get("status") or redline is not None and
                    redline.distance(Point(row["point_m"])) > ENTRY_TOLERANCE_M)]
    return [row for row in entries if all(other is row or math.dist(row["point_m"], other["point_m"]) >
                                          ENTRY_TOLERANCE_M for other in entries)]


def site_issues(site, *, legacy_approved=False):
    if issues := site_boundary_issues(site):
        return issues
    if not site["entries"]:
        return [] if site.get("entry_policy") == "none" else ["请选择并标记平面入口。"]
    marked = {row["id"] for row in marked_entries(site, legacy_approved=legacy_approved)}
    return [f"「{row['name']}」待在建筑退线上确认位置。" for row in site["entries"] if row["id"] not in marked]


def review_entry_positions(draft):
    site, approvals = draft["site"], draft["approvals"]
    if any(site.get(f"pending_{key}_m") for key in ("redline", "setback", "footprint")):
        return
    approved = approvals.get("site") == fingerprint(site)
    marked = {row["id"] for row in marked_entries(site, legacy_approved=approved)}
    for row in site["entries"]:
        if row["id"] in marked:
            row["status"] = "confirmed"
        elif row.get("point_m") is not None or row.get("status") == "confirmed":
            row["status"] = "pending"
    if approved and not site_issues(site):
        approvals["site"] = fingerprint(site)
    elif "site" in approvals:
        approvals.pop("site")


MIN_SITE_SELECTION_AREA_M2 = 0.01


def check_site_size(polygon, label):
    if polygon.area < MIN_SITE_SELECTION_AREA_M2:
        west, south, east, north = polygon.bounds
        raise DesignError(f"{label}尺寸异常。实测 XY 范围 {east - west:.6g} × {north - south:.6g} m，"
                          f"面积 {polygon.area:.6g} m²，小于 {MIN_SITE_SELECTION_AREA_M2:g} m²。"
                          "请核对 Rhino 文档单位和模型尺寸后重选。")


def site_areas(redline, setback, *, reuse_setback=False, selected=None):
    land = valid_ring(redline) if redline is not None else None
    buildable = valid_ring(setback) if setback is not None else None
    if selected == "redline" and land is not None:
        check_site_size(land, "用地红线")
    if selected == "setback" and buildable is not None:
        check_site_size(buildable, "建筑退线")
    if land is not None and buildable is not None and not land.covers(buildable):
        if reuse_setback:
            return dict(site_area_m2=land.area, buildable_area_m2=None, setback_outside=True)
        raise DesignError("建筑退线须位于用地红线以内，请核对两条线的位置。")
    return {"site_area_m2": land.area if land is not None else None,
            "buildable_area_m2": buildable.area if buildable is not None else None}


def positive(n):
    return type(n) in (int, float) and math.isfinite(n) and n > 0


def area_account(draft):
    spaces, depts, budget = draft["spaces"], draft["departments"], draft["budget"]
    issues, rows = [], []
    codes = [d["id"] for d in depts]
    ids = [r["id"] for r in spaces]
    if not codes or not ids or len(ids) != len(set(ids)) or len(codes) != len(set(codes)):
        issues.append("缺少部门或空间清单，或存在重复编号。")
    if any(s["department"] not in codes for s in spaces):
        issues.append("存在未分配到部门的空间。")
    for d in depts:
        entries = [s for s in spaces if s["department"] == d["id"]]
        if (not entries or not positive(d["net_m2"]) or not positive(d["gross_m2"]) or
            any(type(s["count"]) is not int or not positive(s["count"]) or not positive(s["target_net_m2"]) for s in entries)):
            issues.append(d["id"] + " 数量或面积缺项，请核对原表。")
            continue
        total = round(sum(s["count"] * s["target_net_m2"] for s in entries), 5)
        delta = round(total - d["net_m2"], 5)
        rows.append(dict(department=d["id"], net_m2=total, target_m2=d["net_m2"], difference_m2=delta))
        if abs(delta) > 1e-5 or total > d["gross_m2"]:
            issues.append(f"{d['id']} 净面积合计 {total:g} m²，相对目标差额 {delta:+g} m²，请核对配置及部门建面。")
    known = [s for s in spaces if type(s.get("count")) is int and positive(s["count"]) and positive(s.get("target_net_m2"))]
    net = round(sum(s["count"] * s["target_net_m2"] for s in known), 5)
    gross = sum(d["gross_m2"] for d in depts if positive(d["gross_m2"]))
    for name, value in (("net_m2", net), ("department_gross_m2", gross)):
        if budget[name] is not None and (not positive(budget[name]) or not math.isclose(budget[name], value, abs_tol=1e-5)):
            issues.append("部门合计与任务书面积账不符：" + name)
    if not positive(budget["shared_m2"]) or not positive(budget["total_m2"]):
        issues.append("共享交通与构造面积或首层总建筑面积待补。")
    elif not math.isclose(gross + budget["shared_m2"], budget["total_m2"], abs_tol=1e-5):
        issues.append("部门建面加全层共享交通与构造，与首层总建筑面积不符。")
    setback = (draft["site"].get("setback") or {}).get("ring_m")
    if setback:
        try:
            available = valid_ring(setback).area
            requested = max(gross, budget["total_m2"] if positive(budget["total_m2"]) else 0)
            if requested > available + .01:
                issues.append(f"本版首层至少需要 {requested:g} m²，超出退线内可建面积 {available:g} m²，"
                              f"差额 {requested - available:g} m²，请复核首层功能分配。")
        except DesignError as exc:
            issues.append(str(exc))
    footprint = draft["site"].get("footprint")
    if footprint and footprint.get("ring_m") and positive(budget["total_m2"]):
        try:
            if not math.isclose(valid_ring(footprint["ring_m"]).area, budget["total_m2"], abs_tol=.01):
                issues.append("任务书固定首层外轮廓面积与首层建面不符。")
        except DesignError as exc:
            issues.append(str(exc))
    return dict(status="needs_review" if issues else "balanced", departments=rows,
                scheduled_net_m2=net, incomplete_spaces=[s["id"] for s in spaces if s not in known], department_gross_m2=gross, internal_m2=gross-net,
                shared_m2=budget["shared_m2"], total_m2=budget["total_m2"], issues=issues)


def topics_for(draft, *, full_catalogue=False):
    names = " ".join(draft["project"].get("departments", []) + [s["name"] for s in draft["spaces"]])
    catalogue = REVIEWED_CLAUSES if full_catalogue else CLAUSES
    return [topic for topic in topics_in(names) if any(row[0] == topic for row in catalogue)]



def suggest_redline(draft):
    for fact in draft["project"]["facts"]:
        m = re.search(r"用地(?:面积)?\s*([\d,]+(?:\.\d+)?)\s*(?:㎡|平方米)", " ".join(fact["values"]))
        if m and (area := float(m[1].replace(",", ""))) > 0:
            side = math.sqrt(area)
            draft["site"]["redline"] = dict(ring_m=[[0, 0], [side, 0], [side, side], [0, side], [0, 0]],
                ref=fact["source"], adopted_from="suggestion", description="按用地面积暂拟方形，项目局部原点与形状待确认。")
            return
    raise DesignError("缺少可识别的用地面积，请选择自绘红线。")


def study_account(study, net, departments):
    gross = study["assumed_gross_m2"]
    # Shared allowances subdivide the residual; internal circulation is already in each department.
    shared = round(gross - departments, 2)
    circulation = round(max(0, shared) * .65, 2)
    walls = round(max(0, shared) * .20, 2)
    return dict(assumed_gross_m2=gross, net_m2=net, department_internal_m2=round(departments-net, 2),
                common_circulation_m2=circulation, shared_walls_m2=walls, reserve_m2=round(shared-circulation-walls, 2),
                basis="共享余量暂按公共交通65%、墙体20%、机动15%分配；部门内部交通及构造另计。")


def floor_review_hash(draft):
    project = draft["project"]
    return fingerprint([draft["site"], draft["budget"], draft["spaces"], draft["route_tasks"],
                        [project.get(key) for key in ("location", "hospital_type", "beds")]])


def refresh(draft, *, local_routes=True):
    if draft.get("schema_version") != VERSION:
        raise DesignError("无法读取此版本的首层需求。")
    draft["area_account"] = area_account(draft)
    if study := draft.get("capacity_study"):
        account = draft["area_account"]
        account["capacity_estimate"] = study_account(study, account["scheduled_net_m2"], account["department_gross_m2"])
        setback = (draft["site"].get("setback") or {}).get("ring_m")
        if setback and study["assumed_gross_m2"] > round(valid_ring(setback).area, 2):
            account["issues"].append("容量试算已超出当前退线，请重新比较首层规模。")
        if account["capacity_estimate"]["reserve_m2"] < 0:
            account["issues"].append("部门需求超过暂定容量方案，请调整面积分配。")
    if local_routes and "agent_analysis" not in draft:
        route_stages([route for route in draft["route_tasks"] if "composition_basis" not in route],
                     draft["spaces"], draft["site"])
    review_entry_positions(draft)
    project = draft["project"]
    if (basis := project.get("site_review")) and basis.get("input_hash") != floor_review_hash(draft):
        project.pop("site_review", None)
    issues = list(draft["extraction_issues"]) + draft["area_account"]["issues"] + site_issues(draft["site"])
    if "agent_analysis" in draft:
        for route in draft["route_tasks"]:
            if not route["paths"]:
                issues.append(f"{route['source']}「{route['name']}」的流线步骤待补充。")
    ids = {r["id"] for r in draft["spaces"]}
    for relation in draft["relations"]:
        if relation["interpretation"] != "structured" or any(
                not item["targets"] or set(item["targets"]) - ids for item in relation["items"]):
            issues.append(relation["source"] + "空间关系需要核对。")
    approvals = draft["approvals"]
    prompts = []
    if approvals.get("site") != fingerprint(draft["site"]):
        prompts.append("请确认场地边界并标记平面入口。")
    standards = draft["standards"]
    issues.extend(display_gap(message) for message in standards["gaps"])
    if not standards["clauses"]:
        prompts.append("请检索适用的规范条文。")
    elif not report_matches(standards, topics_for(draft, full_catalogue="project_conditions" in standards), draft["project"]):
        issues.append("规范证据与当前专题或已核对的原页不一致，请重新检索。")
    elif approvals.get("standards") != fingerprint(standards):
        prompts.append("请建筑师核对所列规范原页和适用条件。")
    for clause in standards["clauses"]:
        if clause["kind"] != "net_area_per_bed":
            continue
        for space in draft["spaces"]:
            if "抢救室" not in space["name"]:
                continue
            beds = re.search(r"(\d+)\s*床", space["name"])
            if not beds:
                issues.append(space["id"] + " 抢救床数待补，需复核每床净面积。")
            elif positive(space["target_net_m2"]) and space["target_net_m2"] < int(beds[1])*clause["minimum_m2_per_bed"]:
                issues.append(space["id"] + " 抢救室目标净面积低于已定位条文的每床下限。")
    draft["review_issues"] = list(dict.fromkeys(issues))
    issues.extend(prompts)
    if not issues and approvals.get("release") != release_hash(draft):
        issues.append("请建筑师核对首层配置表并确认交接。")
    draft["blockers"] = list(dict.fromkeys(issues))
    draft["status"] = "draft" if issues else "ready_for_topology"
    return draft


def release_hash(draft):
    return fingerprint({k: v for k, v in draft.items() if k not in ("status", "blockers", "review_issues", "area_account", "approvals")})


def edit_site(site, request):
    redline = request.get("redline_m")
    if candidate := request.get("propose_redline_m"):
        proposed = valid_ring(candidate)
        check_site_size(proposed, "用地红线")
        old_ring = (site.get("redline") or {}).get("ring_m")
        if old_ring and not valid_ring(old_ring).equals(proposed):
            site["pending_redline_m"] = candidate
        else:
            site.pop("pending_redline_m", None)
            if not old_ring:
                redline = candidate
            else:
                site["redline"]["adopted_from"] = "architect"
    if choice := request.get("redline_choice"):
        candidate = site.pop("pending_redline_m", None)
        if not candidate or choice not in ("current", "rhino"):
            raise DesignError("没有待核对的用地红线。")
        if choice == "rhino":
            redline = candidate
    footprint = request.get("footprint_m")
    if footprint is not None:
        poly = valid_ring(footprint)
        current = site.get("footprint") or {}
        old_ring = current.get("ring_m")
        if old_ring and not valid_ring(old_ring).equals(poly):
            site["pending_footprint_m"] = footprint
        else:
            site.pop("pending_footprint_m", None)
            site["footprint"] = dict(current, ring_m=footprint, adopted_from="architect")
    if choice := request.get("footprint_choice"):
        candidate = site.pop("pending_footprint_m", None)
        if not candidate or choice not in ("current", "rhino"):
            raise DesignError("没有待核对的建筑外轮廓。")
        if choice == "rhino":
            current = site.get("footprint") or {}
            site["footprint"] = dict(current, brief_ring_m=current.get("brief_ring_m", current.get("ring_m")),
                                     ring_m=candidate, adopted_from="architect")
    if redline is not None:
        check_site_size(valid_ring(redline), "用地红线")
        old = site.get("redline") or {}
        if old.get("ring_m") != redline:
            site["redline"] = dict(old, ring_m=redline, adopted_from="architect",
                                   brief_ring_m=old.get("brief_ring_m", old.get("ring_m")))
    setback = request.get("setback_m")
    limits = site_areas((site.get("redline") or {}).get("ring_m"),
                        setback if setback is not None else (site.get("setback") or {}).get("ring_m"),
                        reuse_setback=redline is not None and setback is None,
                        selected="setback" if setback is not None else None)
    if limits.get("setback_outside"):
        site.pop("setback", None)
    if setback is not None:
        site["setback"] = dict(ring_m=setback, adopted_from="architect")
    if limits.get("setback_outside") or setback is not None:
        site.pop("pending_setback_m", None)


def review_cases(draft, request):
    cases = draft["cases"]
    selected = request.get("selected", [])
    if not isinstance(selected, list) or not all(isinstance(x, str) for x in selected):
        raise DesignError("案例选择须为做法编号列表。")
    if set(selected) - {row["id"] for row in cases["options"]}:
        raise DesignError("仅可选用已列出的案例做法。")
    cases.update(status="selected" if selected else "skipped", selected=sorted(set(selected)))


def receive_for_topology(draft):
    if refresh(draft)["status"] != "ready_for_topology":
        raise DesignError("首层需求尚未交接：" + " ".join(draft["blockers"]))
    cases = draft["cases"]
    packet = dict(schema_version="floor_topology_input.v1", recipient="空间拓扑设计智能体", floor="首层",
                project=draft["project"], source=draft["source"],
                site={k: v for k, v in draft["site"].items() if k != "retired_entries"},
                departments=draft["departments"], spaces=draft["spaces"], relations=draft["relations"],
                route_tasks=draft["route_tasks"], area_account=draft["area_account"], pending=draft["pending"],
                design_notes=draft["design_notes"], standards=[row for row in draft["standards"]["clauses"]
                    if draft["standards"].get("choices", {}).get(row["id"]) != "decline"],
                case_references=[row for row in cases["options"] if row["id"] in cases["selected"]],
                revision=draft["approvals"]["release"])
    # The brief addresses schedule items. A quantified relation must keep its group
    # scope; the receiving agent can choose which particular instances satisfy it.
    for key in ("agent_analysis", "capacity_study", "composition_changes"):
        if key in draft:
            packet[key] = draft[key]
    packet["space_instances"] = [
        dict(id=f"{row['id']}.{n}", space_id=row["id"], department=row["department"], functional_zone=imported_zone(row))
        for row in draft["spaces"] for n in range(1, row["count"] + 1)
    ]
    packet["checksum"] = fingerprint(packet)
    return packet


def accept_topology_input(packet):
    if not isinstance(packet, dict) or packet.get("schema_version") != "floor_topology_input.v1":
        raise DesignError("拓扑接收端需要已交接的首层需求包。")
    required = ("project", "site", "departments", "spaces", "relations", "route_tasks", "standards", "area_account")
    if any(k not in packet for k in required) or packet.get("checksum") != fingerprint(
            {k: v for k, v in packet.items() if k != "checksum"}):
        raise DesignError("交接包缺项或内容已修改，请从已核对的需求重新导出。")
    return packet


def update_composed_budget(draft):
    budget = draft["budget"]
    for department in draft["departments"]:
        rooms = [row for row in draft["spaces"] if row["department"] == department["id"]]
        department["net_m2"] = (round(sum(r["count"] * r["target_net_m2"] for r in rooms), 5)
                                if all(r["count"] is not None and r["target_net_m2"] is not None for r in rooms) else None)
    gross = round(sum(row["gross_m2"] for row in draft["departments"]), 5)
    remaining = round(budget["total_m2"] - gross, 5) if budget["total_m2"] else None
    budget.update(department_gross_m2=gross, net_m2=(round(sum(row["net_m2"] for row in draft["departments"]), 5)
                  if all(row["net_m2"] is not None for row in draft["departments"]) else None),
                  shared_m2=remaining if remaining and remaining > 0 else None)


def revise_space(draft, request):
    code = request.get("space_id")
    space = next((s for s in draft["spaces"] if s["id"] == code), None)
    count, area, reason = (request.get(k) for k in ("count", "target_net_m2", "reason"))
    if space is None or not positive(area) or not (
            count is None and space["count"] is None or type(count) is int and positive(count)):
        raise DesignError("请指定空间编号、正整数数量和正数单处净面积。")
    if not isinstance(reason, str) or not reason.strip():
        raise DesignError("请记录任务书更正或委托方同意调整的依据。")
    if (space["count"], space["target_net_m2"]) == (count, area):
        return
    space.setdefault("brief_values", dict(count=space["count"], target_net_m2=space["target_net_m2"]))
    space.update(count=count, target_net_m2=area, revision_reason=reason.strip())
    if draft.get("composed_from_conversation"):
        update_composed_budget(draft)
