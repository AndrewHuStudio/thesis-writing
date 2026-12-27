"""Read back the frozen geometry and simulate only the authored access graph."""

from collections import Counter
from itertools import product
import networkx as nx
from shapely import box, Point, union_all, LineString
from layout_engine.boundaries import cavities
from layout_engine.traffic_review import touching
from joint import linked


def shapes(plan):
    return {k: union_all([box(*r) for r in parts]) for k, parts in plan["parts"].items()}


def check(b, plan, base):
    if not __debug__:
        raise RuntimeError("Geometry verification requires assertions enabled")
    rooms = b["rooms"]
    parts = plan["parts"]
    polys = shapes(plan)
    assert set(polys) == set(rooms), "space list"
    assert all(all(a < b for a, b in zip(t, t[1:])) for t in plan["grid"]), "grid"
    for k, face in b["entrance"].items():
        if face == "south":
            assert any(
                d["mode"] == "main" and d["a"] == k and d["point"][1] == plan["plate"][1]
                for d in plan["doors"]
            ), "orientation"
    exterior = [[round(x * 10) / 10 for x in r] for r in base.get("exterior", [])]
    assert plan.get("exterior", []) == exterior, "site"
    plate = box(*plan["plate"]).difference(union_all([box(*r) for r in exterior]))
    assert plate.equals(
        union_all([box(*(round(x * 10) / 10 for x in z)) for z in base["zones"].values()])
    ), "outline"
    union = union_all(list(polys.values()))
    assert all(v.is_valid and v.geom_type == "Polygon" for v in polys.values())
    assert not list(cavities(union))
    assert plate.symmetric_difference(union).area < 1e-6, "unassigned"
    assert (
        abs(sum(box(*r).area for boxes in parts.values() for r in boxes) - union.area) < 1e-6
    ), "overlap"
    posts = [p for p in product(*plan["grid"]) if plate.covers(Point(p))]
    for k in b["interfaces"]:
        assert not any(polys[k].contains(Point(*pt)) for pt in posts), "post inside " + k
    obstacles = union_all([box(x - 0.32, y - 0.32, x + 0.32, y + 0.32) for x, y in posts])
    # This is a dimensionless continuity test, not a wheelchair or statutory test.
    clearance = 0.56
    routes = {k: s.difference(obstacles).buffer(-clearance, join_style="mitre") for k, s in polys.items()}
    assert all(
        s.geom_type == "Polygon" and not s.is_empty for s in routes.values()
    ), "disconnected usable area"
    patient, staff = nx.Graph(), nx.Graph()
    actual = Counter()
    for d in plan["doors"]:
        a, z, mode = d["a"], d["b"], d["mode"]
        actual[a, z, mode] += 1
        i = d["axis"]
        j = 1 - i
        p = d["point"]
        h = d["width"] / 2
        assert all(
            abs(x[i] - p[i]) >= 0.7 - 1e-7 or abs(x[j] - p[j]) >= h + 0.4 - 1e-7 for x in posts
        ), "column at door"
        seg = [p.copy(), p.copy()]
        seg[0][j] -= h
        seg[1][j] += h
        wall = LineString(seg)
        assert polys[a].boundary.covers(wall), "misplaced cut"
        assert (polys[z] if z else plate).boundary.covers(wall), "missing wall"
        if z:
            assert any(
                axis == i and abs(line - p[i]) < 1e-7 and lo <= p[j] - h and hi >= p[j] + h
                for _, (axis, line, lo, hi) in touching(parts[a], parts[z])
            )
        if mode == "counter":
            continue
        for k in [a, z] if z else [a]:
            assert routes[k].distance(Point(p)) <= clearance + 1e-6, "landing"
        if mode in ("public", "patient", "main"):
            patient.add_edge(a, z or "@public")
        if mode != "pending":
            staff.add_edge(a, z or "@" + mode)
    expected = Counter(linked(b))
    expected.update(
        (k, None, "main" if role == "patient" else "office") for k, role in b["roles"].items()
    )
    assert actual == expected, "missing or extra openings"
    dental = [k for k, v in rooms.items() if v["kind"] == "consultation"]
    work = [k for k, v in rooms.items() if v["kind"] in ("staff_support", "office", "building_services")]
    assert all(nx.has_path(patient, "@public", k) for k in dental)
    assert all(k not in patient for k in work)
    assert all(nx.has_path(staff, "@office", k) for k in work + dental)
    assert all(nx.has_path(staff, "@office", k) for k, m in b["interfaces"].items() if m != "pending")
    for a, k, mode in linked(b):
        if mode in ("patient", "counter"):
            assert nx.has_path(patient, "@public", a)
        if mode == "counter":
            assert k not in patient
    area = {k: round(s.area / plate.area * 100, 4) for k, s in polys.items()}
    error = {k: round(area[k] - 100 * r["share"], 4) for k, r in rooms.items()}
    primary = next(d for d in plan["doors"] if d["mode"] == "main")
    main = parts[primary["a"]][primary["pair"][0][1]]
    j = 1 - primary["axis"]
    drift = abs(primary["point"][j] - (main[j] + main[j + 2]) / 2) / (main[j + 2] - main[j])
    grid_change = sum(
        abs(round(10 * u) - round(10 * v)) > 0
        for x, y in zip(base["grid"], plan["grid"])
        for u, v in zip(x, y)
    )
    zones = {}
    for k, group in b["graph"].items():
        v = union_all([polys[t] for t in group + [k]])
        original = box(*(round(x * 10) / 10 for x in base["zones"][k]))
        zones[k] = round(v.symmetric_difference(original).area, 3)
    fit = sum(abs(x) for x in error.values()) / 2
    return dict(
        shares=area,
        delta_pp=error,
        redistributed_pp=round(fit, 4),
        patient_clinics=len(dental),
        pending=sum(m == "pending" for m in b["interfaces"].values()),
        post_count=len(posts),
        moved_axes=grid_change,
        zone_change=zones,
        opening_count=len(plan["doors"]),
        entry_offset=round(drift, 3),
        unassigned=0,
        overlap=0,
    )


def evaluate(b, studies):
    result = []
    for i, (base, t) in enumerate(studies):
        if "parts" not in t:
            result.append(dict(index=i, status=t["status"]))
            continue
        try:
            audit = check(b, t, base)
        except AssertionError as error:
            result.append(dict(index=i, status="blocked", reason=str(error)))
            continue
        result.append(dict(index=i, status="concept", audit=audit))
    return result
