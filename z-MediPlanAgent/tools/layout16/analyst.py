"""Demand, floor assignment and unit programmes. Assumptions are research parameters."""

import json
from copy import deepcopy
from math import sqrt
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from tools.layout10.location import domain
from tools.layout15.program import predict, prepare

from .units import add_units

PRIORITY = {
    "全科": 1.8,
    "急诊": 2,
    "老年医学科": 1.7,
    "骨科": 1.55,
    "儿科": 1.45,
    "内科": 1.25,
    "康复科": 1.4,
    "外科": 1.15,
    "妇产科": 1.15,
    "眼科": 1.1,
    "口腔科": 0.75,
    "皮肤科": 0.85,
}
CANDIDATES = [
    "全科",
    "内科",
    "儿科",
    "骨科",
    "外科",
    "眼科",
    "妇产科",
    "老年医学科",
    "耳鼻喉科",
    "口腔科",
    "皮肤科",
    "神经内科",
    "心内科",
    "康复科",
    "消化内科",
    "中医科",
    "肾内科",
    "泌尿外科",
    "内分泌科",
    "呼吸科",
]


def load_cohort():
    path = ACCEPTANCE / "layout16/cohort.json"
    if path.exists():
        return json.loads(path.read_text("utf8"))
    with ZipFile(ROOT / "../docs/layout/layout16/evidence.zip") as archive:
        return json.loads(archive.read("layout16/cohort.json"))


def normalize(raw):
    raw = deepcopy(raw)
    if "schedule" in raw or "room_area" in raw:
        raise ValueError("Locked room schedules require an explicit layout contract")
    if "project" not in raw:
        if "layout_site" in raw:
            raw["project"] = {
                "layout_site": raw.pop("layout_site"),
                "fixed_objects": raw.pop("fixed_objects", []),
            }
        elif "boundary" in raw:
            raw = {"project": {"layout_site": raw}}
        else:
            raise ValueError("Missing site")
    project = raw["project"]
    project.setdefault("fixed_objects", [])
    site = project["layout_site"]
    site.setdefault("frame", "XY east / north")
    if site.setdefault("units", "m") != "m":
        raise ValueError("Metric coordinates required")
    anchors = site["entrance_anchors"]
    if not anchors:
        raise ValueError("Missing entrance")
    for i, a in enumerate(anchors):
        if type(a) in (list, tuple):
            anchors[i] = a = {"point": list(a)}
        a.setdefault("id", f"gate{i}")
        a.setdefault("role", "patient")
    area = domain(project).area
    if area < 300:
        raise ValueError("Insufficient buildable area")
    inferred = "departments" not in raw
    if inferred:
        count = max(1, round(area / 1710))
        if count > len(CANDIDATES):
            raise ValueError("Supply hospital demand on a campus-scale site")
        raw["departments"] = {
            g: max(3, min(9, round(sqrt(area) / 19) + (i % 3) - 1)) for i, g in enumerate(CANDIDATES[:count])
        }
    depts = raw["departments"]
    if not depts or any(type(v) != int or not 1 <= v <= 12 for v in depts.values()):
        raise ValueError("Provide 1–12 consultation rooms per department")
    n = sum(depts.values())
    raw.setdefault("floors", 1 if n <= 10 else 2 if n < 45 else 3 if n <= 95 else 4)
    if type(raw["floors"]) != int or raw["floors"] < 1:
        raise ValueError("Invalid floor count")
    roles = {a["role"] for a in anchors}
    raw.setdefault("positioning", "general" if n >= 25 else "ambulatory")
    general = raw["positioning"] == "general"
    raw.setdefault("acute", bool({"emergency", "ambulance"} & roles) or (general and n >= 26))
    raw.setdefault("inpatient", "inpatient" in roles or (general and n >= 30))
    raw.setdefault("imaging", n >= 10 or raw["acute"])
    raw.setdefault("lab", n >= 14 or raw["acute"])
    raw.setdefault("pharmacy", n >= 8)
    if (not raw["acute"] and roles & {"emergency", "ambulance"}) or (
        not raw["inpatient"] and "inpatient" in roles
    ):
        raise ValueError("Entrance conflicts with programme")
    raw.setdefault(
        "specialties", {"儿科": "儿保检查", "骨科": "骨科检查", "眼科": "眼底检查", "妇产科": "产前检查"}
    )
    return raw, inferred, area


