"""Experimental second topology. Partition a service catchment into two distinct branches.

Allocate clinical wings to a variable courtyard perimeter, with an independent rear
service wing. There is no patient bypass of the assigned hall.
"""

from itertools import groupby
from functools import lru_cache, partial
from random import Random
from time import perf_counter
from shapely import box
from core.tools import ToolError
from tools.layout07.districts import divide
from tools.layout07.fabric import Fabric, reception, frontage, load_bank
from tools.layout07.network import review
from tools.layout07.search import materialize, locate, oriented_site, turn
from tools.layout07 import value
from tools.layout_network.program import Unsupported
from tools.layout_units import service_project
from .relay import restrict
from .audit import verify
from .run import commission, ROOT, write, issue, Store, validate_value, DESIGN_BRIEF, OPTIONS, fingerprint


@lru_cache(None)
def section(hall, depth, controlled):
    # Split the corridor head into a public portal and, where commissioned, a staff portal.
    for i in range(401):
        for s in (1, -1):
            aisle = round((3.8 if controlled else 2.6) + s * i / 1000, 3)
            inner = round(aisle / 2 if controlled else aisle, 3)
            width = round(2 * (depth + inner), 3)
            offset = round(hall / width, 3)
            if (
                3.2 <= offset
                and (not controlled or 1.8 <= inner <= aisle - 1.8 + 1e-6)
                and abs(width * offset - hall) <= 0.00499
            ):
                return aisle, inner, offset
    raise Unsupported("No feasible two-door hall section")


def banks(pod, depth):
    # Keep all instances of a consultation row at the same host. Balance depths on
    # opposing banks and reserve outer façades for doctors' rooms.
    sides = [[], [], [], []]
    bundles = [
        list(v) for k, v in groupby(sorted(pod.members, key=lambda r: r.node), key=lambda r: r.node)
    ]
    loads = [0] * 4
    for bundle in sorted(bundles, key=lambda a: (a[0].kind != "consultation", -sum(r.area for r in a))):
        first = bundle[0]
        slot = min(
            range(4), key=lambda j: loads[j] + (80 if j in (1, 2) and first.kind == "consultation" else 0)
        )
        # A long row may use opposed faces on its own branch. Penalize loss of outer exposure.
        for r in bundle:
            k = slot
            if first.kind == "consultation" and loads[slot] - loads[slot ^ 1] > 10:
                k = slot ^ 1
            sides[k].append(r)
            loads[k] += round(r.area / depth, 3)
    for group in sides:
        group.sort(key=lambda r: (r.kind != "nurse_station", r.kind != "consultation", not r.public, r.id))
    return sides


def bay(pod, i, d, controlled):
    aisle, inner, offset = section(pod.hall.area, d, controlled)
    pitch = round(2 * d + aisle, 3)
    width = round(2 * pitch, 3)
    shapes = {pod.hall.id: box(pitch - d - inner, 0, pitch + d + inner, offset)}
    names = {}
    edges = []
    lanes = banks(pod, d)
    for j in (0, 1):
        a = round(d + j * pitch, 3)
        b = round(a + aisle, 3)
        node = f"pod{i}" if j == 0 else f"pod{i}_sub"
        names[node] = "诊区廊" if j == 0 else "分区廊"
        edges.append((pod.hall.node, node))
        ends = []
        for side in (0, 1):
            x = round(a - d, 3) if side == 0 else b
            y = offset
            for r in lanes[2 * j + side]:
                length = round(r.area / d, 3)
                if length < 1.75 or (r.kind == "consultation" and length < 3.35):
                    raise Unsupported("No space for clinical furniture")
                z = round(y + length, 3)
                shapes[r.id] = box(x, y, round(x + d, 3), z)
                y = z
                edges.append((r.node, node))
            ends.append(y)
        if max(ends) <= offset:
            raise Unsupported("Unoccupied branch")
        shapes[node] = box(a, offset, b, max(ends))
        if controlled:
            work = f"work_{node}"
            names[work] = "医护口"
            x1, x2 = (a, round(b - inner, 3)) if j == 0 else (round(a + inner, 3), b)
            shapes[work] = box(x1, 0, x2, offset)
            edges.extend([(node, work), ("main", work)])
    edges.append(("main", pod.hall.node))
    return width, shapes, names, edges


def service_wing(f, x, top):
    # Pair the two ends of the controlled access with supply and staff accommodation.
    banks = [[], []]
    for r in sorted(
        f.zoning.back, key=lambda r: (r.kind not in {"sterile_supply", "waste_handling"}, -r.area)
    ):
        if r.kind in {"sterile_supply", "waste_handling"}:
            side = int(r.kind == "waste_handling")
        else:
            side = int(len(banks[1]) < len(banks[0]))
        banks[side].append(r)
    length = max(frontage(v, 5) for v in banks)
    if not length:
        raise Unsupported("Missing backstage destinations")
    y = round(top + length, 3)
    f.put("returnway", (x - 2, top, x + 2, y), "后勤廊")
    f.connect("returnway", "arc_far")
    two = "logistics" in f.zoning.roles
    f.exit("staff", x - 1.8 if two else x, y, 3.6, 4, 1, "returnway")
    if two:
        f.exit("logistics", x + 1.8, y, 3.6, 4, 1, "returnway")
    for j, rows in enumerate(banks):
        u = x - 7 if j == 0 else x + 2
        end = y
        for r in rows:
            a = round(end - r.area / 5, 3)
            f.attach(r, (u, a, u + 5, end), "returnway")
            end = a


