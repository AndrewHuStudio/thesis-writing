"""Summarize validated changes returned by the floor specialist."""

from domain.topology_coordination import exploratory_evidence, requirements_feedback
from orchestration.task_state import specialist_context


def prepare_floor_requirements(action, state, history):
    fields = ("boundary", "building_footprint", "building_setback", "site_redline", "site_entry_selection", "explicit_boundary_roles", "entrance_edge",
              "entrance_point", "example_boundary", "brief", "analysis", "research", "case_report", "program",
              "answered_decision", "assignment", "construction_scale")
    task = specialist_context(state.get("_task") or state.get("task_state") or {})
    requests = list(dict.fromkeys([*task.get("user_inputs", []), *(turn["user"] for turn in history if "user" in turn)]))
    requests.extend(decision["answer"] for decision in task.get("decisions", []) if decision.get("answer") and
                    decision["answer"] not in requests)
    return dict(action=action, message=state["message"], current_draft=state.get("floor"),
                project_task=task,
                topology_review=requirements_feedback(state) if action == "revise_floor" else {},
                exploratory_topology=exploratory_evidence(state) if action == "revise_floor" else {},
                previous_user_requests=requests[-24:],
                **{key: state[key] for key in fields if state.get(key) is not None})


def floor_result_message(action, facts):
    changes = facts["changes"]
    summary = (f"{facts['department_count']} 个部门、{facts['space_count']} 项空间和 {facts['route_count']} 条主要流线。"
               f"清单净面积合计 {facts['area_account']['scheduled_net_m2']:g} m²。")
    if facts["area_account"].get("incomplete_spaces"):
        summary = summary.replace("清单净面积合计", "已明确数量和面积的条目小计")
    sections = [("已编制首层需求草稿，包含" + summary) if action == "propose_floor" else
                ("已更新同一份首层草稿，现有" + summary if changes else "本轮没有需要写入原稿的清单或流线改动。")]
    estimate = facts["area_account"].get("capacity_estimate")
    if estimate:
        options = facts.get("capacity_options") or []
        if options:
            sections.append("可比较的容量方案：" + "；".join(f"{o['name']}约 {o['assumed_gross_m2']:g} m²，{o['scope']}" for o in options))
        sections.append(f"本版按 {estimate['assumed_gross_m2']:g} m² 试算，实际首层建面待定。"
                        f"部门内部交通及构造 {estimate['department_internal_m2']:g} m²，"
                        f"公共交通 {estimate['common_circulation_m2']:g} m²，公共墙体 {estimate['shared_walls_m2']:g} m²，"
                        f"机动 {estimate['reserve_m2']:g} m²。")
    cases = [change for change in changes if change["basis"]["kind"] == "case"]
    if cases:
        if action == "propose_floor":
            sections.append("**案例在这版草稿中的用法**\n\n" + "\n".join(
                f"- {row['name']}参考了《{row['basis']['case_name']}》。{row['basis']['reason']}" for row in cases))
    if action == "revise_floor" and changes:
        fields = {"name": ("名称", ""), "department": ("科室", ""), "functional_zone": ("功能分区", ""), "count": ("数量", " 处"),
                  "target_net_m2": ("单处净面积", " m²"), "gross_m2": ("分区建面", " m²"), "total_m2": ("首层建面", " m²")}
        edits = []
        for row in changes:
            title = f"{row['operation']}{row['category']}「{row['name']}」"
            if row.get("id"):
                title += f"（{row['id']}）"
            before, after = row.get("before", {}), row.get("after", {})
            values = []
            for key, value in after.items():
                label, unit = fields[key]
                previous = f"{before[key]}{unit} → " if before.get(key) is not None else ""
                values.append(f"{label} {previous}{value}{unit}" if value is not None else f"{label} 待定")
            details = "，" + "、".join(values) if values else ""
            edits.append(f"- {title}{details}。{row['basis']['label']}。{row['basis']['reason']}")
        sections.append("**本轮改动**\n\n" + "\n".join(edits))
    if facts["pending"]:
        sections.append(f"**待确认**　{facts['pending'][0]['question']}")
    if facts["area_account"]["issues"]:
        sections.append("**面积核对**　" + facts["area_account"]["issues"][0])
    return "\n\n".join(sections)
