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
