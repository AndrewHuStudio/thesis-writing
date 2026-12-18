"""Independent geometry, movement, use and adjustable experimental preferences."""

from math import sqrt

from shapely.errors import GEOSException

from .review_geometry import geometry
from .review_quality import quality
from .review_routes import tours


def weighted(terms):
    available = [(value, weight) for value, weight in terms if value is not None]
    if available:
        return sum(v * w for v, w in available) / sum(w for _, w in available)


def score(m):
    """Cost within the same commission only. Unsupported scenarios never become zero-length trips."""
    patient = weighted(
        [
            (m["patient_m"], 25),
            (m["patient_max_m"], 20),
            (m["extended_m"], 20),
            (m["exam_m"], 10),
            (m["full_m"], 25),
        ]
    )
    staff = weighted([(m["staff_m"], 65), (m["station_m"], 35)])
    delivery = weighted([(m["delivery_m"], 40), (m["clean_m"], 30), (m["waste_m"], 30)])
    scale = sqrt(m["footprint_m2"])
    if staff is not None:
        staff += scale * (0.8 * m["staff_wait"] + 0.4 * m["staff_lobby"]) / m["staff_count"]
    if delivery is not None:
        delivery += scale * (
            0.4 * m["clean_soiled_common_entry"]
            + 0.5 * m["delivery_wait"] / m["delivery_count"]
            + 0.3 * m["waste_public"] / max(1, m["waste_count"])
        )
        if m["clean_soiled_overlap_m"] is not None:
            delivery += 0.5 * m["clean_soiled_overlap_m"]
    space = (
        m["traffic_share"]
        + 0.4 * (1 - m["compact"])
        + 0.6 * (1 - m["same_wait"] / m["clinics"])
        + 0.6 * (1 - m["exposed"] / m["clinics"])
        + 0.8 * (not m["lobby_usable"])
        + 0.5 * len(m["closed_stations"]) / max(1, m["stations"])
        + 0.2 * m["row6"]
        + 0.2 * m["repeated"]
        + 0.3 * m["slit8"] / m["footprint_m2"]
        + 0.2 * len(m["unverified_fixtures"]) / m["rooms"]
    )
    if m["prior_gap"] is not None:
        space += 0.4 * m["prior_gap"]
    space = scale * space + m["approach_m"] / m["entries"] + 0.5 * m["near"]
    values = {"patient": patient, "staff": staff, "delivery": delivery, "space": space}
    m["objectives"] = {k: round(x, 5) if x is not None else None for k, x in values.items()}
    m["design_cost"] = round(weighted([(patient, 35), (staff, 22), (delivery, 18), (space, 25)]), 5)


