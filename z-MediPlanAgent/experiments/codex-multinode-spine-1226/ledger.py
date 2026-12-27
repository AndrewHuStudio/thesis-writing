"""Independent 193-room first-turn bounds. Uses only one registered study receipt.

Distances in the combinatorial proof are integer decimetres. Only approved
local cells are rigid. No positions or shared column grid are assumed.
"""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from math import ceil, floor, isqrt
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout_engine.coordination_graph import rotations
from layout_engine.floor_policy import axis_limit, member_floor, occupied
from layout_engine.openings import common
from layout_engine.orthogonal import FACES
from layout_engine.traffic import OPENINGS
from layout_engine.validation import fingerprint
from importlib import import_module

clear_strip = import_module("experiments.codex-layout-independent-1226.measure").clear_strip


def span(edge):
    """Same integer projection as orthogonal.contact and coordinate's exterior margin."""
    kind = edge["type"]
    width = edge.get("width", 1.8 if kind == "open" else 1.1)
    if kind == "interface":
        # Primary gates may need 5 dm more at each end in the guarded full check.
        return 2 * (ceil(width * 5) + 6)
    if kind == "wall":
        return ceil(edge.get("width", 1.2) * 10 - 1e-7)
    return 2 * (ceil(ceil(width * 10) / 2) + 3)


def strip(cells, end, face):
    """One unbroken row of occupied material from the actual receiving room."""
    j = 1 - face % 2
    r = cells[end]
    intervals = sorted((v[j], v[j+2]) for v in cells.values() if v[face] == r[face])
    groups = []
    for lo, hi in intervals:
        if groups and groups[-1][1] >= lo:
            groups[-1][1] = max(groups[-1][1], hi)
        else:
            groups.append([lo, hi])
    (a, b), = [pair for pair in groups if pair[0] <= r[j] and pair[1] >= r[j+2]]
    return dict(face=FACES[face], line_dm=r[face], run_dm=[a, b],
                end_dm=[r[j], r[j+2]], tails_dm=[r[j]-a, b-r[j+2]], size_dm=b-a)


def actual(result, edge, host, room):
    """Adjacency length and post deductions on one independent local receiver only."""
    plan = result["plan"]
    boxes, columns = plan["boxes"], plan["columns"]
    cut, = [q for q in plan["doors"] if q["id"] == edge["id"]]
    axis, c, low, high = common(boxes[host], boxes[room])
    point, width = cut["point"], cut["width"]
    assert edge["id"] in result["review"]["verified"]
    assert cut["kind"] == edge["type"] and cut["axis"] == axis and point[axis] == c
    assert low <= point[1-axis] - width/2 < point[1-axis] + width/2 <= high
    assert not any(abs(p[axis]-c) < .65-1e-7 and abs(p[1-axis]-point[1-axis]) < width/2+.26-1e-7
                   for p in columns)
    return dict(local_shared_m=round(high-low, 4), cut_m=width, at_m=point,
                room_strip_m=clear_strip(boxes[room], columns),
                temporary_receiver_strip_m=clear_strip(boxes[host], columns))


