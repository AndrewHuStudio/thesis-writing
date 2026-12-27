"""Offline measurements. Use actual orthogonal/1 boxes and cuts, never capacity cells."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import dist
from pathlib import Path
from statistics import median
import sys

from shapely import Polygon, union_all

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from layout_engine.boundaries import INTERIOR, cavities, enclosure
from layout_engine.metric_precision import box, same_axis
from layout_engine.site import domain
from layout_engine.traffic import OPENINGS
from layout_engine.traffic_review import review
from layout_engine.unit_fit import local
from layout_engine.validation import fingerprint, geometry_id, measure


def annotation_stats():
    """Only population summaries. Never export case plans, graph edges or individual dimensions."""
    base = ROOT.parent / "p-平面标注与数据处理"
    sources = [
        base / "organization-history-v1-20261225/manifest.json",
        base / "courtyard-audit-v1-20261226/review-ledger.json",
        ROOT / "workspace/acceptance/layout18/research/clinic.json",
    ]
    sample, courtyards, clinic = (json.loads(p.read_bytes()) for p in sources)
    cases = [item["counts"] for item in sample["samples"]]
    if len(cases) != 110 or sum(c["room_count"] for c in cases) != sample["totals"]["room_count"]:
        raise ValueError("Unexpected annotation manifest")
    large = [case for case in cases if case["room_count"] >= 100]
    hosts = clinic["hosts"]
    located = [h for h in hosts if len(h["positioned"]) >= 2]
    return dict(
        sources={p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources},
        samples=len(cases), totals=sample["totals"],
        organization_provenance=sample["group_count_by_kind"],
        interfaces=sample["interface_count_by_type"],
        rooms_100_plus=dict(
            cases=len(large),
            medians={k: median(c[k] for c in large)
                     for k in ("room_count", "organization_groups", "shared_anchors", "interfaces")}),
        background_categories=dict(Counter(row["review_class"] for row in courtyards)),
        room_to_host_subsample=dict(
            cases=len({h["plan"] for h in hosts}), halls_or_corridors=len(hosts),
            waiting=sum(h["waiting"] for h in hosts), two_or_more_rooms_with_known_directions=len(located),
            opposed=sum(h["opposed"] for h in located),
            no_opposition_observed=sum(not h["opposed"] for h in located)),
        scope="110份组织汇总含推断组团。厅廊子样本只统计至少两间诊室可辨门向者的相向性。"
              "未见相向不等于单侧。景观、庭院与挑空分别保留。仅作离线对读，未转入求解约束。",
    )


def clear_strip(r, columns, seat=0):
    """Largest uninterrupted straight strip along the longer axis, not a turning test."""
    long = 0 if r[2] - r[0] >= r[3] - r[1] else 1
    cross = 1 - long
    lo, hi = r[cross] + INTERIOR + seat, r[cross + 2] - INTERIOR - seat
    # Subtract the projections of 360 mm posts actually protruding into the strip.
    blocks = sorted((p[cross] - .18, p[cross] + .18) for p in columns
                    if p[long] + .18 > r[long] + INTERIOR + 1e-8
                    and p[long] - .18 < r[long + 2] - INTERIOR - 1e-8)
    longest = 0
    for a, b in blocks:
        if b > lo and a < hi:
            longest = max(longest, a - lo)
            lo = max(lo, b)
    return round(max(longest, hi - lo), 4)


def _form(g, plan, verified):
    """Count distinct non-transit rooms reached directly on each face of each host."""
    nodes = g["nodes"]
    rects = plan["boxes"]
    hosts = {k for k, n in nodes.items() if n.get("transit") and k in rects}
    served = defaultdict(lambda: defaultdict(set))
    public = {k for k in hosts if nodes[k]["group"] == "public"}
    edges = []
    for d in plan.get("doors", []):
        if d["kind"] in ("window", "interface") or d["id"] not in verified:
            continue
        a, b = d["a"], d["b"]
        if a in public and b in public and "patient" in d["roles"]:
            edges.append(sorted((a, b)))
        if b in hosts:
            a, b = b, a
        if a not in hosts or b in hosts or b not in rects:
            continue
        j = d["axis"]
        side = j if same_axis(d["point"][j], rects[a][j]) else j + 2
        served[a][side].add(b)
    modes = Counter()
    longest = 0
    by_host = {}
    for k, sides in sorted(served.items()):
        longest = max(longest, *(len(v) for v in sides.values()))
        if len(set.union(*sides.values())) < 2:
            continue
        opposite = len(sides) == 2 and max(sides) - min(sides) == 2
        kind = ("one_side" if len(sides) == 1 else "opposed" if opposite else
                "corner" if len(sides) == 2 else "three_or_four_sides")
        modes[kind] += 1
        by_host[k] = {"WSEN"[i]: len(v) for i, v in sorted(sides.items())}
    groups = defaultdict(list)
    for k, n in nodes.items():
        if k in rects and n["group"] not in ("public", "back"):
            groups[n["group"]].append(box(*rects[k]))
    units = [union_all(v) for v in groups.values() if len(v) > 1]
    public_shape = union_all([box(*rects[k]) for k in sorted(public)])
    return dict(
        multi_room_hosts=dict(modes), face_counts=by_host, max_rooms_per_face=longest,
        multi_space_units=len(units),
        nonrectangular_units=sum(r.envelope.area - r.area > 1e-6 for r in units),
        public_nodes=len(public), public_links=sorted(edges),
        public_centres={k: list(box(*rects[k]).centroid.coords[0]) for k in sorted(public)},
        public_area_to_envelope=round(public_shape.area / public_shape.envelope.area, 4) if public else None,
    )


def _geometry(problem, intent, plan, check, *, supports):
    graph, specs = intent["graph"], intent["sizes"]
    nodes = graph["nodes"]
    rects = plan["boxes"]
    cuts = plan.get("doors", [])
    entries = [d | dict(kind="entry") for d in cuts if d["kind"] == "interface"]
    env = enclosure(plan | dict(doors=entries))
    cells = [box(*r) for r in rects.values()]
    occupied = union_all(cells)
    reservation = union_all([Polygon(c["outline"]) for c in plan.get("courts", [])])
    holes = [region.difference(reservation) for region in cavities(occupied)]
    columns = plan.get("columns", [])
    areas = check["areas"]
    required = {e["id"] for e in graph["relations"] if e["type"] in OPENINGS and e["level"] == "must"}
    verified = {d["id"] for d in cuts if d["id"] in check["verified"]}
    target = {k: r.get("programme_target", r["area"]) for k, r in specs.items()
              if k in problem["rooms"] and k in areas}
    deltas = {k: round(areas[k] - a, 4) for k, a in target.items()}
    widths = {}
    for k, n in nodes.items():
        if not n.get("transit") or k not in rects:
            continue
        seat = .6 if n["kind"] == "waiting" else 0
        widths[k] = dict(
            measured_m=clear_strip(rects[k], columns),
            contract_short_m=specs[k]["short"],
            after_seat_reserve_m=clear_strip(rects[k], columns, seat),
        )
    return dict(
        rooms_present=len(problem["rooms"].keys() & rects.keys()),
        missing_rooms=sorted(problem["rooms"].keys() - rects.keys()),
        spaces=len(rects), overlaps_m2=max(0, round(sum(v.area for v in cells) - occupied.area, 6)),
        shell_m2=env["shell_m2"], axis_m2=env["axis_m2"], gross_bounds_m2=problem["gross"],
        unassigned_m2=env["unassigned_m2"], axis_holes=env["axis_holes"],
        unreserved_enclosed_m2=round(sum(v.area for v in holes), 4),
        wall_cavities_m2=env["wall_cavities_m2"], courts_m2=round(reservation.area, 4),
        setbacks_cover_shell=domain(problem).covers(occupied.buffer(.16, join_style="mitre")),
        rooms_net_m2=round(sum(areas[k] for k in target), 3),
        rooms_target_m2=round(sum(target.values()), 3),
        room_absolute_deviation_m2=round(sum(map(abs, deltas.values())), 3),
        room_target_delta_m2=deltas, net_m2=round(sum(areas.values()), 3),
        area_violations=sorted(k for k, a in areas.items()
                               if not specs[k]["area"] - .001 <= a <= specs[k]["cap"] + .001),
        openings=len(cuts), openings_by_kind=dict(Counter(d["kind"] for d in cuts)),
        verified_cuts=len(verified), missing_required_cuts=sorted(required - verified),
        min_door_m=min((d["width"] for d in cuts if d["kind"] == "door"), default=None),
        entrances={d["b"]: dict(point=d["point"], width=d["width"]) for d in entries},
        reach_by_gate={k: len(v.keys() & problem["rooms"].keys()) for k, v in check["levels"].items()},
        trip_legs=sum(map(len, check["legs"].values())) if "legs" in check else None,
        strip_widths=widths,
        min_strip_m=min((v["measured_m"] for v in widths.values()), default=None),
        below_short_after_posts=sorted(k for k, v in widths.items()
                                       if v["measured_m"] + 1e-6 < v["contract_short_m"]) if supports else None,
        strip_scope="长轴全长直带，候诊两边各0.6m另列。未核转弯、家具或消防。"
                    + ("" if supports else "柱位缺失，净宽和面积只作未扣柱上限。"),
        form=_form(graph, plan, verified),
    )


def summarize(problem, intent, plan):
    """Use a compiled floor contract or the successful layer search's traffic/1 intent."""
    out = dict(input_rooms=len(problem["rooms"]), geometry_status="absent", plan_id=None,
               review_errors=None, columns=None)
    if not plan or not plan.get("boxes"):
        return out
    if "graph" not in intent:
        raise ValueError("Need compiled traffic graph and sizes, not an uncompiled brief")
    g = intent["graph"]
    contract = intent | dict(version=g["version"])
    out.update(pose_id=fingerprint(plan), graph_id=fingerprint(g))
    # Supplying an already-effective problem is useful for a v11 readback, but
    # does not constitute an independent source-area-policy validation.
    if intent.get("area_policy") and problem == intent.get("effective"):
        contract.pop("area_policy")
        out["policy_scope"] = "effective_only"
    supports = bool(plan.get("columns") and plan.get("grid") and plan.get("reference_pitch"))
    if supports:
        check = measure(problem, contract, plan)
        out.update(geometry_status="measured", plan_id=geometry_id(plan), columns=check["posts"] | dict(
            reference_pitch_m=plan["reference_pitch"],
            min_column_distance_m=round(min(dist(a, b) for i, a in enumerate(plan["columns"])
                                            for b in plan["columns"][i+1:]), 4)
            if len(plan["columns"]) > 1 else None))
    else:
        # A rejected early pose is still useful for cut and recess diagnostics.
        # Never give it a synthetic post layout or a positive full-review result.
        site = dict(size=domain(problem).bounds[2:], building=True,
                    holes={f"yard{i}": Polygon(c["outline"]).bounds for i, c in enumerate(plan.get("courts", []))},
                    columns=plan.get("columns", []))
        check = review(g, intent["sizes"], site, plan)
        out.update(geometry_status="partial_no_grid")
    out["review_errors"] = check["errors"]
    return out | _geometry(problem, contract, plan, check, supports=supports)