def perimeter(z, units, arrangement, flip):
    f = Fabric(z)
    banks = reception(z, flip)
    limits = [frontage(bank, 5) + 2.4 for bank in banks]
    controlled = "staff" in z.roles
    sizes = {k: w[0] for k, w in enumerate(units)}
    sizes[-1] = sum(limits)
    sizes[-2] = 14
    gap = 3.6
    spans = [sum(sizes[j] for j in line) + gap * max(0, len(line) - 1) for line in arrangement]
    ring = 3.0
    width = round(max(2 * ring + 6.2, *spans[:2]), 3)
    height = round(2 * ring + max(6.2, *spans[2:]), 3)
    f.put("street", (0, 0, width, ring), "门诊大厅")
    f.put("arc_far", (0, height - ring, width, height), "环廊")
    for key, u in [("arc_left", 0), ("arc_right", width - ring)]:
        f.put(key, (u, ring, u + ring, height - ring), "环廊")
        f.connect("street", key)
        f.connect("arc_far", key)
    for side, (axis, host) in enumerate(
        [((0, -1), "street"), ((0, 1), "arc_far"), ((-1, 0), "arc_left"), ((1, 0), "arc_right")]
    ):
        center = (width if side < 2 else height) / 2
        cur = round(center - spans[side] / 2, 3)
        for index in arrangement[side]:
            size = sizes[index]
            if index == -1:
                center_x = round(cur + limits[0], 3)
                f.exit("patient", center_x, 0, 4.8, 5, -1, host)
                for j, bank in enumerate(banks):
                    sign = 1 if j else -1
                    load_bank(f, bank, width, host, 5, -5, sign, center_x + 2.4 * sign)
            elif index == -2:
                service_wing(f, round(cur + size / 2, 3), height)
            else:
                w, shapes, names, edges = units[index]
                org = [(cur + w, 0), (cur, height), (0, cur), (width, cur + w)][side]
                f.names.update(names)
                for k, g in shapes.items():
                    f.put(k, turn(g, org, axis).bounds)
                for a, b in edges:
                    f.connect(host if a == "main" else a, b)
                key = z.pods[index].hall.node
                f.facade[key] = [side, cur, w, max(g.bounds[3] for g in shapes.values())]
                f.modes[key] = "twin"
            cur = round(cur + size + gap, 3)
    f.log.update(perimeter=arrangement, court=[width - 2 * ring, height - 2 * ring], controlled=controlled)
    # Where a transverse shortcut can preserve both courts, place it near the public entry.
    if width >= 2 * ring + 2 * 6.2 + 2.6:
        x = round(min(width - ring - 7.5, max(ring + 7.5, center_x)), 3)
        f.put("crossing", (x - 1.3, ring, x + 1.3, height - ring), "横廊")
        f.connect("street", "crossing")
        f.connect("arc_far", "crossing")
    return f


def walking_proxy(f):
    """Project actual potential doorway midpoints, without using wall centres as route nodes."""
    from math import dist
    from itertools import combinations
    from collections import defaultdict
    import networkx as nx

    by_node = defaultdict(list)
    g = nx.Graph()
    start = f.zoning.roles["patient"]["id"].split(":")[1]
    slots = {p.hall.node: p.hall.id for p in f.zoning.pods}
    slots.update({k: k for k in f.names if k != "returnway" and not k.startswith("work_")})
    for a, b in sorted(f.edges):
        if a not in slots or b not in slots:
            continue
        c = f.shapes[slots[a]].intersection(f.shapes[slots[b]]).centroid
        if c.is_empty:
            raise Unsupported("No overlap at portal")
        for k in (a, b):
            by_node[k].append((c.x, c.y))
    for keys in by_node.values():
        for a, b in combinations(keys, 2):
            g.add_edge(a, b, weight=dist(a, b))
    costs = nx.single_source_dijkstra_path_length(g, by_node[start][0])
    loads = []
    for p in f.zoning.pods:
        entry = min(costs[k] for k in by_node[p.hall.node])
        h = f.shapes[p.hall.id].centroid
        loads.extend(
            entry + h.distance(f.shapes[r.id].centroid) for r in p.members if r.kind == "consultation"
        )
    return 2 * max(loads) + sum(loads) / len(loads) + sum(f.shapes[k].area for k in f.names) / 15


