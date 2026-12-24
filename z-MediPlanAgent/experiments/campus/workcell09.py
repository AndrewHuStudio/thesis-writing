"""Offline neighbourhood repair. Preserve the verified parent in every case.
No agent can publish one of these proposals without a new upstream review.
"""

from copy import deepcopy
from math import ceil
from pathlib import Path
import sys
from time import perf_counter
from ortools.sat.python import cp_model as cp
from layout_engine.concept_grid import review_with_grid
from layout_engine.validation import measure, fingerprint
from layout_engine.programme_area import effective
from layout_engine.layer_patch import schedule
from layout_engine.metric09 import refit, hull
from layout_engine.form_lines import spans
from layout_engine.openings import common
from layout_engine.joint_search import operations
from layout_engine.brief_grid import exterior
from tools.traffic_claims import commitments
from tools.floor_input import checked_graph
from agents.scale_design import usage
from .cards09 import data
from .campaign09 import setup, BATCH, write, log, offline


def eligible(g, room):
    return [r for r in g["relations"] if r["b"] == room and r["type"] == "door" and r["level"] == "must"]


def bridges(p, g, boxes):
    for k, room in p["rooms"].items():
        links = eligible(g, k)
        if len(links) != 2:
            continue
        patient = next((r for r in links if set(r["roles"]) == {"patient", "staff"}), None)
        dirty = next((r for r in links if r["roles"] == ["waste"]), None)
        if not patient or not dirty:
            continue
        both = [common(boxes[k], boxes[e["a"]]) for e in (dirty, patient)]
        if not all(both) or both[0][0] != both[1][0] or both[0][1] == both[1][1]:
            continue
        incoming = []
        for z, v in p["rooms"].items():
            edges = eligible(g, z)
            if (
                v["service"] == room["service"]
                and v["kind"] == room["kind"]
                and len(edges) == 1
                and edges[0]["a"] == patient["a"]
                and edges[0]["roles"] == patient["roles"]
            ):
                incoming.append(edges[0])
        links = [patient] + incoming
        # Only recompile implicit access from role policy. Explicit required
        # direct links, compulsory operating walls and user requirements stay.
        if len(links) < 2 or not all(
            r["source"] == "topology"
            and r["basis"] == "功能组接入策略及角色权限"
            and not r.get("requirements")
            for r in links
        ):
            continue
        yield links, both


def distribute(p, box, links, both, sizes, seed):
    # Fill the original treatment envelope with a secondary branch and its
    # served rooms. Existing contaminated-side opening remains compulsory.
    axis, origin, lo, hi = both[0]
    cross = 1 - axis
    sign = 1 if both[1][1] > origin else -1
    depth = abs(both[1][1] - origin)
    W = box[cross + 2] - box[cross]
    m = cp.CpModel()
    frontage = m.new_int_var(1, W - 26, "work depth")
    z = 0
    costs = []
    # The treatment branch may face either side, with no fixed wall coordinates.
    x = m.new_int_var(box[cross], box[cross + 2], "front")
    reverse = m.new_bool_var("branch on lower side")
    m.add(x == box[cross]).only_enforce_if(reverse.Not())
    m.add(x + frontage == box[cross + 2]).only_enforce_if(reverse)
    m.add(x <= hi - 17)
    m.add(x + frontage >= lo + 17)
    boxes = {}
    for edge in links:
        key = edge["b"]
        spec = sizes[key]
        short = ceil(10 * spec["short"] - 1e-6)
        width = m.new_int_var(short + 2, depth, key)
        m.add(frontage >= short + 2)
        a, b = width - 2, frontage - 2
        m.add(a * 100 <= 235 * b)
        m.add(b * 100 <= 235 * a)
        for (r, s), (t, u) in hull(ceil(100 * (spec["area"] + 0.24)), short):
            m.add((a - r) * (u - s) <= (b - s) * (t - r))
        area = m.new_int_var(0, depth * W, key)
        m.add_multiplication_equality(area, [a, b])
        deviation = m.new_int_var(0, depth * W + round(100 * p["rooms"][key]["area"]), "programme")
        m.add_abs_equality(deviation, area - round(100 * p["rooms"][key]["area"]))
        costs.append(deviation)
        y0, y1 = (origin + z, origin + z + width) if sign > 0 else (origin - z - width, origin - z)
        pos = [0] * 4
        pos[axis], pos[axis + 2], pos[cross], pos[cross + 2] = y0, y1, x, x + frontage
        boxes[key] = pos
        # Keep cumulative offsets independent. OR-Tools LinearExpr += can
        # mutate positions already recorded for the preceding slice.
        next_start = m.new_int_var(0, depth, "next slice")
        m.add(next_start == z + width)
        z = next_start
    m.add(z == depth)
    # An ordinary local distribution leg has no incentive to absorb surplus
    # at the expense of the clinical rooms.
    peak = m.new_int_var(0, depth * W, "largest residual")
    m.add_max_equality(peak, costs)
    m.minimize(sum(costs) + peak + depth * (W - frontage - 26))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = 0.35
    result = solver.solve(m)
    if result not in (cp.FEASIBLE, cp.OPTIMAL):
        return None
    branch = list(box)
    if solver.value(reverse):
        branch[cross + 2] = solver.value(x)
    else:
        branch[cross] = solver.value(x + frontage)
    return {k: [solver.value(t) / 10 for t in v] for k, v in boxes.items()}, [t / 10 for t in branch]