def measure(compiled, part):
    edges = {e["id"]: e for e in compiled["graph"]["relations"]}
    compat = part["port_compatibility"]
    contacts, records, used = {}, {}, set()
    for region in part["local"]:
        if not region["offer"]:
            continue
        key, o, w = region["region"], region["offer"], region["witness"]
        members = set(o["result"]["plan"]["boxes"])
        assert not used.intersection(members)
        used.update(members)
        areas = []
        rec = records[key] = dict(members=sorted(members), slots=[])
        if w.get("mode") != "joint":
            cells, _ = next(rotations(o))
            rec["axis_floor_dm2"] = occupied(cells)
            continue
        h = w["topology"]
        rec.update(service=h["feedback"]["service"], patient=h["patient"], staff=h["staff"])
        slots = compat["joint_slots"][key]
        good = [q for q in w["candidates"] if q["result"]["accepted"]]
        assert len(good) == len(slots)
        domain = set(compat["domains"][key])
        seen = set()
        for slot, (q, ports) in enumerate(zip(good, slots)):
            poses = sorted(i for i in domain if i // 8 == slot)
            if not poses:
                continue
            seen.update(poses)
            # The eight transforms preserve lengths, coplanarity and absolute tail minima.
            boxes = {k: q["cp"]["boxes"][k] for k in members}
            offer = dict(ports=ports, result=dict(plan=dict(boxes=boxes)))
            cells, faces = next(rotations(offer))
            areas.append(occupied(cells))
            readings = {}
            assert len(faces) == 2
            for eid, side in faces.items():
                e = edges[eid]
                host, room = (e["a"], e["b"]) if e["b"] in members else (e["b"], e["a"])
                assert (host, room) in {(h["patient"], h["wait"]), (h["staff"], h["work"])}
                value = strip(cells, room, side)
                assert value["end_dm"][1] - value["end_dm"][0] >= span(e)
                value.update(actual(q["result"], e, host, room))
                readings[eid] = value
                contacts.setdefault(eid, dict(region=key, host=host, room=room, readings=[]))["readings"].append(value)
            a, b = readings.values()
            same = all(a[k] == b[k] for k in ("face", "line_dm", "run_dm"))
            rec["slots"].append(dict(slot=slot, legal_poses=poses, axis_dm2=areas[-1],
                                     continuous_coplanar=same, ports=readings))
        assert seen == domain and areas
        rec["axis_floor_dm2"] = min(areas)
    return contacts, records, used


@lru_cache(maxsize=None)
def axes(area, cap, short, aspect=2.35):
    """All unordered skeleton axis pairs accepted by dimensions(spec.area + 1)."""
    lo = ceil(100 * (area + 1) - 1e-7)
    hi = floor(100 * cap + 1e-7)
    a = ceil(10 * short - 1e-7)
    scale = round(aspect * 100)
    return [(x+2, y+2) for x in range(a, isqrt(hi)+1)
            for y in range(max(x, (lo+x-1)//x), min(hi//x, scale*x//100)+1)]


def allocation(items):
    """Distinct regions cannot overhang the same corner.

    Two perpendicular overhangs would fill the same exterior 1 dm square.
    Two on the same face share its end. With one overhang the opposite
    tail remains; with two, discount both tails for a relaxed bound.
    """
    best = {0: (0, {})}
    for eid, row in items.items():
        states = {}
        for spent, (cost, used) in best.items():
            for ends, charge in enumerate(row["charges_dm"]):
                count = spent + ends
                if count <= 4 and (count not in states or cost+charge < states[count][0]):
                    states[count] = (cost+charge, used | {eid: ends})
        best = states
    choice = min(best, key=lambda j: best[j][0])
    return dict(by_corners_dm={str(k): v[0] for k, v in best.items()},
                lower_dm=best[choice][0], corners=choice, relaxed_end_counts=best[choice][1])


def receiver(host, spec, edges, contacts, hint=None):
    items = {}
    other_rooms, owners = set(), set()
    for e in edges:
        if host not in (e["a"], e["b"]):
            continue
        other = e["b"] if e["a"] == host else e["a"]
        # Repeated cuts on one surface must not be added as different occupants.
        assert other not in other_rooms
        other_rooms.add(other)
        cost = span(e)
        eid = e["id"]
        item = items[eid] = dict(other=other, kind=e["type"], required_dm=cost, charges_dm=[cost])
        if e["type"] == "interface":
            item["fixed_face"] = e["face"]
        if eid in contacts:
            data = contacts[eid]
            assert data["room"] == other and data["region"] not in owners
            owners.add(data["region"])
            runs = data["readings"]
            full = min(r["size_dm"] for r in runs)
            tail = min(min(r["tails_dm"]) for r in runs)
            item.update(region=data["region"], charges_dm=[full, cost+tail, cost])
    limits = allocation(items)
    dims = axes(**{k: spec[k] for k in ("area", "cap", "short", "aspect") if k in spec})
    maximum = max(2*sum(s) for s in dims)
    lower = limits["lower_dm"]
    widest = max((i["required_dm"] for i in items.values()), default=0)
    possible = [(x*y, [x, y]) for x, y in dims if 2*(x+y) >= lower and y >= widest]
    info = dict(items=items, **limits, max_dm=maximum, deficit_dm=max(0, lower-maximum),
                extreme_dm=[d for d in dims if 2*sum(d) == maximum],
                min_area_dm2=min(possible)[0] if possible else None,
                open_on_long_only_below_dm=max((v["required_dm"] for v in items.values()
                                                if v["kind"] == "open"), default=0))
    if hint is not None:
        spans = [hint[j+2] - hint[j] for j in (0, 1)]
        info.update(hint_axes_dm=spans, hint_perimeter_dm=sum(spans)*2,
                    hint_deficit_dm=max(0, lower-sum(spans)*2))
    return info


def sides(items, dims):
    """Relaxed witness for 4 individual side capacities and 4 shared corner bits."""
    x, y = dims
    lengths = (y, x, y, x)
    order = sorted(items, key=lambda k: ("fixed_face" not in items[k], -items[k]["charges_dm"][0]))
    # One end overhang uses one of the two incident corners. Both ends
    # overhanging consumes this entire side, even when the opening is small.
    @lru_cache(maxsize=None)
    def fill(index, free, mask):
        if index == len(order):
            return {}
        key = order[index]
        item = items[key]
        for face in item.get("fixed_face", FACES):
            i = FACES.index(face)
            if free[i] < item["required_dm"]:
                continue
            a, b = 1 << i, 1 << ((i-1) % 4)
            for count, cost in enumerate(item["charges_dm"]):
                if count == 2:
                    cost = lengths[i]
                if cost > free[i]:
                    continue
                for corners in ((0,), (a, b), (a | b,))[count]:
                    if corners & mask:
                        continue
                    remaining = list(free)
                    remaining[i] -= cost
                    ok = fill(index+1, tuple(remaining), mask | corners)
                    if ok is not None:
                        return ok | {key: dict(face=face, minimum_dm=cost, corner_mask=corners)}
        return None
    result = fill(0, lengths, 0)
    fill.cache_clear()
    return result


def strengthen(info, spec, sizes, search):
    """Add unsplit neighbours' short dimensions. Retain the weaker bound for comparison."""
    terms = {}
    for eid, row in info["items"].items():
        other = row["other"]
        costs = row["charges_dm"]
        if other in sizes and "region" not in row:
            assert sizes[other].get("parts", 1) == 1
            short = ceil(10 * sizes[other]["short"] - 1e-7) + 2
            if short > costs[0]:
                # It either pays its whole short side or crosses at least one corner.
                costs = [short, costs[0]]
        terms[eid] = row | dict(charges_dm=costs)
    limit = allocation(terms)
    limit["short_adjusted_dm"] = {k: r["charges_dm"] for k, r in terms.items()
                                  if r["charges_dm"] != info["items"][k]["charges_dm"]}
    limit["deficit_dm"] = max(0, limit["lower_dm"] - info["max_dm"])
    info["with_neighbors"] = limit
    if "hint_axes_dm" in info:
        witness = sides(terms, info["hint_axes_dm"]) if info["hint_perimeter_dm"] >= limit["lower_dm"] else None
        limit.update(hint_shortfall_dm=max(0, limit["lower_dm"] - info["hint_perimeter_dm"]),
                     hint_sides_possible=witness is not None, hint_sides=witness)
    if not search or limit["deficit_dm"]:
        return
    dims = axes(**{k: spec[k] for k in ("area", "cap", "short", "aspect") if k in spec})
    pairs = sorted((x*y, x, y) for x, y in dims if 2*(x+y) >= limit["lower_dm"])
    has_gate = any("fixed_face" in row for row in terms.values())
    for area, x, y in pairs:
        for option in ((x, y), (y, x)) if has_gate else ((x, y),):
            witness = sides(terms, option)
            if witness is not None:
                limit.update(min_axis_dm2=area, example_dm=option, example=witness)
                return
    limit.update(min_axis_dm2=None)


def coplanar(records, root=None):
    pairs = defaultdict(list)
    for key, rec in records.items():
        if rec["slots"]:
            pairs[(rec["patient"], root or rec["staff"])].append(key)
    checks = []
    for (public, staff), groups in sorted(pairs.items()):
        forced = [k for k in groups if all(r["continuous_coplanar"] for r in records[k]["slots"])]
        optional = [k for k in groups if any(r["continuous_coplanar"] for r in records[k]["slots"])]
        checks.append(dict(public=public, staff=staff, groups=groups, forced=forced, possible=optional,
                           excess=max(0, len(forced)-2), excess_if_all_flat=max(0, len(optional)-2)))
    return checks


def run(study_path):
    path = Path(study_path)
    raw = path.read_bytes()
    study = json.loads(raw)
    d = study["compiled"]
    trial = study["geometry_trial"]
    event = trial["search"]["events"][0]
    part = event["position"]["partition"]
    net = d["staff_network"]
    g = d["graph"]
    assert study["intent"]["staff_network"]["0"] == net
    assert d["compile_receipt"]["graph_sha256"] == fingerprint(g)
    contacts, records, used = measure(d, part)
    edges = [e for e in g["relations"] if e["level"] == "must" and e["type"] in OPENINGS | {"wall"}]
    skeleton = set(part["contract"]["skeleton"])
    assert not used & skeleton
    hints = part["joint_macro"].get("capacity_refinement", {}).get("hint", {})
    nodes = {k: receiver(k, d["sizes"][k], edges, contacts, hints.get(k)) for k in sorted(skeleton)}
    for k, info in nodes.items():
        strengthen(info, d["sizes"][k], d["sizes"], True)
    root = net["root"]
    relocated = {eid for ids in net["nodes"].values() for eid in ids}
    merged = []
    for e in edges:
        if e["id"] in relocated:
            a, b = [root if e[k] in net["nodes"] else e[k] for k in ("a", "b")]
            e = e | dict(a=a, b=b)
        elif e["a"] in net["nodes"] and e["b"] in net["nodes"]:
            assert e["type"] == "open" and [e["a"], e["b"]] in net["connections"]
            continue
        merged.append(e)
    single = receiver(root, d["sizes"][root], merged, contacts)
    strengthen(single, d["sizes"][root], d["sizes"], False)
    nongate = receiver(root, d["sizes"][root], [e for e in merged if e["type"] != "interface"], contacts)
    single.update(without_gate_lower_dm=nongate["lower_dm"], coplanarity=coplanar(records, root))
    remaining = set(d["sizes"]) - used - skeleton
    rest = sum(member_floor(d["sizes"][k]) for k in remaining)
    fixed = sum(r["axis_floor_dm2"] for r in records.values())
    skeleton_min = sum(v["min_area_dm2"] or member_floor(d["sizes"][k]) for k, v in nodes.items())
    limit = axis_limit(d["problem"])
    extra = {k: v["with_neighbors"]["min_axis_dm2"] - v["min_area_dm2"] for k, v in nodes.items()
             if v["with_neighbors"].get("min_axis_dm2")}
    bound = fixed+rest+skeleton_min
    area = dict(used_nodes=len(used), local_m2=fixed/100, remaining_nodes=len(remaining),
                remaining_m2=rest/100, skeleton_nodes=len(nodes), skeleton_m2=skeleton_min/100,
                floor_m2=bound/100, limit_m2=limit/100, slack_m2=(limit-bound)/100,
                with_staff_sides_m2=(bound+sum(extra[k] for k in net["nodes"] if k in extra))/100,
                with_all_sides_m2=(bound+sum(extra.values()))/100,
                all_sides_slack_m2=(limit-bound-sum(extra.values()))/100)
    return dict(study_sha256=sha256(raw).hexdigest(), network_sha256=fingerprint(net),
                turn=event["turn"], status=event["position"]["status"], local=records,
                nodes=nodes, coplanarity=coplanar(records), axis_area=area, merged_single=single,
                scope="Conditional on first-turn rigid offers. Bounds alone do not establish fit. "
                      "Local receiver coordinates and columns are temporary. Hints are not floor coordinates. "
                      "Single comparison reassigns identical accepted contacts without the extra interlinks.")


if __name__ == "__main__":
    data = run(sys.argv[1])
    if len(sys.argv) > 2:
        with Path(sys.argv[2]).open("x", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)
    else:
        print(json.dumps(data, ensure_ascii=False, allow_nan=False))
