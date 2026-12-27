"""Offline post and net-dimension readback. No edits to the regional plan or its working graph."""
from itertools import combinations
import json
from math import dist
import sys

from inventory import OUT, inputs, save
from layout_engine.boundaries import INTERIOR
from layout_engine.building_review import check_posts
from layout_engine.metric_precision import box, same_axis
from layout_engine.packing import Conflict
from layout_engine.post_grid import posts
from layout_engine.traffic_review import valid_cut
from layout_engine.validation import fingerprint
from measure import clear_strip
from shapely import LineString, union_all


def verify(p, d, plan, m, seed, *, protect=False):
    """One 7.8 m local grid attempt, retaining every original cut including receiver ports."""
    errors = []
    rec = dict(seed=seed, extra=None, workers=1, budget=1)
    out = dict(
        scope="离线区域独立试柱。保留局部接收方开口，未接入整层柱网。"
              "候诊两边各0.6m后余3m为v11假设，单独统计，不替代当前合同的净短边要求。",
        region=m["region"], pose_id=m.get("pose_id"), solver=rec,
        status="no_geometry", actual=None, errors=errors, original_region_errors=m["errors"],
        net_m2=None, area_violations=None, min_strip_m=None, min_waiting_after_seats_m=None,
    )
    if not plan:
        return out
    if fingerprint(plan) != m["pose_id"] or m["reference_pitch_m"] != 7.8:
        raise ValueError("Mismatched regional pose or reference pitch")
    try:
        source = plan
        if protect:
            widths = {k:d["sizes"][k]["short"] for k in plan["boxes"] if d["graph"]["nodes"][k].get("transit")}
            source = plan | dict(_strip_widths=widths)
        actual = posts(source, 7.8, seed, None, rec)
    except Conflict as exc:
        errors.append(str(exc))
        return out | dict(status="no_support_witness")
    cols = actual["columns"]
    cells = plan["boxes"]
    shape = union_all([box(*b) for b in cells.values()])
    report = check_posts(plan | actual, shape, errors)
    obstacles = union_all([box(x-.18, y-.18, x+.18, y+.18) for x, y in cols])
    parts = {k: [r] for k, r in (cells | m["receiver_boxes"]).items()}
    requirements = {e["id"]: e for e in d["graph"]["relations"]}
    blocked = []
    for door in plan["doors"]:
        if not valid_cut(door, requirements[door["id"]], parts, dict(columns=cols)):
            errors.append("Invalid cut " + door["id"])
        for k in (door["a"], door["b"]):
            if k not in cells:
                continue
            point, j = door["point"], door["axis"]
            landing = list(point)
            landing[j] += .4 if same_axis(point[j], cells[k][j]) else -.4
            line = LineString([box(*cells[k]).centroid, landing, point])
            if line.intersects(obstacles):
                blocked.append([door["id"], k])
                errors.append("Blocked centre line " + door["id"] + " " + k)
    areas, bad, widths, too_narrow, waiting = {}, [], {}, [], {}
    targets = {}
    for k, r in cells.items():
        spec = d["sizes"][k]
        net = box(*r).buffer(-INTERIOR, join_style="mitre").difference(obstacles)
        areas[k] = round(net.area, 4)
        if not spec["area"] - .001 <= net.area <= spec["cap"] + .001:
            bad.append(k)
            errors.append("Net area " + k)
        if k in p["rooms"]:
            targets[k] = round(net.area - spec.get("programme_target", spec["area"]), 4)
        node = d["graph"]["nodes"][k]
        if node.get("transit"):
            widths[k] = clear_strip(r, cols)
            if widths[k] < spec["short"] - 1e-6:
                too_narrow.append(k)
                errors.append("Straight strip below contract short side " + k)
            if node["kind"] == "waiting":
                waiting[k] = clear_strip(r, cols, .6)
    spans = [round(dist(cols[i], cols[j]), 6) for i, j in actual["bays"]]
    total = round(sum(areas.values()), 4)
    return out | dict(
        actual=actual, status="post_conflict" if errors else "local_posts_checked",
        count=len(cols), bay_count=len(spans), max_bay_m=max(spans, default=None),
        max_shift_m=report.get("max_shift"), free_posts=report["free_posts"],
        min_column_distance_m=min((round(dist(a, b), 6) for a, b in combinations(cols, 2)), default=None),
        door_hits=report["door_hits"], blocked_centre_lines=blocked,
        net_m2=total, net_by_space_m2=areas, post_loss_m2=round(m["net_m2"]-total, 4),
        room_absolute_deviation_m2=round(sum(map(abs, targets.values())), 4),
        area_violations=bad, strip_widths_m=widths, min_strip_m=min(widths.values(), default=None),
        below_short_after_posts=too_narrow, waiting_after_seats_m=waiting,
        min_waiting_after_seats_m=min(waiting.values(), default=None),
        below_v11_waiting_assumption=[k for k, w in waiting.items() if w < 3 - 1e-6],
    )


def batch(label, *, protect=False):
    """Return turn-indexed readbacks and archive separately, never overwrite an existing result."""
    folder = OUT / label
    target = folder / ("protected_checks.json" if protect else "post_checks.json")
    if target.exists():
        raise FileExistsError(target)
    p, d = inputs(193)
    result = []
    for row in json.loads((folder / "regions.json").read_bytes()):
        turn = row["inventory"]["turn"]
        cases = {k: verify(p, d, v["plan"], v["audit"], 17 + turn, protect=protect) | dict(admitted=v["admitted"])
                 for k, v in row["regions"].items()}
        result.append(dict(turn=turn, regions=cases))
    save(target, result)
    return result


if __name__ == "__main__":
    from collections import Counter

    for label in sys.argv[1:]:
        checks = batch(label)
        print(label, [dict(Counter(v["status"] for v in t["regions"].values())) for t in checks],
              flush=True)
