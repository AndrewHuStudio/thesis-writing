"""Compose a first-floor inventory from evidence and apply validated edits to a copy."""

from copy import deepcopy
import re

from agents.requirements.brief_analysis import COORDS, MASK, candidate_paths, required_text
from domain.project_facts import active_values
from domain.site_capacity import site_context
from agents.requirements.floor_outline import OUTLINE, expand_outline
from agents.requirements.floor_entries import apply_site_entries
from agents.requirements.space_assignment import UnresolvedValue, single_row_scope, verify_values
from domain.functional_zones import ZONES, documented_count
from domain.floor_draft import VERSION, edit_site, fingerprint, refresh, update_composed_budget, valid_ring
from domain.inputs import DesignError, boundary_from
from domain.construction_scale import allocate_scale, floor_area, scale_from_request
from domain.quantities import capacity
from domain.project_context import standard_evidence
from integrations.ai import InvalidModelJSON, ask_json
from integrations.chat_stream import ModelConnectionError, stream_object
from tools.requirements_prompts import COMPOSE_FLOOR, LIMIT_FLOOR_EDIT, build_prompt

SOURCE_LABELS = {"brief": "任务书摘要", "analysis": "已有需求解读", "research": "已有调研",
                 "program": "单区清单参考", "answered_decision": "建筑师已答复的决定", "topology_review": "拓扑修订回执",
                 "exploratory_topology": "本版首层探索图谱"}
KINDS = {"user": "用户要求", "material": "项目资料", "case": "案例启发", "assumption": "模型暂定"}
EDIT_FIELDS = {"departments", "spaces", "routes", "remove_departments", "remove_spaces", "remove_routes",
               "conditions", "pending", "resolved", "links", "total_m2", "total_basis"}


def case_inventory(draft, request):
    report = draft["cases"]
    options = report["options"]
    if report.get("status") in {"selected", "skipped"}:
        return {row["id"]: row for row in options if report["status"] == "selected" and row["id"] in report["selected"]}
    identities = {row.get("url") or row.get("name") for row in options}
    ids = {row["id"] for row in options}
    next_id = 1
    current = (request.get("research") or {}).get("cases")
    for incoming in (current, None if current and "pages" in current else request.get("case_report")):
        for row in (incoming or {}).get("options", []):
            if not isinstance(row, dict) or not row.get("name") or not row.get("highlight"):
                continue
            identity = row.get("url") or row["name"]
            if identity in identities:
                continue
            while f"case-{next_id}" in ids:
                next_id += 1
            case_id = f"case-{next_id}"
            options.append(dict(row, id=case_id))
            ids.add(case_id)
            identities.add(identity)
    if options and report["status"] == "undecided":
        report["status"] = "offered"
    return {row["id"]: row for row in options}


def with_site(draft, request):
    site = draft["site"]
    explicit_roles = request.get("explicit_boundary_roles") is True
    footprint = request.get("building_footprint") or (None if explicit_roles else request.get("boundary"))
    redline = request.get("site_redline") if explicit_roles else None
    example = request.get("example_boundary") is True and not request.get("building_footprint")
    if footprint and not example and footprint != (site.get("footprint") or {}).get("ring_m"):
        edit_site(site, {"footprint_m": footprint})
    if redline and redline != (site.get("redline") or {}).get("ring_m"):
        edit_site(site, {"propose_redline_m": redline})
    if request.get("building_setback") is not None:
        edit_site(site, {"setback_m": request["building_setback"]})
    ring = (site.get("footprint") or {}).get("ring_m")
    polygon = valid_ring(ring) if ring else None
    footprint_area = polygon.area if polygon is not None else None
    pending = site.get("pending_footprint_m")
    geometry = dict(footprint_area_m2=round(footprint_area, 2) if footprint_area else None,
                    pending_footprint_area_m2=round(valid_ring(pending).area, 2) if pending else None,
                    redline_available=bool((site.get("redline") or {}).get("ring_m")), example_ignored=example)
    if polygon is not None:
        summary = boundary_from({"boundary": ring})["summary"]
        geometry.update(span_m=summary["span_m"], shape=summary["shape"],
                        entrance_selected=request.get("entrance_edge") is not None)
    geometry.update(site_context({"floor": draft}))
    return geometry, footprint_area