def summarize_inventory(problem, compiled, all_options):
    """Local witnesses only. A local interface is an obligation, never an entrance."""
    rows, failures, covered = {}, {}, set()
    for name, options in all_options.items():
        rows[name] = []
        for j, row in enumerate(options):
            result = row["result"]
            if result["status"] != "verified":
                continue
            g, site, plan = row["graph"], row["site"], result["plan"]
            rects = plan["boxes"]
            if site.get("envelope"):
                site = site | dict(size=[max(r[i] for r in rects.values()) for i in (2, 3)])
            _, sizes = local(compiled["graph"], compiled["sizes"], g["nodes"], row["ports"])
            check = review(g, sizes, site, plan)
            if check["errors"]:
                failures[f"{name}:{j}"] = check["errors"]
                continue
            cells = [box(*v) for v in rects.values()]
            occupied = union_all(cells)
            covered.update(rects.keys() & problem["rooms"].keys())
            form = _form(g, plan, check["verified"])
            target = {k: r.get("programme_target", r["area"]) for k, r in compiled["sizes"].items()
                      if k in problem["rooms"] and k in g["nodes"]}
            rows[name].append(dict(
                index=j, id=fingerprint(plan), rooms=len(rects.keys() & problem["rooms"].keys()),
                net_m2=round(sum(check["areas"].values()), 4),
                room_absolute_deviation_m2=round(sum(abs(check["areas"][k] - a) for k, a in target.items()), 4),
                empty_bbox_m2=round(occupied.envelope.area - occupied.area, 4),
                axis_holes=sum(1 for _ in cavities(occupied)),
                local_openings=sum(d["kind"] != "interface" for d in plan["doors"]),
                receiver_ports=sum(d["kind"] == "interface" for d in plan["doors"]),
                min_strip_m=min((clear_strip(rects[k], []) for k, n in g["nodes"].items()
                                 if n.get("transit") and k in rects), default=None),
                multi_room_hosts=form["multi_room_hosts"], max_rooms_per_face=form["max_rooms_per_face"],
                face_counts=form["face_counts"],
            ))
    valid = [v for v in rows.values() if v]
    return dict(
        scope="仅局部备选，未拼层、未扣柱，不可累计为整层面积。包围盒空白不等于室内空隙。",
        units_with_geometry=len(valid), covered_input_rooms=len(covered), input_rooms=len(problem["rooms"]),
        units_with_nonrectangular_choice=sum(any(r["empty_bbox_m2"] > .0001 for r in v) for v in valid),
        verified_variants=sum(map(len, valid)), recheck_failures=failures, options=rows,
    )