def side_branch(d):
    p = d["p"]
    plan = d["plan"]
    s = d["s"]
    seed = s["replay"]["seed"]
    boxes = spans(plan["boxes"])
    for links, both in bridges(p, s["intent"]["graph"], boxes):
        i = deepcopy(s["intent"])
        g = i["graph"]
        room = links[0]["b"]
        out = distribute(p, boxes[room], links, both, i["sizes"], seed)
        if not out:
            continue
        changed, branch = out
        parent = links[0]["a"]
        hub = "_branch_" + room
        g["nodes"][hub] = dict(
            name=p["rooms"][room]["activity"] + "分配",
            kind="traffic",
            transit=True,
            group=g["nodes"][room]["group"],
        )
        i["sizes"][hub] = dict(area=5.76, short=2.4, aspect=20, cap=p["gross"][1], programme_target=12)
        ids = [e["id"] for e in links]
        for e in g["relations"]:
            if e["id"] in ids:
                assert e["a"] == parent
                e.update(a=hub, source="layout-proposal", basis="同科次级分配，功能与角色沿用原接入策略")
                i["resolved"][e["b"]] = [
                    [hub if a == parent else a, mode] for a, mode in i["resolved"][e["b"]]
                ]
        g["relations"].append(
            dict(
                id="distribution/" + room,
                a=parent,
                b=hub,
                type="open",
                level="must",
                roles=links[0]["roles"],
                source="layout-proposal",
                basis="患者和医护支路，污物仍走原门",
            )
        )
        q = effective(p, i["area_policy"])
        i["graph"] = checked_graph(d["b"] | dict(problem=q), g, i["sizes"])
        i["proposal"] = dict(
            source_graph=fingerprint(s["intent"]["graph"]),
            graph=fingerprint(i["graph"]),
            requires_topology_confirmation=True,
            split=ids,
            subordinate=hub,
        )
        yield i, dict(boxes=plan["boxes"] | changed | {hub: branch}, gates=schedule(plan)), list(changed)


def focus(p, g, sizes, plan, check, widen):
    # Review programme pressure at work counters and clinical bridges only.
    active = set()
    for k, v in p["rooms"].items():
        low, high = v["range_m2"]
        area = check["areas"][k]
        if (
            v["activity"] in ("药库", "调剂", "取药", "护士站", "标本接收", "检验")
            and area < low
            or v["activity"] in ("换药",)
            and area > high
        ):
            active.add(k)
    owned = {g["nodes"][k]["group"] for k in active}
    active.update(k for k, v in g["nodes"].items() if v["group"] in owned)
    if widen:
        near = set()
        from layout_engine.openings import common
        from layout_engine.form_lines import spans

        rect = spans(plan["boxes"])
        for k in active:
            for other, box in rect.items():
                if other not in active and common(rect[k], box):
                    near.add(other)
        active.update(near)
    return active