def empty_draft():
    return dict(schema_version=VERSION, source={"name": "对话编制的首层需求草稿"},
                project=dict(floor="首层", hospital_type=None, location=None, beds=None, departments=[], facts=[]),
                site=dict(redline=None, footprint=None, entries=[]), departments=[], spaces=[], relations=[],
                route_tasks=[], pending=[], design_notes=[], extraction_issues=[], approvals={},
                budget=dict(department_gross_m2=None, net_m2=None, total_m2=None, shared_m2=None),
                cases=dict(status="undecided", options=[], selected=[], gaps=[]),
                standards=dict(status="not_requested", clauses=[], gaps=[]), composed_from_conversation=True)


def input_for_model(request, draft, cases, geometry, *, revising):
    def mask(text):
        return COORDS.sub(MASK, text)

    current = None
    if revising:
        current = {key: draft[key] for key in ("departments", "spaces", "relations", "route_tasks", "pending", "budget")}
        current["project"] = {key: draft["project"].get(key) for key in ("floor", "hospital_type", "location", "beds")}
        current["links"] = draft.get("design_links", (draft.get("capacity_study") or {}).get("links", []))
        current["entries"] = [{"id": row["id"], "name": row["name"]} for row in draft["site"]["entries"]]
        current["area_account"] = draft.get("area_account")
        current["standards"] = standard_evidence(draft.get("standards") or {})
        current["case_selection"] = {k: draft["cases"].get(k) for k in ("status", "selected")}
        current["retired_ids"] = draft.get("retired_ids", {})
        current["conditions"] = [mask(row["text"]) for row in draft["design_notes"] if row.get("text")]
    materials = {key: request[key] for key in SOURCE_LABELS if request.get(key)}
    if "brief" in materials:
        materials["brief"] = mask(materials["brief"])
    if "research" in materials:
        materials["research"] = {key: value for key, value in materials["research"].items() if key != "cases"}
    previous = {f"user-{index}": mask(message) for index, message in enumerate(request.get("previous_user_requests", []), 1)}
    return dict(message=mask(request["message"]), previous_user_requests=previous, materials=materials,
                project_task=request.get("project_task") or {},
                assignment=request.get("assignment") or {},
                cases=[{key: row.get(key) for key in ("id", "name", "highlight", "applicability")} for row in cases.values()],
                geometry=geometry, functional_zones=ZONES, current=current,
                provisional_quantities=draft.get("composed_from_conversation") is True)


def rows(raw, key):
    items = raw.get(key, [])
    if not isinstance(items, list) or len(items) > 200 or any(not isinstance(row, dict) for row in items):
        raise DesignError(f"{key} 须为有效的条目列表。")
    return items


class FloorEditValidationError(DesignError):
    """The proposed edits could not be validated against the saved draft."""


def basis_for(row, data, cases):
    basis = row.get("basis")
    if not isinstance(basis, dict):
        raise DesignError("每项增删改须说明来源和理由。")
    kind = required_text(basis, "kind", 20)
    reason = required_text(basis, "reason", 400)
    if kind == "assumption":
        return dict(kind=kind, label=KINDS[kind], reason=reason)
    try:
        ref = required_text(basis, "ref", 80)
    except DesignError as error:
        item = row.get("name") or row.get("id") or "当前条目"
        raise DesignError(f"「{item}」的 {kind} 依据缺少有效 ref。user 须填 message 或历史消息键，"
                          "material 须填现有资料键，case 须填案例 id 并附原文 quote。") from error
    if kind == "user" and ref.startswith("previous_user_requests."):
        key = ref.removeprefix("previous_user_requests.")
        if key in data["previous_user_requests"]:
            ref = key
    if kind == "case" and ref in cases:
        case = cases[ref]
        quote = required_text(basis, "quote", 220)
        if quote not in case["highlight"]:
            raise DesignError("案例引用须逐字摘自该案例的做法说明。")
        return dict(kind=kind, ref=ref, label=f"案例启发 · {case['name']}", reason=reason,
                    case_name=case["name"], url=case.get("url"), quote=quote)
    if kind == "user" and (ref == "message" or ref in data["previous_user_requests"]):
        return dict(kind=kind, ref=ref, label=KINDS[kind], reason=reason,
                    quote=data["message"] if ref == "message" else data["previous_user_requests"][ref])
    if kind == "material" and ref in data["materials"]:
        return dict(kind=kind, ref=ref, label=SOURCE_LABELS[ref], reason=reason)
    item = row.get("name") or row.get("question") or row.get("id") or "当前条目"
    references = {"user": ["message", *data["previous_user_requests"]], "material": list(data["materials"]),
                  "case": list(cases)}.get(kind, [])
    raise DesignError(f"「{item}」的来源 {kind}/{ref} 无效。该类可用来源：{', '.join(references) or '无'}。"
                      "只有暂定设计可以使用 assumption。")


