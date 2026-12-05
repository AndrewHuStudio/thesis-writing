"""Validate single-zone generation input and package its reviewed result."""

from domain.inputs import DesignError, boundary_from, validate_program
from domain.construction_scale import room_budget, scale_from_request
from domain.site_layout import placement
from domain.topology_coordination import model_summary
from domain.topology_graph import generation_program
from orchestration.workflow import result_from
from tools.topology_handoff import confirmed_projection


def boundary_with_reference(source, design_boundary):
    boundary = boundary_from(source)
    if isinstance(design_boundary, dict) and design_boundary.get("boundary") == source.get("boundary"):
        boundary["brief_reference"] = {key: design_boundary[key] for key in
            ("scope", "coordinate_frame", "evidence") if key in design_boundary}
    return boundary


def generation_input(source, program, vocabulary):
    design_boundary = source.get("design_boundary")
    checked = validate_program(program, vocabulary["types"])
    if not any(source.get(key) for key in ("boundary", "site_redline", "building_setback")):
        design_boundary = design_boundary or program.get("design_boundary")
        if isinstance(design_boundary, dict) and design_boundary.get("status") == "ready":
            source = {**source, **design_boundary}
    site = dict(boundary=source.get("boundary"), redline=source.get("site_redline"), setback=source.get("building_setback"))
    if "building_footprint" in source:
        site["fixed_world"] = source["building_footprint"]
    ring, limits = placement(site)
    floor_budget = None
    if "floor_budget" in program:
        budget = program["floor_budget"]
        if (not isinstance(budget, dict) or not isinstance(budget.get("scale"), dict) or
                not {"circulation_allowance_m2", "wall_reserve_m2"} <= budget.keys()):
            raise DesignError("清单面积预算缺少建设规模、交通或墙体机动预留，请核对。")
        if not site["setback"]:
            raise DesignError("当前清单按退线编制，请提供建筑退线后出图。")
        if "construction_scale" in source and any(budget["scale"].get(key) != value
                                                   for key, value in scale_from_request(source).items()):
            raise DesignError("建设规模已改变，请按新预算更新并核对清单。")
        floor_budget = room_budget(budget["scale"], limits, checked["rooms"],
                                   budget["circulation_allowance_m2"], budget["wall_reserve_m2"])
    boundary = boundary_with_reference(source | {"boundary": ring}, design_boundary)
    if site["redline"] or site["setback"]:
        boundary["placement"] = limits | {"redline": site["redline"], "setback": site["setback"]}
    state = dict(boundary=boundary, program=checked, compare_schemes=source.get("compare_schemes") is True)
    graph = source.get("topology")
    if graph is not None:
        review = graph.get("requirements_review") or {}
        choices = review.get("choices") or {}
        if any(choices.get(item["id"]) not in {"adopt", "decline"} for item in review.get("items", [])):
            raise DesignError("请先核对本版拓扑要求，并复核有疑义的必需项。")
        approval = source.get("confirmed_topology")
        if graph.get("design_version") == "plan_topology.v1":
            approved_site = (graph.get("input") or {}).get("site", {})
            if any(site.get(k) != approved_site.get(k) for k in ("redline", "setback")):
                raise DesignError("场地边界已更改，请重新确认拓扑。")
            state["program"], state["topology"] = confirmed_projection(graph, approval, boundary, checked, vocabulary)
        else:
            state["program"] = generation_program(boundary, checked, graph, approval)
            state["topology"] = graph
    if floor_budget:
        state["program"]["floor_budget"] = floor_budget
    return state


def generation_report(source, state):
    result = result_from(state)
    graph = source.get("topology") or {}
    if graph.get("design_version"):
        result["topology"].update(access_gcn=model_summary(graph),
            selected_design={key: graph[key] for key in ("checksum", "revision", "selected")},
            review_items=graph["handoff"]["review_items"])
    return result
