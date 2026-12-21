"""An open outpatient brief is expanded once, before land, structural and spatial searches."""

import json
from copy import deepcopy
from functools import lru_cache
from math import ceil
from zipfile import ZipFile

from core.workspace import ACCEPTANCE, ROOT
from tools.layout12.program import arrivals, domain


@lru_cache(maxsize=2)
def profiles():
    path = ACCEPTANCE / "layout15/observations.json"
    archive = ROOT / "../docs/layout/layout15/evidence.zip"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf8"))
    elif archive.exists():
        with ZipFile(archive) as bundle:
            data = json.loads(bundle.read("layout15/observations.json"))
    else:
        raise ValueError("Missing training profiles. Run python -m experiments.layout15.survey")
    for table in ("kinds", "labels"):
        for v in data[table].values():
            if any(data["partition"][pid] != "train" for pid in v["plans"]):
                raise ValueError("Invalid calibration partition")
    return data


def predict(kind, use, load, limits, q, empirical):
    low, high, _ = limits
    base = min(high, max(low, load))
    if not empirical:
        return base, 1.3, {"n": 0, "source": "load", "entry": 0.5, "affinity": {}}
    data = profiles()
    local = data["labels"].get(use, {})
    use_local = local.get("n", 0) >= 4
    ref = local if use_local else data["kinds"][kind]
    # Same-sheet ratios help when there are very few sheets with measured axes.
    proxy = ref["relative"][q] * data["kinds"]["consultation"]["area_m2"][2]
    weight = min(0.7, ref["metric_n"] / (ref["metric_n"] + 10))
    estimate = (1 - weight) * proxy + weight * (ref["area_m2"][q] if weight else proxy)
    # A service window is only part of a full unit. Limit leverage of mixed annotations.
    weight = min(0.55, ref["n"] / (ref["n"] + 20))
    desired = base + weight * (min(1.65 * base, max(0.55 * base, estimate)) - base)
    mix = {
        k: round((ref["adjacent"].get(k, 0) + ref["zone"].get(k, 0)) / ref["n"], 5)
        for k in ref["adjacent"] | ref["zone"]
    }
    return (
        round(max(low, min(high, desired)), 3),
        (ref["aspect"] or [1.3] * 5)[q],
        {
            "source": "labels/" + use if use_local else "kinds/" + kind,
            "n": ref["n"],
            "metric_n": ref["metric_n"],
            "q": data["quantiles"][q],
            "estimate": round(estimate, 3),
            "load": round(load, 3),
            "entry": (ref["entry"] or [0.5] * 5)[2],
            "affinity": mix,
        },
    )


