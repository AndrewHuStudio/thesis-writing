"""Carry client requirements and explicitly revisable study assumptions separately."""

from copy import deepcopy
from math import ceil, sqrt

from tools.layout10.location import domain
from tools.layout10.routes import ENTRY

# Metric prototypes for fit testing only. These are neither standards nor pixel conversions.
# net m², lower/upper study limits, clear short side, furniture/work activity.
PROFILES = {
    "consultation": (17, 15, 21, 2.95, "医患座席、问诊桌、检查床"),
    "triage": (13, 11, 19, 2.45, "开放工作台、坐席及排队前沿"),
    "treatment": (23, 20, 32, 3.1, "处置床、操作台及床侧工作面"),
    "examination": (24, 20, 34, 3.15, "检查床及设备操作位"),
    "laboratory": (34, 26, 54, 3.3, "检验台及仪器"),
    "imaging": (43, 36, 60, 4.2, "设备及控制台，具体机型待定"),
    "toilet": (11, 9, 16, 2.15, "洁具与洗手盆"),
    "office": (16, 13, 24, 2.6, "医护文书工作"),
    "staff_support": (18, 14, 27, 2.6, "医护休息和更衣"),
    "storage": (12, 10, 18, 2.15, "器材周转货架"),
    "sterile_supply": (13, 11, 20, 2.25, "洁物接收与发放"),
    "waste_handling": (11, 9, 16, 2.15, "分类暂存与外运"),
    "vertical_core": (29, 22, 40, 3.05, "楼梯或电梯及到达平台"),
    "pharmacy": (40, 30, 70, 3.9, "药架、调配台与发药交接"),
    "pharmacy_counter": (18, 16, 30, 3.0, "取药服务窗口及操作台"),
    "registration": (21, 17, 36, 3.0, "挂号与收费窗口"),
    "hall": (38, 20, 120, 3.9, "候诊座席、陪同及通行余量"),
}


def evidence(use_priors):
    if not use_priors:
        return {}
    from .priors import load

    return load()


def dimensions(kind, refs, base=None):
    typical, low, high, short, activity = PROFILES[kind]
    desired = base or typical
    data = refs.get("rooms", {}).get(kind, {})
    ratio = data.get("area")
    # The focal diagnostic type has its own equipment allowance. A counter is not a waiting zone.
    mass = min(0.36, data.get("plans", 0) / 50) if ratio else 0
    if kind in {"hall", "pharmacy_counter", "vertical_core"}:
        mass = 0
    if mass:
        desired += mass * (17 * ratio - typical)
    area = max(low, min(high, round(desired * 2) / 2))
    measured = data.get("support", {}).get("aspect", [0, 0])[1] >= 5
    aspect = max(0.8, min(1.7, data.get("aspect") or 1.23)) if measured else 1.23
    return {
        "area": area,
        "min_area": low,
        "max_area": high,
        "mindim": short,
        "frontage": round(sqrt(area / aspect), 2),
        "depth": round(sqrt(area * aspect), 2),
        "equipment": activity,
        "basis": {
            "prototype": base or typical,
            "plans": data.get("plans", 0),
            "ratio": ratio,
            "weight": mass,
        },
        "adjustable": True,
    }


