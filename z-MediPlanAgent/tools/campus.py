"""Compact ground-floor exchanges for large schedules, on the existing versioned artifacts."""

import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from functools import lru_cache
from math import ceil

from core.tools import SHORT_TEXT, ToolError, object_schema
from layout_engine.site import domain, redline, approach_face
from layout_engine.validation import fingerprint
from .architect import precedents
from .medigraph import DATASETS
from .group_brief import BASE, BRIEF, FLOOR, ORG, POS, PROJECT, STUDY, PROGRAM, ORGANIZE, current, make, seq
from .group_design import GENERATE, SELECT, number


@lru_cache
def evidence():
    train = set(json.loads((DATASETS / "splits.json").read_bytes())["partitions"]["train"])
    tax = json.loads((DATASETS / "taxonomy.json").read_bytes())
    labels = tax["functional_zones"]
    by_zone = Counter()
    for line in (DATASETS / "space_semantics.jsonl").read_bytes().splitlines():
        item = json.loads(line)
        if item["sample_id"] in train:
            by_zone[item["functional_zone"]] += 1
    return precedents() | dict(
        taxonomy=tax["version"],
        annotated_nodes={k: [v["label"], by_zone[k]] for k, v in labels.items() if k.startswith("Z")},
    )


def expand(project, a):
    p = deepcopy(project)
    units = p.pop("units")
    index = {row["name"]: row for unit in units.values() for row in unit["rows"]}
    seen = set()
    conflicts = {}
    for change in a["adjust"]:
        name = change["name"]
        unit = change["unit"]
        if unit not in units or name in seen:
            raise ToolError("unit", "Unknown unit or duplicate " + name)
        seen.add(name)
        rows = units[unit]["rows"]
        if name not in index:
            index[name] = {"name": name}
            rows.append(index[name])
        if index[name] not in rows:
            raise ToolError("unit", "Check ownership of " + name)
        minimum = index[name].get("area")
        if minimum is not None and change["area"] < minimum:
            conflicts[name] = f"{unit} {name} 单间净面积原下限 {minimum} ㎡，请求 {change['area']} ㎡"
            continue
        index[name].update({k: change[k] for k in ("area", "count", "places")})
    if conflicts:
        raise ToolError(
            "area_minimum",
            "请将单间净面积调整至原下限或以上。" + "。".join(conflicts.values()),
            affected_entities=tuple(conflicts),
            retry_unchanged=False,
        )
    p["services"] = {}
    p["rooms"] = {}
    first = {}
    for key, unit in units.items():
        p["services"][key] = {k: unit[k] for k in ("zone", "name")}
        n = 0
        for row in unit["rows"]:
            name = row["name"]
            for j in range(row["count"]):
                n += 1
                rid = f"{key}{n:02d}"
                first.setdefault(name, rid)
                area = row["area"]
                p["rooms"][rid] = dict(
                    name=name + (str(j + 1) if row["count"] > 1 else ""),
                    area=area,
                    places=row["places"],
                    service=key,
                    zone=unit["zone"],
                    short=min(3.3, area**0.5 * 0.73),
                    cap=round(area * 1.55, 2),
                    kind=row.get("kind", "clinical"),
                )
    p["trips"] = [
        dict(t, id=f"T{i:02d}", stops=[first.get(k, k) for k in t["stops"]])
        for i, t in enumerate(p.pop("routes"), 1)
    ]
    if set(t["gate"] for t in p["trips"]) != {r["id"] for r in p["layout_site"]["entrance_anchors"]}:
        raise ToolError("gates", "Every arrival needs a task")
    for t in p["trips"]:
        if any(k != "@" and k not in p["rooms"] for k in t["stops"]):
            raise ToolError("route", str(t))
    occupants = ceil(a["peak_hour"] * a["dwell_minutes"] * (1 + a["escorts"]) / 60)
    lobby = ceil(occupants * a["per_person"])
    p["brief"] = {
        **a,
        "occupants": occupants,
        "lobby": lobby,
        "room_net": round(sum(r["area"] for r in p["rooms"].values()), 2),
    }
    estimate = p["brief"]["room_net"] + lobby
    if not p["gross"][0] * 0.50 <= estimate <= p["gross"][1] * 0.67:
        raise ToolError(
            "capacity", f"净面积合计{estimate}㎡、厅{lobby}㎡。校核实验净毛比及建筑总量，保留所有服务。"
        )
    return p


