"""Rank feasible conceptual designs. Geometric checks remain explicit handoff items."""

from collections import defaultdict
from itertools import combinations
from statistics import mean

from domain.floor_draft import fingerprint
from domain.inputs import DesignError, pair_key
from domain.topology_graph import find_path
from domain.topology_organization import Network, demand_weights
from domain.topology_prediction import conflict
from domain.topology_semantics import group, role, room_modes


WEIGHTS = dict(brief=.18, relations=.18, groups=.13, circulation=.16, flow=.12, site=.10, standards=.08, cases=.05)


def average(values):
    values = list(values)
    return mean(values) if values else None


def review(candidate, rooms, site, rules, patterns, predictions, brief, input_issues):
    graph = Network(candidate)
    ids = {r["id"] for r in rooms}
    failures = list(input_issues)
    pending = []
    satisfaction = defaultdict(list)
    if brief.get("rooms"):
        satisfaction["brief"].append(int(ids == {r["id"] for r in candidate["nodes"] if r["kind"] == "room"}))
    for rule in rules:
        key = "standards" if rule.get("origin") == "standard" else "brief"
        if rule["priority"] == "pending" or rule["relation"] == "unknown":
            pending.append(dict(label=rule["relation"], pair=rule["pair"], basis=rule["source"], status="pending"))
            continue
        ok = set(rule["pair"]) <= ids and graph.satisfies(rule["pair"], rule["relation"])
        satisfaction[key].append(int(ok))
        if not ok and rule["priority"] == "hard":
            failures.append(conflict("未实现硬关系 · " + rule["relation"], rule["pair"], rule["source"])
                            | {"relation": rule["relation"]})
        else:
            pending.append(dict(label="空间关系 · " + rule["relation"], pair=rule["pair"], relation=rule["relation"],
                                basis=rule["source"], status="passed" if ok else "pending"))
    for row in predictions:
        for vote in row["evidence"]:
            if vote["priority"] == "soft":
                satisfaction["relations"].append((vote["strength"], int(graph.satisfies(row["pair"], vote["relation"]))))
    groups = defaultdict(list)
    for r in rooms:
        if group(r) != "未分组":
            groups[group(r)].append(r["id"])
    group_scores = [bool(graph.corridors[a] & graph.corridors[b]) for members in groups.values()
                    for a, b in combinations(members, 2)]
    entries = [n for n in candidate["nodes"] if n["kind"] == "entry"]
    travel = []
    demand = demand_weights(rooms)
    for r in rooms:
        for mode in room_modes(r):
            starts = [e["id"] for e in entries if mode in e["modes"]]
            if starts:
                distance = min(graph.distances_from(s, mode, True).get(r["id"], float("inf")) for s in starts)
                travel.append((demand[r["id"]], min(1., 2 / distance)))
                if distance == float("inf"):
                    failures.append(conflict("入口无法经交通空间到达 · " + mode, [r["id"]], starts))
            else:
                pending.append(dict(label="待指定入口 · " + mode, pair=[r["id"]], status="pending"))
    for field, mode in (("patient_route", "patient"), ("staff_route", "staff"),
                        ("clean_supply_route", "clean_supply"), ("used_supply_route", "used_supply")):
        route = brief.get(field)
        if route is None:
            continue
        if not isinstance(route, list) or len(route) < 2 or any(not isinstance(x, str) for x in route):
            raise DesignError(f"{field} 需要有序空间实例 ID。")
        for a, b in zip(route, route[1:]):
            connected = a in graph.nodes and b in graph.distances_from(a, mode, True)
            satisfaction["brief"].append(int(connected))
            if not connected:
                failures.append(conflict("指定流线不通 · " + mode, [a, b], field) | {"mode": mode})
            else:
                path = find_path(candidate["edges"], a, b, mode, ids - {a, b})
                pending.append(dict(label="指定流线 · " + mode, pair=[a, b], status="passed",
                                    basis=field, mode=mode, path=path))
    traffic = {n["id"] for n in candidate["nodes"] if n["kind"].endswith("corridor")}
    mode_nodes = {m: traffic.intersection(graph.neighbors[m]) for m in ("patient", "staff", "clean_supply", "used_supply")}
    overlap = [len(mode_nodes[a] & mode_nodes[b]) / len(mode_nodes[a] | mode_nodes[b])
               for a, b in (("patient", "staff"), ("patient", "used_supply"), ("clean_supply", "used_supply"))
               if mode_nodes[a] and mode_nodes[b]]
    area = site.get("available_area_m2")
    bound = site.get("area_m2")
    limit = min(v for v in (area, bound) if v is not None) if area or bound else None
    lower = sum(r.get("min_area_m2") or 0 for r in rooms)
    if limit and lower > limit:
        failures.append(conflict("房间面积下限合计超过可用建筑面积", sorted(ids), f"{lower:g} > {limit:g} m²"))
    site_scores = []
    if "span_m" in site and min(site["span_m"]) > 0:
        spans = site["span_m"]
        elongated = max(spans) / min(spans) >= 2
        site_scores.append(1. if ((candidate["id"] == "axial") == elongated) else .55)
        if site.get("shape") == "concave":
            site_scores.append(1. if candidate["id"] in ("axial", "grouped") else .7)
    if site.get("entries"):
        site_scores.append(average([bool(graph.neighbors[m].get(e["id"])) for e in entries for m in e["modes"]]))
    if limit and lower:
        site_scores.append(int(lower <= limit))
    by_type = defaultdict(list)
    for r in rooms:
        by_type[role(r)].append(r["id"])
    case_scores = []
    for template in patterns:
        for a, b, kind in template["patterns"]:
            pairs = [pair_key(i, j) for i in by_type[a] for j in by_type[b] if i != j]
            if pairs:
                case_scores.append(any(graph.satisfies(pair, kind) for pair in pairs))
    relation = satisfaction["relations"]
    metrics = dict(brief=average(satisfaction["brief"]), groups=average(group_scores),
                   relations=sum(w*v for w, v in relation)/sum(w for w, _ in relation) if relation else None,
                   circulation=sum(w*v for w, v in travel)/sum(w for w, _ in travel) if travel else None,
                   flow=1-mean(overlap) if overlap else None, site=average(site_scores),
                   standards=average(satisfaction["standards"]), cases=average(case_scores))
    active = sum(WEIGHTS[k] for k, v in metrics.items() if v is not None)
    score = sum(WEIGHTS[k]*v for k, v in metrics.items() if v is not None)/active if active else 0
    pending.append(dict(label="几何邻接、净宽、实际路径长度与适用规范复核", status="deferred", owner="generation/reviewer"))
    signature = fingerprint(sorted((e["pair"], e["kind"], sorted(e["modes"])) for e in candidate["edges"]))
    return candidate | dict(metrics=metrics, active_weight=round(active, 4), eligible=not failures,
                            score=None if failures else round(score, 6), checks=failures + pending,
                            signature=signature)
