"""Label existing programme, selected geometry and formal review measurements at their own revisions."""

from collections import Counter

from core.tools import ToolError
from tools.brief_areas import summarize_areas
from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, REPORT
from tools.reviewer.recheck import coverage, shared_distance


def programme_counts(brief):
    case = brief["ground_program"]["case"]
    return dict(**summarize_areas(brief["rooms"]), target_gross_m2=brief["site"]["target_gross_floor_m2"]["value"],
                room_count=case["brief"]["rooms"], department_count=len(case["departments"]),
                departments=case["departments"], project_revision=brief["project_revision"],
                scope="首层任务书。目标建筑面积是估算值，净面积按房间行汇总。房间数扣除独立候诊单元，另列清单行数。")


def floor_counts(floor):
    plan = floor["plan"]
    return dict(sources=floor["sources"], space_count=len(plan["rooms"]),
                consultations=dict(Counter(r["group"] for r in plan["rooms"] if r["kind"] == "consultation")),
                footprint_m2=plan["metrics"].get("footprint_m2"),
                scope="首层选定图。空间对象含交通及候诊，诊室按科室分组。外轮廓占地不代表法定建筑面积。")


def report_counts(report):
    routes = {r["id"]: r for r in report["routes"]}
    indoor = report["indoor"]
    patient = [r for r in routes.values() if r["role"] == "patient"]
    longest = max(patient, key=lambda r: r["indoorM"], default=None)

    def affected(code, role, metric):
        ids = [r for issue in report["issues"] if issue["code"] == code
               for r in issue["routeIds"] if routes[r]["role"] == role]
        sample = indoor.get(role, {}).get("count", 0)
        measured = report["metrics"].get(metric)
        if sample and measured != len(set(ids)):
            raise ToolError("inconsistent_routes", f"Recheck {metric} against current report paths")
        return dict(count=measured if sample else None, sample=sample, role=role, routes=sorted(set(ids)))

    return dict(sources=report["sources"], indoor=indoor, coverage=coverage(report),
                unit="任务按条。室内行程及共线用 m，排除室外接近段。患者按完整任务统计，排除主服务台对照。",
                longest_patient={k: longest[k] for k in ("id", "target", "indoorM")} if longest else None,
                shared_m=shared_distance(report), staff_wait=affected("staff_wait", "staff", "staff_wait"),
                clean_pairs=affected("clean_soiled_contact", "waste", "clean_pairs"),
                not_evaluated=report["not_evaluated"], unverified=report["unverified"],
                limits="共线按角色路径并集计长。几何接触不能判定违规，路径频次不能推断拥堵。")


def indicators(snapshot):
    """Only include active, requested records. No historical or tentative study values."""
    result = {}
    for key, (revision, value, stale) in snapshot.items():
        if stale or not value:
            continue
        if key == BRIEF_KEY and "ground_program" in value:
            row = programme_counts(value)
        elif key == LAYOUT_KEY and value.get("schema_version") == 2:
            row = floor_counts(value)
        elif key == REPORT and value.get("method") == "Layout18/door/1":
            row = report_counts(value)
        else:
            continue
        result[key] = dict(revision=revision, **row)
    return result


def measurement_summary(values):
    """Use the same literal quantities in the final model context and the host's verified text."""
    def area(value):
        return "未核定" if value is None else f"{value} m²"

    lines = []
    if brief := values.get(BRIEF_KEY):
        lines.append(f"首层任务书 r{brief['revision']}，清单 {brief['room_types']} 行，"
                     f"房间 {brief['room_count']} 间（扣除独立候诊单元），科室 {brief['department_count']} 个。"
                     f"净面积 {area(brief['net_m2'])}，目标建筑面积估算 {area(brief['target_gross_m2'])}。")
    if floor := values.get(LAYOUT_KEY):
        offices = "、".join(f"{k} {n} 间" for k, n in floor["consultations"].items())
        lines.append(f"平面 r{floor['revision']}，空间对象 {floor['space_count']} 个（含交通和候诊），"
                     f"首层占地 {area(floor['footprint_m2'])}。诊室按科室统计，{offices or '未列出'}。")
    if report := values.get(REPORT):
        cover = report["coverage"]
        lines.append(f"报告 r{report['revision']} 对应平面 r{report['sources'][LAYOUT_KEY]}。"
                     f"共 {cover['all_tasks']} 条路径任务，含主服务台对照 {cover['main_counter_controls']} 条，"
                     f"非对照 {cover['excluding_controls']} 条。")
        for role, title in (("staff", "医护"), ("logistics", "净物配送"), ("waste", "污物外运")):
            n = report["indoor"].get(role, {}).get("count")
            lines.append(f"{title}任务 {n} 条。" if n else f"{title}任务未评估。")
        if (patient := report["indoor"].get("patient")) and patient["count"]:
            lines.append(f"患者室内完整任务 {patient['count']} 条，排除室外段和对照。均程 {patient['meanM']} m，"
                         f"最长 {patient['maxM']} m（{report['longest_patient']['id']}）。")
        else:
            lines.append("患者室内完整任务未评估。")
        for key, title in (("staff_wait", "穿候诊的医护任务"), ("clean_pairs", "接触净物的污物任务")):
            stat = report[key]
            if stat["count"] is None:
                lines.append(title + "未评估。")
            else:
                lines.append(f"{title} {stat['count']}/{stat['sample']} 条。")
        for item in report["shared_m"]:
            if set(item["roles"]) == {"patient", "staff"} and all(item["tasks_by_role"].values()):
                lines.append(f"全层医患共线 {item['metres']} m。")
        lines.append("几何接触与共线长度须分开看。工艺、拥堵和规范合规需另行核实。")
    return "\n".join(lines)