def publish(a, read, *, inference=True):
    project = current(read, PROJECT, a["project_revision"])
    if "brief" in project:
        p = project
        if fingerprint(p) != a["digest"]:
            raise ToolError("locked", "Frozen schedule changed")
    else:
        p = expand(project, a)
    result = make(
        {PROJECT: a["project_revision"]},
        problem=p,
        decision=a["decision"],
        sharing=p["brief"]["sharing"],
        waiting={k: r["places"] for k, r in p["rooms"].items() if r["places"] > 1},
    )
    if inference:
        from .clinical_program import predict
        from .clinical import classify
        result["prediction"] = predict({k: r | dict(kind=classify(r)[0]) for k, r in p["rooms"].items()})
    return result


def analyst_tool(p):
    fields = dict(**BASE, project_revision=POS)
    if "brief" in p:
        fields.update(digest={"const": fingerprint(p)})
    else:
        fields.update(
            peak_hour=POS,
            dwell_minutes=number(1, 60),
            escorts=number(0, 3),
            per_person=number(1, 4),
            sharing=SHORT_TEXT,
            adjust=seq(
                object_schema(
                    unit={"enum": list(p["units"])},
                    name=SHORT_TEXT,
                    area=number(8, 200),
                    count=dict(type="integer", minimum=1, maximum=24),
                    places=POS,
                ),
                0,
                50,
            ),
        )
    return replace(
        PROGRAM,
        description="编制容量任务书或按校验值完整沿用冻结输入。已有房间的 adjust.area 不得低于任务书单间净面积下限（㎡）。",
        parameters=object_schema(**fields),
        run=publish,
    )


def gate_services(p):
    """Inbound arrivals use first stops. Outgoing collection uses the dispatch end."""
    result = {}
    for t in p.get("trips", []):
        key = t["gate"]
        stop = t["stops"][-2 if key == "waste" else 1]
        service = p["rooms"][stop]["service"]
        if service not in result.setdefault(key, []):
            result[key].append(service)
    for anchor in p["layout_site"]["entrance_anchors"]:
        result.setdefault(anchor["id"], list(p["services"]))
    return result


def view(data, role):
    p = data[PROJECT][1]
    site = p["layout_site"]
    obs = dict(
        commission=p["commission"],
        demand=p["demand"],
        gross=p["gross"],
        redline_m2=round(redline(p).area),
        buildable_m2=round(domain(p).area),
        boundary=site["boundary"]["polygon"]["exterior"],
        setback=site["buildable_areas"][0]["polygon"]["exterior"],
        roads=site["roads"],
        arrival={
            a["id"]: [a["label"], a["point"], "西南东北"[approach_face(p, a["id"])]]
            for a in site["entrance_anchors"]
        },
        outdoor=site["reservations"],
    )
    if role in ("analyst", "topology"):
        obs.update(annotation=evidence())
    if "units" in p:
        obs["schedule"] = {
            k: [
                u["zone"],
                u["name"],
                " ".join(f"{r['name']}={r['area']}×{r['count']}/{r['places']}" for r in u["rows"]),
            ]
            for k, u in p["units"].items()
        }
        obs["base_net"] = sum(r["area"] * r["count"] for u in p["units"].values() for r in u["rows"])
        obs["peak_basis"] = {
            "诊室数": sum(
                r["count"]
                for u in p["units"].values()
                if u["zone"] == "Z02"
                for r in u["rows"]
                if r["name"].endswith("诊室")
            ),
            "策划提示": "单诊室假设每小时接诊4至8人，加上直接来检查、治疗、配药及跨层就诊人次，结合到达集中系数核算主门峰值。请明确停留活动与分流空间，比例只作提示。",
        }
        obs["tasks"] = p["routes"]
    else:
        b = p["brief"]
        obs["delegation_scope"] = (
            "analyst {operation:program} / topology {operation:organize,brief_revision:n} / layout {operation:compose,organization_revision:n}"
        )
        obs["sizing"] = advice(p)
        obs["destinations"] = gate_services(p)
        obs["frozen"] = dict(
            rooms=len(p["rooms"]),
            tasks=len(p.get("trips", [])),
            net=b["room_net"],
            lobby=b["lobby"],
            occupancy={
                k: b[k] for k in ("escorts", "dwell_minutes", "peak_hour", "per_person", "occupants")
            },
            sharing=b["sharing"],
        )
        obs["services_m2"] = {
            k: [u["name"], round(sum(r["area"] for r in p["rooms"].values() if r["service"] == k))]
            for k, u in p["services"].items()
        }
        for key, label in [(ORG, "organization"), (STUDY, "study"), (FLOOR, "choice")]:
            _, record, stale = data[key]
            if record and not stale:
                obs[label] = (
                    record.get("report", record.get("intent")) if key != FLOOR else record["decision"]
                )
    return obs