def prepare(raw, empirical=True):
    if "schedule" in raw or "room_area" in raw:
        raise ValueError("Only open departmental commissions supported. Use Layout12 for locked rows.")
    c = deepcopy(raw)
    depts = c.get("departments", {})
    if not depts or any(type(n) != int or n < 1 or n > 12 for n in depts.values()):
        raise ValueError("Require 1–12 consults per clinical unit")
    p = c["project"]
    n = sum(depts.values())
    arrivals(c, n)
    rows = []
    units = []
    required = c.setdefault("required", [])

    def add(group, sector, use, kind, name, load, low, high, side, q=2, seats=0):
        key = f"R{len(rows) + 1:03d}"
        area, aspect, basis = predict(kind, use, load, (low, high, side), q, empirical)
        rows.append(
            {
                "key": key,
                "group": group,
                "sector": sector,
                "use": use,
                "kind": kind,
                "name": name,
                "count": 1,
                "area": area,
                "desired": area,
                "min_area": low,
                "max_area": high,
                "mindim": side,
                "adjustable": True,
                "aspect": aspect,
                "basis": basis,
                "minimum_seats": seats,
            }
        )
        return key

    for i, (g, count) in enumerate(depts.items()):
        special = c.get("specialties", {}).get(g)
        seats = ceil(1.5 * count)
        hall = add(
            g, "head", "waiting", "hall", g + "候诊", 21 + seats * 2.3, 20, 95, 4, 1 + int(count >= 6), seats
        )
        consults = []
        for j in range(count):
            if special and j < ceil(count * 0.4):
                spec = ("specialist", "专科诊室", 23 + int("骨" in g), 19, 34, 3.55, 3)
            elif count >= 7 and j == count - 1:
                spec = ("expert", "专家诊室", 21.5, 18, 29, 3.4, 3)
            else:
                spec = ("ordinary", "普通诊室", 16.5, 13, 23, 2.95, (1, 2, 2, 3)[(i + j) % 4])
            use, name, load, *sizes = spec
            consults.append(add(g, "bank", use, "consultation", g + name, load, *sizes))
        if count % 2:
            add(g, "bank", "procedure", "treatment", g + "处置室", 19, 14, 32, 3, 3)
        units.append({"hall": f"brief:{hall}:1", "serves": consults, "minimum_seats": seats})
        if count >= 6:
            add(g, "head", "nursing", "nurse_station", g + "护士站", 10 + count, 10, 29, 2.65)
        else:
            add(g, "head", "triage", "triage", g + "分诊", 10 + count, 10, 25, 2.65)
        add(g, "head", "therapy", "treatment", g + "治疗室", 16 + count * 0.55, 13, 32, 3, 3)
        add(g, "head", "exam", "examination", special or g + "检查室", 20 + 4 * bool(special), 14, 36, 3, 3)
        add(g, "head", "wc", "toilet", g + "卫生间", 12 + count * 0.6, 10, 29, 2.6)
        add(g, "rear", "office", "office", g + "医护办", 13 + count * 0.8, 10, 31, 2.7)
        add(g, "rear", "rest", "staff_support", g + "休息室", 10 + 0.55 * count, 8, 22, 2.45)
        add(g, "rear", "supply", "sterile_supply", g + "洁物", 10 + 0.4 * count, 7, 23, 2.2, 1)
        add(g, "rear", "clean", "storage", g + "清洁间", 6.2, 4.5, 13, 1.95, 1)
        add(g, "rear", "waste", "waste_handling", g + "污物间", 8 + 0.3 * count, 6, 18, 2.1, 1)
        if n >= 28:
            add(
                g,
                "rear",
                "linen" if i % 2 == 0 else "instrument",
                "storage",
                g + ("布草间" if i % 2 == 0 else "器械库"),
                8,
                5,
                19,
                2,
            )
    public = "公共服务"
    if c.get("floors", 1) > 1:
        add(public, "entry", "stairs", "vertical_core", "疏散楼梯", 29, 20, 44, 3.6, 1)
        add(public, "entry", "lift", "vertical_core", "公共电梯", 21, 14, 34, 2.9, 1)
    else:
        add(public, "entry", "help", "service", "患者服务", 17, 11, 44, 2.9)
        add(public, "entry", "wc", "toilet", "公共卫生间", 16, 11, 34, 2.9)
    add(public, "entry", "registration", "registration", "挂号收费", 18 + 0.32 * n, 15, 39, 3.05)
    if n > 36:
        add(public, "entry", "concierge", "service", "门诊导诊", 14 + 0.06 * n, 10, 24, 2.4)
    pharmacy = c.get("pharmacy", n >= 10)
    c["pharmacy"] = pharmacy
    c["compact"] = len(depts) == 1 and not (pharmacy or c.get("lab") or c.get("imaging"))
    if pharmacy:
        add("药房", "front", "counter", "pharmacy_counter", "取药窗口", 18 + min(n, 45) * 0.52, 16, 52, 3.2)
        add(
            "药房",
            "front",
            "dispensing",
            "pharmacy",
            "调剂药房",
            38 + min(n, 64) * 0.75,
            30,
            95,
            4.4,
            2 + int(n > 25),
        )
        add("药房", "store", "medicine_store", "storage", "药品储存", 19 + min(48, n) * 0.55, 14, 63, 3.2)
        add("药房", "store", "supply_cart", "storage", "收发暂存", 14 + min(n, 55) * 0.19, 9, 36, 2.5, 1)
        required.append(["调剂药房", "取药窗口"])
    elif not c["compact"]:
        add(public, "front", "guide", "service", "咨询导诊", 16, 10, 40, 3)
        add(public, "front", "health", "observation", "日间留观", 34, 20, 82, 3.5)
        add("保障", "store", "instrument", "storage", "器材储备", 18, 10, 55, 2.8)
        add("保障", "store", "rest", "staff_support", "职工更衣", 16, 10, 39, 2.7)
    plant, sector = (next(iter(depts)), "rear") if c["compact"] else ("保障", "store")
    add(plant, sector, "weak_current", "building_services", "弱电间", 6.4, 4, 14, 1.9, 1)
    if not c["compact"]:
        add("保障", "store", "equipment", "equipment_room", "设备间", 14 + min(36, n) * 0.2, 9, 36, 2.4)
    if n >= 18:
        add("保障", "store", "duty", "staff_support", "值班室", 14, 9, 26, 2.55)
    if c.get("imaging"):
        add("共享医技", "tests", "imaging", "imaging", "影像检查", 43 + 0.25 * n, 30, 95, 4.7, 3)
    if c.get("lab"):
        add("共享医技", "tests", "draw", "examination", "采血室", 17 + min(56, n) * 0.16, 13, 36, 3)
        add("共享医技", "tests", "lab", "laboratory", "检验室", 24 + 0.23 * n, 18, 65, 3.2)
    if c.get("imaging") and not c.get("lab"):
        add("共享医技", "tests", "preparation", "examination", "检查准备", 19, 12, 46, 3, 1)
        add("共享医技", "tests", "read", "office", "阅片室", 17, 12, 43, 2.8)
    for i in range(1, ceil(n / 36)):
        sector = f"relay{i}"
        add(public, sector, "help", "service", "分区导诊", 17, 11, 34, 2.9)
        add(public, sector, "payment", "registration", "分区收费", 20, 15, 35, 3.05)
        add(public, sector, "lift", "vertical_core", "分区电梯", 24, 14, 40, 3.1, 1)
        add(public, sector, "wc", "toilet", "公共卫生间", 17, 11, 36, 2.8)
    c["schedule"] = rows
    p.update(waiting_units=units, minimum_waiting_seats=sum(u["minimum_seats"] for u in units))
    p.setdefault("lobby_min", min(137, 29 + 2.65 * n))
    net = sum(s["area"] for s in rows)
    c["brief"] = {
        "rooms": len(rows) - len(units),
        "net": net,
        "clinics": n,
        "detailed": False,
        "use_priors": empirical,
        "target_gross": (net + p["lobby_min"]) / 0.64,
        "buildable": domain(p).area,
    }
    if net + p["lobby_min"] > domain(p).area:
        raise ValueError("Land capacity")
    return c