def advice(metrics, routes, issues):
    result = []

    def warn(role, issue, affected, evidence, action, severity="warning"):
        result.append(
            {
                "role": role,
                "issue": issue,
                "severity": severity,
                "affected": list(affected),
                "evidence": evidence,
                "action": action,
            }
        )

    for detail in issues:
        code, _, affected = detail.partition(":")
        if code in {"missing_schedule", "area_range", "missing_space", "missing_hall", "seats"}:
            role, action = "Analyst", "核对委托、数量和面积或席位下限，保留已确认值。"
        elif (
            "unreachable" in code
            or "assignment" in code
            or code in {"first_space", "bypass", "ambiguous_primary", "missing_patient_entrance"}
        ):
            role, action = "Topology", "检查指定入口、必经厅、服务分区和可通行门的权限，逐段复验。"
        else:
            role, action = "Layout", "检查图中对应实体、开口及可用净空，按同一委托复算。"
        warn(role, code, affected.split("/") if affected else [], detail, action, "error")
    if issues:
        return result
    m = metrics
    if not m["lobby_usable"]:
        warn(
            "Topology",
            "arrival_services",
            [m["main_id"]],
            {k: m[k] for k in ("main_first", "lobby_short", "lobby_info", "lobby_services", "lobby_links")},
            "从主入口核对门斗、接待集散、导询、自助点、挂号取药窗口与分流界面。",
        )
    if m["closed_stations"]:
        warn(
            "Layout",
            "station_interface",
            m["closed_stations"],
            m["open_stations"],
            "复核分诊台与本科候诊的开敞界面、工位布置和工作人员路径。",
        )
    if m["unverified_fixtures"]:
        warn(
            "Layout",
            "fixtures",
            m["unverified_fixtures"],
            len(m["unverified_fixtures"]),
            "核实工位、设备和操作平台占位，设备型号与实际净空需另核。",
        )
    if m["staff_wait"]:
        warn(
            "Topology",
            "staff_wait",
            [
                t["target"]
                for t in routes["staff"]
                if set(t["rooms"]) & {r["stops"][1] for r in routes["patient"]}
            ],
            m["staff_wait"],
            "比较接入后场或局部医护门后的候诊穿越与绕行代价。",
        )
    if m["clean_soiled_spaces"] or m["clean_soiled_common_entry"]:
        warn(
            "Topology",
            "supply_waste",
            m["clean_soiled_spaces"],
            {"same_entry": m["clean_soiled_common_entry"], "overlap_m": m["clean_soiled_overlap_m"]},
            "核对物资接收和污物外运的共享段，优先试排独立外门和后场路径。",
        )
    if m["waste_public"]:
        warn(
            "Topology",
            "waste_public",
            [t["target"] for t in routes["waste"]],
            m["waste_public"],
            "核对经过公共大厅或分科候诊的污物路径，优先调整暂存点与出口。",
        )
    if m["patient_max_m"] > 1.5 * m["patient_m"]:
        worst = max(routes["patient"], key=lambda t: t["length_m"])
        warn(
            "Topology",
            "long_visit",
            [worst["target"]],
            {"median": m["patient_m"], "worst": m["patient_max_m"]},
            "尝试缩短最远诊室至入口的路径，复核挂号、检查和取药全程。",
        )
    return result


def audit(case, plan):
    """A failed geometric preflight blocks all downstream journey and score claims."""
    issues = []
    metrics, starts, routes, reference = {}, {}, {}, {}
    try:
        metrics, starts = geometry(case, plan, issues)
        if not issues:
            rooms = {r["id"]: r for r in plan["rooms"]}
            if not metrics["clinics"]:
                issues.append("missing_consultation")
            else:
                values, routes = tours(
                    case["project"], rooms, plan["doors"], plan["furniture"], starts, issues
                )
                metrics.update(values)
                if not issues:
                    reference = quality(case, plan, rooms, metrics, routes, starts)
                    if metrics["missing_windows"]:
                        issues.extend("missing_window:" + k for k in metrics["missing_windows"])
                    else:
                        score(metrics)
    except (KeyError, IndexError, TypeError, ValueError, GEOSException, OverflowError) as exc:
        issues.append(f"invalid_geometry:{type(exc).__name__}:{exc}")
    issues = sorted(set(issues))
    feedback = advice(metrics, routes, issues)
    return {
        "ok": not issues,
        "issues": issues,
        "metrics": metrics,
        "routes": routes,
        "entries": starts,
        "feedback": feedback,
        "reference": reference,
    }


def rank(reports):
    """Pareto peel over comparable costs; retain trade-offs before applying preference weights."""
    pending = {i: r["metrics"] for i, r in enumerate(reports) if r["ok"]}

    def dominates(a, b):
        left = pending[a]["objectives"]
        right = pending[b]["objectives"]
        pairs = [(left[k], right[k]) for k in left if left[k] is not None and right[k] is not None]
        return all(v <= w for v, w in pairs) and any(v < w for v, w in pairs)

    result = []
    while pending:
        frontier = [i for i in pending if not any(dominates(j, i) for j in pending)]
        if not frontier:
            raise ValueError("Incomparable commissions with inconsistent route coverage")
        for i in sorted(frontier, key=lambda j: (pending[j]["design_cost"], j)):
            result.append(i)
            pending.pop(i)
    return result
