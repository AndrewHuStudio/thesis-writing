"""Read one clinical region in its own metric frame. Never assemble regions into a floor."""
from collections import Counter
from itertools import combinations, product
from math import dist
import warnings

import networkx as nx
from shapely import Polygon, set_precision, union_all

from layout_engine.boundaries import cavities, enclosure, recesses
from layout_engine.fit_detail import cuts
from layout_engine.metric_precision import box
from layout_engine.packing import Conflict
from layout_engine.traffic import OPENINGS
from layout_engine.traffic_review import contacts, distances, review, valid_cut
from layout_engine.validation import fingerprint
from measure import _form, clear_strip


def _shape_id(nodes, plan):
    """Compare metric forms modulo translation, quarter turns, reflection and renaming."""
    cells = plan["boxes"]
    origin = [min(r[j] for r in cells.values()) for j in (0, 1)]
    extent = [max(r[j+2] for r in cells.values()) - origin[j] for j in (0, 1)]
    hashes = []
    for swap, flip_x, flip_y in product((0, 1), repeat=3):
        def point(pt):
            coords = [pt[j] - origin[j] for j in (0, 1)]
            x, y = (round(extent[j] - coords[j] if flip else coords[j], 6)
                    for j, flip in enumerate((flip_x, flip_y)))
            return (y, x) if swap else (x, y)

        rectangles = []
        for k, r in cells.items():
            a, b = point(r[:2]), point(r[2:])
            rectangles.append((nodes[k]["kind"], min(a[0], b[0]), min(a[1], b[1]),
                               max(a[0], b[0]), max(a[1], b[1])))
        openings = [(cut["kind"], cut["axis"] ^ swap, point(cut["point"]), cut["width"],
                     sorted(cut["roles"])) for cut in plan["doors"]]
        hashes.append(fingerprint([sorted(rectangles), sorted(openings)]))
    return min(hashes)


def _access(p, g, members, receivers, openings):
    """Start at each abstract receiver separately. Do not connect receivers to one another."""
    obligations = p["source_contract"]["destination_obligations"]
    through = {k for k in members if g["nodes"][k].get("transit")}
    nets, windows = {}, []
    for cut in openings:
        if cut["kind"] == "window":
            windows.append(cut)
            continue
        for role in cut["roles"]:
            nets.setdefault(role, nx.Graph()).add_edge(cut["a"], cut["b"])
    reached = {}
    for who, net in nets.items():
        reached[who] = set()
        for src in receivers.intersection(net):
            reached[who].update(members.intersection(distances(net, src, through)))
    missing = []
    counts = Counter()
    for k in sorted(members.intersection(p["rooms"])):
        for role in obligations[k]["roles"]:
            counts[role] += 1
            if k not in reached.get(role, set()):
                missing.append([role, k])
        if obligations[k]["patient_service_window"]:
            counts["service_window"] += 1
            if not any(c["b"] == k and "patient" in c["roles"]
                       and (c["a"] in reached.get("patient", set()) or c["a"] in receivers)
                       for c in windows):
                missing.append(["service_window", k])
    return dict(required=dict(counts), missing=missing, reached={k: sorted(v) for k, v in reached.items()})


def _residual(plan, receivers):
    """Separate open recess, enclosed hole and space occupied by a provisional receiver."""
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always", RuntimeWarning)
        env = enclosure(plan)
    axes = union_all([box(*r) for r in plan["boxes"].values()])
    outside = union_all([box(*r) for r in receivers.values()])
    holes = union_all(list(cavities(axes)))
    suspected = union_all([Polygon(v["outline"], v["holes"]) for v in env["voids"]])
    diagnostic = None
    if records:
        # A GEOS mitre buffer can warn on coincident edges. Preserve the warning
        # and compare the actual residual polygons on a micrometre grid.
        fixed = set_precision(axes, .000001)
        check, _ = recesses(fixed, plan, Polygon())
        if (not check.is_valid or not suspected.is_valid or fixed.symmetric_difference(axes).area > 1e-7
                or check.symmetric_difference(suspected).area > 1e-7):
            raise ValueError("Recess geometry unstable after numeric warning")
        diagnostic = dict(warnings=[str(w.message) for w in records], rechecked_m2=round(check.area, 4))
    return dict(
        numeric_diagnostic=diagnostic,
        axis_m2=env["axis_m2"], axis_holes=env["axis_holes"],
        enclosed_m2=round(holes.area, 4), wall_cavities_m2=env["wall_cavities_m2"],
        unassigned_m2=env["unassigned_m2"],
        open_recess_m2=round(suspected.difference(holes).area, 4),
        provisional_receiver_overlap_m2=round(suspected.intersection(outside).area, 4),
        voids=env["voids"], shallow_recesses=env["other_recesses"],
        note="按区域成员实际轮廓检查。凹口与闭孔可重合，不能求和或据此推断整层空隙。"
             "外接临时接收方与凹隙重合部分另列，未抵扣。",
    )