def area(row, field):
    value = row.get(field)
    if type(value) not in (int, float) or not 0.00001 <= value <= 10_000_000:
        raise DesignError(f"{field} 须为合理的正数面积（m²）。")
    return round(value, 5)


def edit_schedule(raw, draft, key, data, cases, changes):
    items = {row["id"]: row for row in draft[key]}
    if len(items) != len(draft[key]):
        raise DesignError("原草稿有重复编号，请先核对清单。")
    retired = set(draft.get("retired_ids", {}).get(key, []))
    space = key == "spaces"
    category = "空间" if space else "功能分区"
    edits = set()
    fields = ("name", "department", "functional_zone", "count", "target_net_m2") if space else ("name", "gross_m2")
    for row in rows(raw, key):
        code = required_text(row, "id", 40)
        old = items.get(code)
        if code in edits or (old is None and (code in retired or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,31}", code))):
            raise DesignError(f"{category}编号 {code} 重复、已删除或格式无效。")
        edits.add(code)
        fields_to_apply = {}
        for field in fields:
            if old is not None and field not in row:
                continue
            if field in ("name", "department"):
                fields_to_apply[field] = required_text(row, field, 120)
            elif field == "functional_zone":
                if row.get(field) not in ZONES:
                    raise DesignError(f"{code} 请按用途从七类一级功能分区中选择 functional_zone。")
                fields_to_apply[field] = row[field]
            elif field == "count":
                count = row.get(field)
                if count is not None and (type(count) is not int or not 1 <= count <= 1000):
                    raise DesignError(f"{code} 的数量须为正整数。")
                name = row.get("name") or (old or {}).get("name")
                fields_to_apply[field] = (count if old and old["count"] is not None else
                                          documented_count(name, count, data))
            else:
                fields_to_apply[field] = area(row, field)
        basis = basis_for(row, data, cases)
        before = {field: old.get(field) for field, value in fields_to_apply.items() if old.get(field) != value} if old else {}
        if old is not None and not before:
            continue
        after = {field: fields_to_apply[field] for field in (before if old else fields_to_apply)}
        updated = dict(old or {"id": code, "source": basis["label"]}, **fields_to_apply)
        if not old or after.keys() & {"name", "department"}:
            updated["composition_basis"] = basis
        if old and "functional_zone" in after:
            updated["zone_basis"] = basis
        change = dict(operation="修改" if old else "新增", category=category, id=code, name=updated["name"],
                      before=before, after=after, basis=basis)
        if after.keys() & {"count", "target_net_m2", "gross_m2"}:
            area_basis = (basis_for({"basis": row["area_basis"]}, data, cases) if "area_basis" in row else
                          dict(kind="assumption", label=KINDS["assumption"], reason="本次数量或面积暂定，待建筑师核对。"))
            if area_basis["kind"] == "case":
                raise DesignError("案例仅作启发，项目数量及面积仍须按项目资料或暂定值记录。")
            if area_basis.get("ref") == "exploratory_topology":
                raise DesignError("探索图谱用于推敲空间关系，数量及面积请使用项目资料或标明暂定。")
            updated["composition_area_basis"] = change["area_basis"] = area_basis
            if old:
                previous_fields = ("count", "target_net_m2") if space else ("gross_m2", "net_m2")
                updated.setdefault("brief_values", {field: old[field] for field in previous_fields})
        items[code] = updated
        changes.append(change)
    for row in rows(raw, "remove_" + key):
        code = required_text(row, "id", 40)
        if code in edits or code not in items:
            raise DesignError(f"无法删除{category} {code}，请核对编号及本轮的其他改动。")
        basis = basis_for(row, data, cases)
        old = items.pop(code)
        draft.setdefault("retired_ids", {}).setdefault(key, []).append(code)
        changes.append(dict(operation="删除", category=category, id=code, name=old["name"], basis=basis))
    draft[key] = list(items.values())


def edit_routes(raw, draft, data, cases, changes):
    routes = {row["name"]: row for row in draft["route_tasks"]}
    space_ids = {row["id"] for row in draft["spaces"]}
    entry_ids = {row["id"] for row in draft["site"]["entries"]}
    edits = set()
    for row in rows(raw, "routes"):
        name = required_text(row, "name", 120)
        if name in edits:
            raise DesignError(f"流线「{name}」在本轮重复。")
        edits.add(name)
        basis = basis_for(row, data, cases)
        instructions = required_text(row, "instructions", 700)
        paths = candidate_paths(row.get("paths"), space_ids, entry_ids)
        if not paths or any(len(path["steps"]) < 2 for path in paths):
            raise DesignError("主要流线须有至少两个有序步骤。")
        old = routes.get(name)
        if old and (old.get("instructions"), old.get("paths")) == (instructions, paths):
            continue
        routes[name] = dict(old or {}, name=name, instructions=instructions, paths=paths, composition_basis=basis,
                            source=old["source"] if old else basis["label"], binding_status="candidate_stages")
        changes.append(dict(operation="修改" if old else "新增", category="流线", name=name, basis=basis))
    for row in rows(raw, "remove_routes"):
        name = required_text(row, "name", 120)
        if name in edits or name not in routes:
            raise DesignError(f"无法删除流线「{name}」，请核对名称及本轮的其他改动。")
        del routes[name]
        changes.append(dict(operation="删除", category="流线", name=name, basis=basis_for(row, data, cases)))
    draft["route_tasks"] = list(routes.values())


def verify_inventory(draft, removed):
    allocated = {space["department"] for space in draft["spaces"]}
    if not allocated or allocated != {row["id"] for row in draft["departments"]}:
        raise DesignError("每个功能分区须有空间，所有空间须分配给现有分区。")
    if not draft["route_tasks"]:
        raise DesignError("首层草稿须包含主要使用流线。")
    for relation in draft["relations"]:
        if any(removed.intersection(item["targets"]) for item in relation["items"]):
            raise DesignError("待删除空间仍被任务书的空间关系引用，请保留编号并列为待确认。")
    for route in draft["route_tasks"]:
        steps = [route.get("accessibility_targets", {})] + [step for path in route.get("paths", []) for step in path["steps"]]
        if any(removed.intersection(step.get("candidate_space_ids", [])) for step in steps):
            raise DesignError(f"流线「{route['name']}」仍引用待删除空间，请一并修订该流线。")


def update_pending(raw, draft, data, cases, changes):
    pending = draft["pending"]
    questions = {row["question"] for row in pending}
    resolved = set()
    for row in rows(raw, "resolved"):
        question = required_text(row, "question", 500)
        basis = basis_for(row, data, cases)
        if question not in questions or question in resolved or basis["kind"] not in {"user", "material"}:
            raise DesignError(f"无法关闭「{question}」。resolved.question 须逐字匹配 current.pending 的一项，"
                              "每项只关闭一次，basis 须为 user 或 material。未能对应的事项继续保留。")
        resolved.add(question)
        changes.append(dict(operation="解决", category="待确认事项", name=question, basis=basis))
    pending = [row for row in pending if row["question"] not in resolved]
    for row in rows(raw, "pending"):
        question = required_text(row, "question", 250)
        impact = required_text(row, "impact", 250)
        if question in resolved:
            raise DesignError("同一事项不能在本轮同时解决和提出。")
        if question in questions:
            continue
        questions.add(question)
        pending.append(dict(owner="建筑师", question=question, impact=impact, source="需求分析"))
        changes.append(dict(operation="新增", category="待确认事项", name=question,
                            basis=dict(kind="assumption", label="待确认", reason=impact)))
    draft["pending"] = pending


def add_conditions(raw, draft, data, cases, changes):
    known = {row["text"] for row in draft["design_notes"]}
    for row in rows(raw, "conditions"):
        note = required_text(row, "text", 600)
        if note in known:
            continue
        known.add(note)
        basis = basis_for(row, data, cases)
        draft["design_notes"].append(dict(text=note, source=basis["label"], composition_basis=basis))
        changes.append(dict(operation="新增", category="项目条件", name=note, basis=basis))


def update_budget(raw, draft, data, cases, measured, changes):
    budget = draft["budget"]
    if "total_m2" in raw:
        if measured or not draft.get("composed_from_conversation"):
            raise DesignError("保留实测或任务书的首层总建面，模型无需填写 total_m2。")
        total = area(raw, "total_m2")
        basis = basis_for({"basis": raw.get("total_basis")}, data, cases)
        if basis["kind"] not in ("user", "material", "assumption"):
            raise DesignError("首层面积目标须来自项目依据，或标明估算假设。")
        if (limit := data["geometry"].get("buildable_area_m2")) and total > limit + .01:
            raise DesignError(f"首层面积目标 {total:g} m² 超过可建范围 {limit:g} m²。")
        if total != budget["total_m2"]:
            changes.append(dict(operation="修改" if budget["total_m2"] else "新增", category="面积目标", name="首层总建面",
                                before={"total_m2": budget["total_m2"]}, after={"total_m2": total}, basis=basis))
            draft["total_area_basis"] = basis
        budget["total_m2"] = total
    if not draft.get("composed_from_conversation"):
        return
    if measured:
        budget["total_m2"] = round(measured, 5)
        draft["total_area_basis"] = dict(kind="measurement", label="Rhino 建筑外轮廓")
    update_composed_budget(draft)


def validate_edit_scope(changes, scope):
    if not scope:
        return
    for change in changes:
        category = change["category"]
        if (category in {"功能分区", "面积目标"} or
                category == "空间" and change["id"] not in scope.get("space_ids", []) or
                category == "流线" and change["name"] not in scope.get("routes", [])):
            raise DesignError(f"{category}「{change['name']}」超出本次局部修改范围，请省略这一项。")
        if category == "空间" and "fields" in scope and set(change.get("after", {})) - set(scope["fields"]):
            raise DesignError(f"空间「{change['name']}」包含未经委托的修改字段。")
        if "fields" in scope and (category != "空间" or change.get("operation", "修改") != "修改"):
            raise DesignError("本次委派只调整指定空间的数值，请保留原有配置。")


def update_links(raw, draft, changes):
    ids = {row["id"] for row in draft["spaces"]}
    previous = draft.get("design_links", (draft.get("capacity_study") or {}).get("links", []))
    value = raw.get("links", [link for link in previous if set(link[:2]) <= ids])
    if not isinstance(value, list) or len(value) > 50 or any(
            not isinstance(link, list) or len(link) != 4 or
            not all(isinstance(field, str) and field.strip() for field in link) or
            link[0] == link[1] or not set(link[:2]) <= ids or
            link[2] not in {"direct", "adjacent", "separate"} for link in value):
        raise DesignError("空间关系建议须指向两个有效空间，说明关系类型及理由。")
    links = list(dict.fromkeys((left, right, kind, reason[:300]) for left, right, kind, reason in value))
    links = [list(link) for link in links]
    if previous != links:
        changes.append(dict(operation="修改", category="空间关系", name="概念关系建议", before={"links": previous},
                            after={"links": links}, basis=dict(kind="assumption", label="概念设计建议")))
        draft["design_links"] = links


def apply_edits(raw, draft, data, cases, measured):
    if raw.keys() - EDIT_FIELDS:
        raise DesignError("请按约定字段返回本轮改动。")
    changes = []
    original_ids = {space["id"] for space in draft["spaces"]}
    edit_schedule(raw, draft, "departments", data, cases, changes)
    edit_schedule(raw, draft, "spaces", data, cases, changes)
    edit_routes(raw, draft, data, cases, changes)
    update_links(raw, draft, changes)
    verify_inventory(draft, original_ids - {space["id"] for space in draft["spaces"]})
    add_conditions(raw, draft, data, cases, changes)
    update_pending(raw, draft, data, cases, changes)
    update_budget(raw, draft, data, cases, measured, changes)
    validate_edit_scope(changes, data.get("assignment"))
    draft["project"]["departments"] = [row["name"] for row in draft["departments"]]
    if changes:
        draft["approvals"].pop("release", None)
        draft["composition_changes"] = changes
    return refresh(draft), changes


def compose_floor(config, request, *, note=None):
    revising = request["action"] == "revise_floor"
    current = request.get("current_draft")
    if revising and (not isinstance(current, dict) or current.get("schema_version") != VERSION):
        raise DesignError("请打开有效的首层需求草稿后再补全。")
    if not revising and current is not None:
        raise DesignError("已有首层草稿，请在当前草稿上继续补全。")
    draft = deepcopy(current) if revising else empty_draft()
    if not revising:
        project = (request.get("research") or {}).get("project") or {}
        for key in ("hospital_type", "scale", "location", "construction"):
            if project.get(key):
                draft["project"][key] = project[key]
        scale = capacity(project.get("scale"))
        if scale and scale[1] == "床" and int(scale[0]) == scale[0]:
            draft["project"]["beds"] = int(scale[0])
    change_facts = {k: v for k, v in active_values(request).items() if draft["project"].get(k) != v}
    if change_facts:
        draft["project"].update(change_facts)
        if "entry_requirement" in change_facts:
            draft["project"]["entry_requirement_basis"] = fingerprint(draft["site"].get("entries", []))
        for approval in ("release", "standards"):
            draft["approvals"].pop(approval, None)
        draft["standards"].pop("choices", None)
    try:
        if revising:
            refresh(draft)
        geometry, measured = with_site(draft, request)
        if not revising and request.get("site_entry_selection"):
            apply_site_entries(draft, request["site_entry_selection"],
                               [{"user": text} for text in request.get("previous_user_requests", [])])
        limit = geometry.get("buildable_area_m2")
        scale = scale_from_request(request) or draft.get("construction_scale")
        if scale and limit and measured is None and draft.get("composed_from_conversation"):
            scale = allocate_scale(scale, limit)
            gross = floor_area(scale, limit)
            geometry.update(construction_scale=scale, first_floor_budget_m2=gross)
            draft["construction_scale"] = scale
            draft["budget"]["total_m2"] = gross
            draft["total_area_basis"] = dict(kind="assumption" if scale.get("allocation_note") else "user",
                                            label=scale.get("allocation_note") or "按建设规模核算首层预算")
        cases = case_inventory(draft, request)
        data = input_for_model(request, draft, cases, geometry, revising=revising)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise DesignError("首层需求资料缺少字段或字段类型有误。") from exc
    decision = request.get("answered_decision") or {}
    if revising and (scope := single_row_scope(request)):
        data["assignment"] = scope
    if draft != current:
        draft["approvals"].pop("release", None)
    outline = not revising and request.get("exploratory_outline") is True
    task = OUTLINE if outline else COMPOSE_FLOOR
    if outline:
        for case in data["cases"]:
            case["highlight"] = (case.get("highlight") or "")[:200]
        excerpts = {c["id"]: c["highlight"] for c in data["cases"]}
    if data["assignment"]:
        task += "\n\n" + LIMIT_FLOOR_EDIT
    instruction = build_prompt(task)
    for attempt in range(2):
        try:
            raw = (stream_object(config, instruction, data) if outline else
                   ask_json(config, instruction, data, structured_brief=True))
        except (InvalidModelJSON, ModelConnectionError) as error:
            feedback = str(error)
        else:
            try:
                edits = expand_outline(raw, excerpts) if outline else raw
                updated, changes = apply_edits(edits, deepcopy(draft), data, cases, measured)
                if "first_floor_budget_m2" in geometry and abs(updated["budget"]["total_m2"] - gross) > .01:
                    raise DesignError(f"首层预算已按建设规模核算为 {gross:g} m²，请保留并在预算内安排清单。")
                if revising and (fields := data["assignment"].get("fields")):
                    code = data["assignment"]["space_ids"][0]
                    before = next(row for row in current["spaces"] if row["id"] == code)
                    after = next(row for row in updated["spaces"] if row["id"] == code)
                    edit = next((row for row in edits.get("spaces", []) if row.get("id") == code), {})
                    verify_values(dict(message=request["message"], original_request=decision.get("request") or request["message"], decision=decision),
                                  before, {k: after[k] for k in fields}, edit.get("operations", {}))
                if change_facts:
                    changes.append(dict(operation="修改", category="项目条件", name="建筑师更正", before={},
                                        after={}, basis=dict(kind="user", label="建筑师原话",
                                        reason="、".join(change_facts.values()))))
                    updated["composition_changes"] = changes
                if revising and not changes:
                    return deepcopy(current), []
                limit = geometry.get("buildable_area_m2")
                if outline and attempt == 0 and limit and updated["area_account"]["department_gross_m2"] > limit + .01:
                    raise DesignError(f"本版部门合计超过退线内的 {limit:g} m²。请复核暂定的首层配置、保留交通余量；"
                                      "用户已确定的需求保留并标明冲突。")
                return updated, changes
            except UnresolvedValue:
                raise
            except DesignError as error:
                feedback = str(error)
        if attempt == 0:
            data["validation_feedback"] = feedback
            if note:
                note("初稿有一项需要重新核对。我会按校验反馈修正后再提交。")
    raise FloorEditValidationError(f"首层需求草稿未通过校验：{feedback}")