def allocate(raw, area):
    demands = raw["departments"]
    total = sum(demands.values())
    floors = raw["floors"]
    anchors = raw["project"]["layout_site"]["entrance_anchors"]
    fixed = set(raw.get("ground_required", [])) | {g for a in anchors for g in a.get("groups", [])}
    if not fixed <= demands.keys():
        raise ValueError("Unknown required department")
    cohort = load_cohort()
    sample = "train_" + ("large" if total >= 40 else "medium" if total >= 18 else "small")
    observed = cohort[sample]["shares"]["clinic"][1]
    # A whole-unit budget includes local services and paths, unlike the annotated clinic share.
    share = min(0.65, 0.25 + 0.36 * observed + 0.10 * (not raw["acute"]) + 0.06 * (not raw["inpatient"]))
    available = min(area * 0.53, 1550 + total * 74)
    budget = available * share
    cost = {k: int(240 + 40 * v) for k, v in demands.items()}
    value = {
        g: round(PRIORITY.get(g, 1) * sqrt(n) * float(raw.get("weights", {}).get(g, 1)), 5)
        for g, n in demands.items()
    }
    if floors == 1 or raw.get("scope") == "ground":
        fixed = set(demands)
    if not fixed:
        fixed = {max(value, key=value.get)}
    front = {g for g in demands if g in fixed}
    used = sum(cost[g] for g in front)
    # Select whole departments by mobility benefit under the indicative ground budget.
    states = {0: (0, ())}
    for g in demands:
        if g in fixed:
            continue
        for weight, (reward, keys) in list(states.items()):
            next_weight = weight + cost[g]
            score = reward + value[g]
            if used + next_weight <= budget and score > states.get(next_weight, (-1, ()))[0]:
                states[next_weight] = (score, keys + (g,))
    front.update(max(states.values())[1])
    levels = {str(i): {} for i in range(1, floors + 1)}
    levels["1"] = {g: n for g, n in demands.items() if g in front}
    for g in sorted(demands, key=lambda k: -value[k]):
        if g in front:
            continue

        def penalty(i, g=g):
            existing = levels[str(i)]
            return sum(cost[k] for k in existing) + i * value[g] * 42

        floor = min(range(2, floors + 1), key=penalty)
        levels[str(floor)][g] = demands[g]
    return levels, {
        "available": round(available, 2),
        "clinic_proxy_m2": round(budget, 2),
        "group_cost": cost,
        "benefit": value,
        "mandatory": sorted(fixed),
        "sample": sample,
        "observed_share": observed,
        "assigned_proxy_m2": sum(cost[g] for g in front),
    }


def program(request):
    raw, inferred, area = normalize(request)
    allocation, prior = allocate(raw, area)
    n = sum(raw["departments"].values())
    c = prepare(raw | {"departments": allocation["1"]})
    c.update(vertical=allocation, hospital=raw["departments"], inferred=inferred, allocation=prior, load=n)
    c["centres"] = [{"group": r["group"], "waiting": r["key"]} for r in c["schedule"] if r["kind"] == "hall"]
    c["compact"] = c["compact"] and not (raw["acute"] or raw["inpatient"])
    if not c["compact"]:
        rows = [s for s in c["schedule"] if s["sector"] != "tests" and not s["sector"].startswith("relay")]
        c["schedule"] = rows

        def add(group, sector, use, kind, name, nominal, side=2.7, minimum=None, maximum=None):
            low = minimum or max(side**2, 0.46 * nominal)
            high = maximum or nominal * 1.85
            target, aspect, basis = predict(kind, use, nominal, (low, high, side), 2, True)
            rows.append(
                {
                    "key": f"H{len(rows) + 1:03}",
                    "group": group,
                    "sector": sector,
                    "use": use,
                    "kind": kind,
                    "name": name,
                    "count": 1,
                    "area": target,
                    "desired": target,
                    "min_area": low,
                    "max_area": high,
                    "mindim": side,
                    "adjustable": True,
                    "aspect": aspect,
                    "basis": basis,
                    "minimum_seats": 0,
                }
            )

        add_units(c, add)
    c["brief"].update(
        rooms=sum(r["kind"] != "hall" for r in c["schedule"]),
        net=round(sum(r["area"] for r in c["schedule"]), 3),
    )
    c["brief"]["target_gross"] = round((c["brief"]["net"] + c["project"]["lobby_min"]) / 0.64, 2)
    if c["brief"]["net"] > area:
        raise ValueError("Net demand exceeds buildable area")
    return c