def inspect_region(p, d, part, r):
    """Return (member-only plan, diagnostics). No cuts or geometry means no drawing."""
    region = next(v for v in part["contract"]["regions"] if v["id"] == r["region"])
    g = d["graph"]
    members = set(region["members"])
    room_ids = members.intersection(p["rooms"])
    w = r["witness"]
    raw = w.get("boxes", {})
    errors = []
    result = dict(
        scope="同轮区域局部坐标，外接方向和共墙按抽象接收方复算，图中不显示抽象接收方。"
              "未验证整层、场地、入口、柱网、跨区通行及家具。净面积、净宽未扣柱。",
        region=r["region"], solver_status=r["status"], geometry_status="absent",
        member_count=len(members), room_count=len(room_ids), missing_members=sorted(members - raw.keys()),
        reference_pitch_m=d["concept"]["pitch"], columns=None, max_bay_m=None,
        entrances_verified=None, errors=errors,
    )
    if not raw or result["missing_members"]:
        errors.append("Missing actual member geometry")
        return None, result
    receivers = raw.keys() - members
    relations = [e for e in g["relations"] if e["a"] in members or e["b"] in members]
    needed = [e for e in relations if e["type"] in OPENINGS | {"wall"} and e["level"] == "must"]
    expected = {k for e in needed for k in (e["a"], e["b"])} - members
    result.update(receiver_ids=sorted(receivers), receiver_boxes={k: raw[k] for k in sorted(receivers)})
    if expected != receivers or any(e["type"] == "interface" for e in needed):
        errors.append("Receiver mismatch or actual entrance assigned to local region")
        return None, result
    cells = {k: raw[k] for k in sorted(members)}
    try:
        doors = cuts(g | dict(relations=needed), w)
    except Conflict as exc:
        result["geometry_status"] = "cuts_failed"
        errors.append(str(exc))
        return None, result

    plan = dict(version="orthogonal/1", boxes=cells, parts={k: [k] for k in cells},
                doors=doors, pitch=d["concept"]["pitch"])
    inside = [v for v in doors if v["a"] in members and v["b"] in members]
    links = [e for e in relations if e["a"] in members and e["b"] in members]
    nodes = {k: g["nodes"][k] for k in cells}
    specs = {k: d["sizes"][k] for k in cells}
    site = dict(size=[max(v[j] for v in raw.values()) for j in (2, 3)], building=True)
    # Receiver size is an abstract variable here. Review the real members against
    # the original sizes and validate all external cuts on the full shared wall.
    check = review(g | dict(nodes=nodes, relations=links), specs, site, plan | dict(doors=inside))
    errors.extend(check["errors"])
    parts = {k: [rect] for k, rect in raw.items()}
    boxes = [box(*v) for v in raw.values()]
    overlap = max(0, sum(b.area for b in boxes) - union_all(boxes).area)
    if overlap > 1e-6:
        errors.append("Overlap with provisional receiver or member")
    required = {e["id"]: e for e in needed if e["type"] in OPENINGS}
    valid = [v for v in doors if valid_cut(v, required[v["id"]], parts, site)]
    verified = {v["id"] for v in valid}
    errors.extend("Invalid or missing cut " + key for key in sorted(required.keys() - verified))
    for a, b in combinations(doors, 2):
        if dist(a["point"], b["point"]) + 1e-6 < (a["width"] + b["width"]) / 2 + .10:
            errors.append("Opening collision " + a["id"] + " " + b["id"])
    for e in needed:
        if e["type"] == "wall" and not any(wall[3] - wall[2] >= e.get("width", 1.1) - 1e-6
                                          for _, wall in contacts(e, parts, site)):
            errors.append("Missing required wall " + e["id"])
    access = _access(p, g, members, receivers, valid)
    errors.extend("Unreached " + who + " " + k for who, k in access["missing"])
    deviations = {k: round(check["areas"][k] - specs[k].get("programme_target", specs[k]["area"]), 4)
                  for k in sorted(room_ids)}
    strips = {k: clear_strip(cells[k], []) for k, n in nodes.items() if n.get("transit")}
    waiting = {k: clear_strip(cells[k], [], .6) for k in strips if nodes[k]["kind"] == "waiting"}
    residual = _residual(plan, result["receiver_boxes"])
    result.update(
        geometry_status="regional_only", pose_id=fingerprint(plan), shape_id=_shape_id(nodes, plan),
        rooms=sorted(room_ids),
        openings=len(doors), verified_cuts=len(verified),
        receiver_cuts=[v for v in doors if v not in inside],
        openings_by_kind=dict(Counter(v["kind"] for v in doors)),
        min_door_m=min((v["width"] for v in doors if v["kind"] == "door"), default=None),
        overlaps_m2=round(overlap, 6), net_m2=round(sum(check["areas"].values()), 4),
        net_by_space_m2=check["areas"], room_target_delta_m2=deviations,
        room_absolute_deviation_m2=round(sum(map(abs, deviations.values())), 4),
        min_strip_m=min(strips.values(), default=None), strip_widths_m=strips,
        waiting_after_0_6m_each_side_m=waiting, role_access=access,
        form=_form(g, plan, verified), **residual,
    )
    return plan, result