def admitted(inventory_summary, event):
    """Per-turn actual local options admitted into search, not a solved floor."""
    metrics = inventory_summary["options"]
    samples = []
    for unit, indices in event["options"].items():
        lookup = {r["index"]: r for r in metrics[unit]}
        samples.extend(lookup[i] for i in indices)
    widths = [v["min_strip_m"] for v in samples if v["min_strip_m"] is not None]
    hosts = Counter()
    for row in samples:
        hosts.update(row["multi_room_hosts"])
    return dict(
        scope="仅统计当轮送入拼合的组团候选，含同组多候选，不代表入选整层。",
        turn=event["turn"], units=len(event["options"]), options=len(samples),
        indices=dict(Counter(row["index"] for row in samples)),
        rectangular_options=sum(r["empty_bbox_m2"] <= .0001 for r in samples),
        nonrectangular_options=sum(r["empty_bbox_m2"] > .0001 for r in samples),
        average_room_error_m2=round(sum(r["room_absolute_deviation_m2"] for r in samples)
                                    / sum(r["rooms"] for r in samples), 4) if any(r["rooms"] for r in samples) else None,
        min_strip_before_posts_m=min(widths, default=None),
        max_rooms_per_face=max((r["max_rooms_per_face"] for r in samples), default=None),
        multi_room_hosts=dict(hosts),
    )


if __name__ == "__main__":
    import os
    from tempfile import NamedTemporaryFile

    data = json.dumps(annotation_stats(), ensure_ascii=False, indent=2)
    with NamedTemporaryFile("w", encoding="utf-8", dir=HERE, delete=False) as stream:
        stream.write(data + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, HERE / "annotation_stats.json")