def receiving(d):
    # A proposal only. Move a standalone staff destination to the collection
    # interface. Do not infer that a shared staff door is a transfer hatch.
    p = d["p"]
    plan = d["plan"]
    s = d["s"]
    seed = s["replay"]["seed"]
    rect = spans(plan["boxes"])
    from layout_engine.clinical09 import concerns
    from layout_engine.orthogonal import separate
    from layout_engine.parcel import Parcel
    from layout_engine.site import domain

    for alert in concerns(p, s["intent"], d["t"]):
        if alert["type"] != "标本交接" or len(alert["entities"]) != 2:
            continue
        collect, receive = alert["entities"]
        i = deepcopy(s["intent"])
        g = i["graph"]
        edges = eligible(g, receive)
        if len(edges) != 1:
            continue
        e = edges[0]
        if (
            e["roles"] != ["staff"]
            or e.get("requirements")
            or e["source"] != "topology"
            or e["basis"] != "功能组接入策略及角色权限"
        ):
            continue
        # A larger laboratory requires a separate review of workroom access.
        if any(r["activity"] == "检验" for r in p["rooms"].values()):
            continue
        front = next(
            (r["a"] for r in eligible(g, collect) if "staff" in r["roles"] and "patient" in r["roles"]), None
        )
        if not front:
            continue
        q = effective(p, i["area_policy"])
        m = cp.CpModel()
        pos = [m.new_int_var(0, 3000, receive) for j in range(4)]
        Parcel(domain(q), 0.24).contain(m, pos)
        spec = i["sizes"][receive]
        short = ceil(10 * spec["short"] - 1e-6)
        side = [pos[j + 2] - pos[j] - 2 for j in (0, 1)]
        for j in (0, 1):
            m.add(side[j] >= short)
            m.add(100 * side[j] <= 235 * side[1 - j])
        for (a, b), (u, v) in hull(ceil(100 * (spec["area"] + 0.24)), short):
            m.add((side[1] - b) * (u - a) >= (side[0] - a) * (v - b))
        for other, r in rect.items():
            if other == receive:
                continue
            if other in (front, collect):
                flags = []
                for j in (0, 1):
                    t = 1 - j
                    for a, b in ((pos, r), (r, pos)):
                        hit = m.new_bool_var("interface")
                        m.add(a[j + 2] == b[j]).only_enforce_if(hit)
                        m.add(a[t + 2] >= b[t] + 17).only_enforce_if(hit)
                        m.add(b[t + 2] >= a[t] + 17).only_enforce_if(hit)
                        flags.append(hit)
                m.add_exactly_one(flags)
            else:
                separate(m, [a[j + 2] <= b[j] for j in (0, 1) for a, b in ((pos, r), (r, pos))])
        # Work within the remaining floor allowance. Use actual envelope on review.
        old = rect[receive]
        available = round((p["gross"][1] - d["t"]["check"]["footprint"]) * 100) + (old[2] - old[0]) * (
            old[3] - old[1]
        )
        area = m.new_int_var(0, available, "envelope")
        m.add_multiplication_equality(area, [x + 2 for x in side])
        target = round(100 * p["rooms"][receive]["area"])
        net = m.new_int_var(0, available, "net")
        m.add_multiplication_equality(net, side)
        residual = m.new_int_var(0, max(target, available), "target")
        m.add_abs_equality(residual, net - target)
        m.minimize(residual)
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = seed
        solver.parameters.max_deterministic_time = 0.35
        if solver.solve(m) not in (cp.OPTIMAL, cp.FEASIBLE):
            continue
        old_edge = deepcopy(e)
        e.update(a=front, basis="本地提案，员工受控到访，须与原后场策略重新核对", source="layout-proposal")
        g["relations"].append(
            dict(
                id="staff-transfer/" + receive,
                a=collect,
                b=receive,
                type="door",
                level="must",
                roles=["staff"],
                source="layout-proposal",
                basis="标本交接独立工作门，不作公众通道，不代表专用传递窗",
            )
        )
        i["resolved"][receive] = [[front, "work"], [collect, "work"]]
        i["graph"] = checked_graph(d["b"] | dict(problem=q), g, i["sizes"])
        i["proposal"] = dict(
            source_graph=fingerprint(s["intent"]["graph"]),
            graph=fingerprint(i["graph"]),
            requires_topology_confirmation=True,
            replaced=old_edge,
            new_access=front,
        )
        yield i, dict(
            boxes=plan["boxes"] | {receive: [solver.value(v) / 10 for v in pos]}, gates=schedule(plan)
        ), [receive]