def advice(p):
    from math import sqrt

    span = domain(p).bounds
    face = approach_face(p, "main")
    depth_dim = face % 2
    width = span[3 - depth_dim] - span[1 - depth_dim]
    depth = span[depth_dim + 2] - span[depth_dim]
    mean = p["brief"]["room_net"] / len(p["rooms"])
    d = round(min(7.6, sqrt(mean) + 0.65), 1)
    tiers = max(1, round(sqrt(p["brief"]["room_net"] * 1.54 * depth / width) / (2 * d + 3)))
    return dict(
        facing_in_left=["北", "西", "南", "东"][face],
        span=[round(width, 1), round(depth, 1)],
        approx_banks_per_side=tiers,
        depth=d,
        estimated_branch=round(max(2.5, min(3.6, d * 0.54)), 1),
        estimated_street=round(max(3, min(6, d * 0.7)), 1),
        target_net_per_bank=round(p["brief"]["room_net"] / 2 / tiers),
    )


def organize(a, read):
    from layout_engine.allocation import allocate
    from layout_engine.packing import Conflict

    b = current(read, BRIEF, a["brief_revision"])
    p = b["problem"]
    try:
        o = allocate(p, a["positions"], a["tiers"], advice(p)["depth"], a["to"])
    except Conflict as exc:
        raise ToolError("capacity", str(exc)) from exc
    o["to"] = a["to"]
    o.update({a["id"]: a["id"] for a in p["layout_site"]["entrance_anchors"]})
    o.update(groups=[], direct=[])
    return make(b["sources"] | {BRIEF: a["brief_revision"]}, intent=o, decision=a["decision"])


def draft(a, read):
    from layout_engine.wings import detail
    from .campus_study import run_study

    return run_study(a, read, detail, "campus")


def design_tools(p):
    item = {"enum": list(p["services"])}
    n = advice(p)["approx_banks_per_side"]
    position = {"enum": [j for i in range(1, n + 2) for j in (-i, i)]}
    targets = {k: {"enum": services} for k, services in gate_services(p).items() if k != "main"}
    arrange = replace(
        ORGANIZE,
        run=organize,
        description="各单元分配首选位置。左翼用负数，右翼正数，绝对值为自前向后第几排。按场地截面平衡净面积并列出调整。to指定到达目标单元。",
        parameters=object_schema(
            **BASE,
            brief_revision=POS,
            positions=object_schema(**dict.fromkeys(item["enum"], position)),
            tiers={
                "type": "integer",
                "minimum": max(1, n - 1),
                "maximum": min(len(p["services"]) // 2, n + 1),
            },
            to=object_schema(**targets),
        ),
    )
    control = object_schema(
        depth=number(3.6, 8), pitch=number(6, 9), street=number(2.8, 9), branch=number(2.4, 5)
    )
    solve = replace(
        GENERATE,
        run=draft,
        description="按实际多边形和冻结净面积分排、开门、测量全部行程。",
        parameters=object_schema(**BASE, organization_revision=POS, controls=seq(control, 1, 3)),
    )
    return analyst_tool(p), arrange, solve, SELECT