def plans(z, d, rng):
    staff = "staff" in z.roles
    units = [bay(pod, i, d, staff) for i, pod in enumerate(z.pods)]
    widths = [u[0] for u in units]
    # A beam maintains alternative load splits instead of a site-specific order.
    # The long service wing can share a side with medical suites.
    n = len(z.pods)
    choices = [([[-1], [-2] if staff else [], [], []], (0, 0, 0, 0))]
    order = list(range(n))
    rng.shuffle(order)
    for i in order:
        best = {}
        for layout, counts in choices:
            for side in range(4):
                arr = [line.copy() for line in layout]
                arr[side].insert(rng.randrange(len(arr[side]) + 1), i)
                nxt = tuple(k + int(j == side) for j, k in enumerate(counts))
                best[nxt] = arr

        def priority(ct):
            a, b, c, e = ct
            x = max(20 + (widths[i] + 6.2) * a, 14 * staff + (widths[i] + 6.2) * b)
            y = max(c, e) * (widths[i] + 6.2) + 1
            return 2 * (x + y) + abs(x - y) * 0.6 + 8 * abs(c - e) + rng.random() * 30

        choices = [(best[k], k) for k in sorted(best, key=priority)[:14]]
    for arr, _ in choices:
        front = arr[0]
        front.remove(-1)
        front.insert(len(front) // 2, -1)
        yield perimeter(z, units, arr, rng.choice([True, False]))


def study(case, limit=6):
    p, b = case["project"], case["brief"]
    q = service_project(p, b)
    domain = oriented_site(p["layout_site"] | dict(fixed=p.get("fixed_objects", [])))
    log = dict(tested=0, rejected=[], attempts=[], seed=5791)
    rng = Random(log["seed"])
    options = []
    controlled = len(p["layout_site"]["entrance_anchors"]) > 1
    pins = dict(project_revision=1, brief_revision=1)
    for policy in ("hybrid", "shared") if controlled else ("local",):
        z = divide(q, b, policy)
        for d in (4.8, 5.0, 4.5):
            try:
                for f in plans(z, d, rng):
                    log["tested"] += 1
                    f.log.update(policy=policy, depth=d)
                    estimate = locate(f, domain)
                    if estimate is None:
                        log["rejected"].append("setback")
                    else:
                        estimate = walking_proxy(f) + 0.7 * f.log["estimated_outside"]
                        options.append((estimate, f))
            except Unsupported as exc:
                log["rejected"].append(str(exc))
    approved = []
    for cost, f in sorted(options, key=lambda pair: pair[0])[:limit]:
        attempt = dict(estimate=cost, design=f.log)
        log["attempts"].append(attempt)
        try:
            row = materialize(f, b)
            if controlled:
                restrict(row)
            if issue_list := review(row, p, b, pins):
                attempt.update(status="rejected", issues=issue_list)
                continue
        except (ToolError, Unsupported) as exc:
            attempt.update(status="rejected", issues=[str(exc)])
            continue
        m = row["metrics"]
        m.update(
            candidate=len(approved) + 1,
            policy=f.log["policy"],
            front=[r.node for r in f.zoning.plaza],
            mode=f.modes,
            facade=f.facade,
            cost=value(m),
        )
        attempt.update(status="eligible", candidate=m["candidate"])
        approved.append(row)
    return dict(
        **pins,
        decision="环院双支廊",
        source_sha256=fingerprint([p, b]),
        alternatives=approved,
        comparison=sorted([row["metrics"] for row in approved], key=lambda z: z["cost"]),
        journal=log,
    )


def experiment(args):
    tag, label = args
    out = ROOT / tag / label
    out.mkdir(exist_ok=False, parents=True)
    c = commission(label)
    store = Store(out / "project.sqlite3")
    store.seed(dict(project=c["project"]))
    store.commit(
        "brief",
        key="design_brief",
        value=c["brief"],
        expected_revision=0,
        validate=partial(validate_value, "design_brief", DESIGN_BRIEF),
        dependencies=DESIGN_BRIEF.dependencies,
    )
    write(out / "input.json", c)
    start = perf_counter()
    o = study(c)
    write(out / "options.json", o)
    store.commit(
        "court",
        key="layout_options",
        value=o,
        expected_revision=0,
        validate=partial(validate_value, "layout_options", OPTIONS),
        dependencies=OPTIONS.dependencies,
    )
    records = []
    log = []
    for j, m in enumerate(o["comparison"], 1):
        r = issue(store, out, c, 1, j, m, log)
        records.append(dict(revision=j, candidate=m["candidate"], geometry=r["proof"]["geometry_sha256"]))
    write(
        out / "result.json",
        dict(issues=records, elapsed_s=perf_counter() - start, source=o["source_sha256"]),
    )
    return verify(out)


if __name__ == "__main__":
    import sys
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=5) as pool:
        results = dict(pool.map(experiment, [(sys.argv[1], l) for l in sys.argv[2:]]))
    write(ROOT / sys.argv[1] / "audit.json", results)