def local(d):
    i = d["s"]["intent"]
    p = d["p"]
    plan = d["plan"]
    g = i["graph"]
    sizes = i["sizes"]
    c = i["concept"]
    seed = d["s"]["replay"]["seed"]
    active = focus(p, g, sizes, plan, d["t"]["check"], False)
    if active:
        r = refit(p, g, sizes, c, plan, seed, 1, active)
        if "position" in r:
            yield i, r["position"], sorted(active)


def run(label, src, name, kind):
    f = BATCH / label
    start = perf_counter()
    d = data(label, src)
    s = d["s"]
    p = d["p"]
    original = d["plan"]
    assert d["r"]["database"] == s["replay"]["source"] and not s["replay"]["formal"]
    assert d["o"]["binding"] == s["replay"]["upstream"]
    trace = []
    for i, pos, active in {"branch": side_branch, "unit": local, "receive": receiving}[kind](d):
        seed = s["replay"]["seed"]
        changed = [k for k in p["rooms"] if pos["boxes"][k] != original["boxes"][k]]
        assert set(changed) <= set(active)
        row = review_with_grid(
            effective(p, i["area_policy"]), i["graph"], i["sizes"], pos, i["concept"]["pitch"], seed
        )
        event = dict(active=active, changed=changed, errors=list(row["errors"]), gaps=row.get("gaps", []))
        trace.append(event)
        if row["errors"]:
            continue
        plan = row["plan"]
        ck = measure(p, i, plan)
        event["errors"] = list(ck["errors"])
        if ck["errors"]:
            continue
        op = operations(p, i, plan, ck)
        entry = exterior(p, plan, i)
        event["errors"] += op["issues"] + entry["alerts"]
        if event["errors"] or op["entry"]["review"]:
            continue
        trial = dict(
            plan=plan, check=ck, errors=[], usage_scope=usage(ck, p, d["b"]), claims=commitments(i, ck)
        )
        solver = dict(
            compiled=i["graph"],
            geometry_input=i["concept"],
            initial=dict(plan=original, plan_id=d["t"]["check"]["plan_id"]),
            operations=op,
            site_check=entry,
        )
        rep = s["replay"] | dict(
            type=kind,
            formal=False,
            parent=src,
            trace=trace,
            seconds=round(perf_counter() - start, 3),
            proposed_graph=i.get("proposal"),
        )
        proposal = dict(
            intent=i, sources=s["sources"], trials=[trial], search=[dict(solver=solver)], replay=rep
        )
        write(f / name, proposal)
        log(
            f"{label} 本地候选 {name}。源自 {src}，{kind}，位置或尺寸变化 {len(changed)} 间，{ck['footprint']}㎡。已复核实门、行程与全楼。仅提案，不写入正式库。"
        )
        print(name, changed, ck["footprint"])
        return
    write(f / (name + ".blocked"), dict(parent=src, trace=trace))
    log(f"{label} {kind} 未通过，保留 {src}。")
    print("blocked", str(trace)[:420])


if __name__ == "__main__":
    setup()
    sys.addaudithook(offline)
    run(*sys.argv[1:])