def design_rows(case, refs):
    groups = case["departments"]
    if not groups or any(type(n) is not int or n < 1 for n in groups.values()):
        raise ValueError("Provide a positive service load per department")
    rows, units, required = [], [], []
    n = sum(groups.values())

    def add(g, kind, name, count=1, base=None, seats=0):
        key = "s" + str(len(rows) + 1)
        row = dict(
            key=key,
            group=g,
            kind=kind,
            name=name,
            count=count,
            minimum_seats=seats,
            **dimensions(kind, refs, base),
        )
        rows.append(row)
        return key

    public = "综合服务"
    add(public, "registration", "挂号收费", base=17 + 0.45 * n)
    if case.get("pharmacy", True):
        add(public, "pharmacy_counter", "取药窗口", base=16 + 0.25 * n)
        add(public, "pharmacy", "门诊药房", base=32 + 0.66 * n)
        required.append(["门诊药房", "取药窗口"])
    if case.get("floors", 1) > 1:
        add(public, "vertical_core", "公共电梯厅", base=30)
        add(public, "vertical_core", "公共楼梯", base=26)
    for index, (g, size) in enumerate(groups.items()):
        seats = ceil(size * case.get("seats_per_clinic", 1.5))
        hall = add(g, "hall", g + "候诊", base=23 + seats * 2.65, seats=seats)
        key = add(g, "consultation", g + "诊室", size)
        units.append({"hall": f"brief:{hall}:1", "serves": [key], "minimum_seats": seats})
        add(g, "triage", g + "分诊台")
        add(g, "treatment", g + "处置", ceil(size / 8))
        add(g, "toilet", g + "卫生间")
        if n >= 5 or g in case.get("specialties", {}):
            add(g, "examination", case.get("specialties", {}).get(g, g + "检查"))
        if case.get("imaging") and index == 0:
            add(g, "imaging", "影像检查")
        if case.get("lab") and index == len(groups) - 1:
            add(g, "laboratory", "检验室")
        for kind, label in [
            ("waste_handling", "污物暂存"),
            ("staff_support", "医护休息"),
            ("sterile_supply", "洁物间"),
        ]:
            add(g, kind, g + label)
        if size >= 4:
            add(g, "office", g + "医办")
        if size >= 6:
            add(g, "storage", g + "库房")
    case["schedule"] = rows
    case["required"] = case.get("required", []) + required
    case["project"].update(waiting_units=units, minimum_waiting_seats=sum(u["minimum_seats"] for u in units))


def arrivals(case, n):
    project = case["project"]
    site = project["layout_site"]
    roles = {**ENTRY, **project.get("joint_program", {}).get("entrance_roles", {})}
    anchors = site["entrance_anchors"]
    if len({p["id"] for p in anchors}) != len(anchors):
        raise ValueError("Repeated entrance ID")
    for a in anchors:
        a.setdefault("role", roles.get(a["id"]))
        if not a["role"]:
            raise ValueError("Unassigned entrance " + a["id"])
    choices = [a for a in anchors if a["role"] == "patient"]
    primaries = [a for a in choices if a.get("primary")]
    if not choices or len(primaries) > 1:
        raise ValueError("Expected one principal patient entrance")
    main = (primaries or sorted(choices, key=lambda v: (bool(v.get("groups")), v["id"])))[0]
    main["primary"] = True
    available = site.get("optional_anchors", [])
    wants = set(case.get("additional_entries", []))
    if not case.get("entries_locked", False):
        if n >= 6:
            wants.add("staff")
        if n >= 11:
            wants.add("logistics")
        if n >= 16:
            wants.add("waste")
        if n >= 22:
            wants.add("patient")
    for role in sorted(wants):
        options = [v for v in available if role in v["roles"] and v["id"] not in {p["id"] for p in anchors}]
        if not options or sum(a["role"] == role for a in anchors) >= (2 if role == "patient" else 1):
            continue

        def distance(v):
            return sum((u - w) ** 2 for u, w in zip(v["point"], main["point"]))

        pt = max(options, key=distance)
        anchors.append(
            {
                "id": pt["id"],
                "point": pt["point"],
                "role": role,
                "proposed": True,
                "groups": pt.get("groups", []),
            }
        )
    return main


def develop(request, *, use_priors=True):
    case = deepcopy(request)
    project = case["project"]
    refs = evidence(use_priors)
    detailed = "schedule" in case
    if detailed:
        case.setdefault("entries_locked", True)
    if not detailed:
        design_rows(case, refs)
    case.setdefault("required", [])
    rows = case["schedule"]
    clinical = sum(v["count"] for v in rows if v["kind"] == "consultation")
    if not clinical:
        raise ValueError("Missing consultation need")
    arrivals(case, clinical)
    net = sum(v["count"] * v["area"] for v in rows)
    project.setdefault("lobby_min", min(260, 18 + clinical * 3.4))
    case["brief"] = {
        "detailed": detailed,
        "use_priors": use_priors,
        "clinics": clinical,
        "rooms": sum(v["count"] for v in rows if v["kind"] != "hall"),
        "net": net,
        "target_gross": round((net + project["lobby_min"]) / 0.64, 2),
        "buildable": round(domain(project).area, 2),
    }
    if net + project["lobby_min"] >= domain(project).area:
        raise ValueError("Net room and arrival demand exceeds buildable land")
    return case
