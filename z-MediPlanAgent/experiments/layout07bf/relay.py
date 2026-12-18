"""Research branch. Give staff a separate entrance to each clinical branch.

Use a contiguous part of the clinical aisle beside the waiting hall. The patient door
is downstream of this partition. No hall, room or equipment requirement is removed.
"""

from dataclasses import replace
from functools import partial
from random import Random
from time import perf_counter

from shapely import box
from core.tools import ToolError
from tools.layout07 import value
from tools.layout07.fabric import weave, frontage
from tools.layout07.districts import divide
from tools.layout07.network import review
from tools.layout07.search import locate, materialize, oriented_site
from tools.layout07.fit_site import dock_positions
from tools.layout_network.program import Unsupported
from tools.layout_units import service_project
from .run import commission, issue, write, ROOT, Store, validate_value, DESIGN_BRIEF, OPTIONS, fingerprint
from .audit import verify


def distribute(f):
    """Oppose sterile and waste destinations at their common, prescribed entrance."""
    doors = f.zoning.roles
    if "logistics" not in doors:
        return
    rooms = f.zoning.back
    clean = [r for r in rooms if r.kind == "sterile_supply"]
    soil = [r for r in rooms if r.kind == "waste_handling"]
    if not clean or not soil:
        return
    others = sorted(
        (r for r in rooms if r not in clean + soil), key=lambda r: (r.kind == "storage", r.group, r.kind)
    )
    sk, lk = [doors[role]["id"].split(":")[1] for role in ("staff", "logistics")]
    start = min(f.shapes[k].bounds[0] for k in [sk, lk, *[r.id for r in rooms]])
    y = f.shapes[sk].bounds[1]
    sx, lx = [f.shapes[k].centroid.x for k in (sk, lk)]

    def score(ij):
        i, j = ij
        x = start + frontage(others[:i], 5) + 1.8
        w = start + frontage(others[:j] + clean, 5) + 5.4
        return abs(x - sx) + abs(w - lx)

    i, j = min(((i, j) for j in range(len(others) + 1) for i in range(j + 1)), key=score)
    right = others[j:][::-1]
    order = others[:i] + ["staff"] + others[i:j] + clean + ["logistics"] + soil + right
    x = start
    for r in order:
        if isinstance(r, str):
            k = doors[r]["id"].split(":")[1]
            f.shapes.pop(k)
            f.exit(r, x + 1.8, y, 3.6, 5, 1, "returnway")
            x = round(x + 3.6, 3)
        else:
            end = round(x + r.area / 5, 3)
            f.shapes[r.id] = box(x, y, end, y + 5)
            x = end


def arrange_bank(f, pod, a, c, sign):
    """Lead with a long frontage so the first clinic retains its full door placement interval."""
    hall = f.shapes[pod.hall.id]
    left = hall.centroid.x > c
    bank = [r for r in pod.members if (f.shapes[r.id].centroid.x < a) == left]
    bank.sort(key=lambda r: sign * f.shapes[r.id].centroid.y)

    def penalty(r):
        y = f.shapes[r.id].bounds
        return (r.kind == "consultation", y[3] - y[1] < 5, not r.public, -r.area)

    if not bank:
        return
    leader = min(bank, key=penalty)
    cur = f.shapes[bank[0].id].bounds[1 if sign == 1 else 3]
    for r in [leader] + [r for r in bank if r != leader]:
        u, v, w, t = f.shapes[r.id].bounds
        end = round(cur + sign * (t - v), 3)
        f.shapes[r.id] = box(u, cur, w, end)
        cur = end


def separate(f):
    """A vestibule may have a door to the street and to the pod but never to another room."""
    for i, pod in enumerate(f.zoning.pods):
        node = pod.hall.node
        k = "pod" + str(i)
        vestibule = "work_" + node
        a, b, c, d = f.shapes[k].bounds
        hall = f.shapes[pod.hall.id]
        sign = f.facade[node][0]
        arrange_bank(f, pod, a, c, sign)
        near = [f.shapes[z.id].bounds for z in pod.members] + [hall.bounds]
        first = min(t[3] - b if sign == 1 else d - t[1] for t in near)
        # Ensure that both the hall and the room across the aisle retain door frontage.
        span = min(2.4, round(first - 1.85, 3))
        if span < 1.8:
            raise Unsupported("Front room too shallow for a protected vestibule")
        if sign == 1:
            cut = round(b + span, 3)
            v = (a, b, c, cut)
            f.shapes[k] = box(a, cut, c, d)
        else:
            cut = round(d - span, 3)
            v = (a, cut, c, d)
            f.shapes[k] = box(a, b, c, cut)
        f.put(vestibule, v, "医护口")
        f.edges.remove(tuple(sorted(("street", k))))
        f.connect("street", vestibule)
        f.connect(vestibule, k)
        f.modes[node] = "protected_threshold"
    # The compiler excludes secure vertices for patients. With every branch connected to
    # the street, staff can reach their destinations without using a waiting hall.
    f.log["private_thresholds"] = len(f.zoning.pods)


def restrict(item):
    import networkx as nx

    patch = item["patch"]
    graph = nx.Graph((r["from_id"], r["to_id"]) for r in patch["relations"])
    halls = {z["id"] for z in patch["nodes"] if z["semantics"]["type"] == "hall"}
    staff = next(z for z in patch["entrance_assignments"] if z["id"] == "staff")
    via = set(staff["transit_node_ids"]) - halls
    staff["transit_node_ids"] = sorted(via)
    for line in patch["circulation"]:
        start, target = line["route"][0], line["route"][-1]
        if start in staff["entrance_node_ids"]:
            sub = graph.subgraph(via | {start, target})
            if not nx.has_path(sub, start, target):
                raise Unsupported("No hall-free staff route")
            line["route"] = nx.shortest_path(sub, start, target)


def options(case, log):
    p = service_project(case["project"], case["brief"])
    b = case["brief"]
    domain = oriented_site(p["layout_site"] | dict(fixed=p.get("fixed_objects", [])))
    rng = Random(4147)
    proposals = []
    for policy in ("hybrid", "shared"):
        z = divide(p, b, policy)
        if "staff" not in z.roles:
            raise Unsupported("A dedicated staff access is required")
        # Construct a raw side hall. All access rules are compiled after adding the threshold.
        source = replace(z, pods=[replace(pod, mandatory=False) for pod in z.pods])
        n = len(z.pods)
        order = list(range(n))
        modes = ["bypass"] * n
        for i in range(16):
            rng.shuffle(order)
            log["tested"] += 1
            split = n if i % 4 == 0 else max(1, n - 1 - i % max(1, n // 2))
            depth = (5, 4.5, 4.8)[i % 3]
            gap = (6.1, 7.5)[i % 2]
            try:
                f = weave(source, order, split, modes, depth, gap, bool(i % 2), True)
                f.zoning = z
                f.log.update(modes=modes, policy=policy)
                distribute(f)
                score = dock_positions(f, p, domain) if p.get("fixed_objects") else None
                if score is None:
                    score = locate(f, domain)
                if score is None:
                    raise Unsupported("setback")
                separate(f)
                proposals.append((score, f))
            except Unsupported as exc:
                log["rejected"].append(str(exc))
    return sorted(proposals, key=lambda item: item[0])


def study(case, limit=6):
    p, b = case["project"], case["brief"]
    pins = dict(project_revision=1, brief_revision=1)
    log = dict(tested=0, rejected=[], attempts=[], seed=4147)
    found = []
    for estimate, f in options(case, log)[:limit]:
        at = dict(design=f.log, estimate=estimate)
        log["attempts"].append(at)
        try:
            item = materialize(f, b)
            restrict(item)
            if reasons := review(item, p, b, pins):
                at.update(status="rejected", issues=reasons)
                continue
        except (Unsupported, ToolError) as exc:
            at.update(status="rejected", issues=[str(exc)])
            continue
        m = item["metrics"]
        assert m["through"] == m["clinics"] and m["staff"]["via_wait"] == 0
        m.update(
            candidate=len(found) + 1,
            instances=len(item["boxes"]),
            mode=f.modes,
            facade=f.facade,
            front=[r.node for r in f.zoning.plaza],
            policy=f.log["policy"],
            cost=value(m),
        )
        at.update(status="eligible", candidate=m["candidate"])
        found.append(item)
    return dict(
        **pins,
        source_sha256=fingerprint([p, b]),
        decision="独立研究分支复测",
        alternatives=found,
        comparison=sorted((r["metrics"] for r in found), key=lambda m: m["cost"]),
        journal=log,
    )


def commission_trial(args):
    series, label, *provided = args
    folder = ROOT / series / label
    folder.mkdir(parents=True, exist_ok=False)
    c = provided[0] if provided else commission(label)
    store = Store(folder / "project.sqlite3")
    store.seed(dict(project=c["project"]))
    store.commit(
        "brief",
        key="design_brief",
        expected_revision=0,
        value=c["brief"],
        validate=partial(validate_value, "design_brief", DESIGN_BRIEF),
        dependencies=DESIGN_BRIEF.dependencies,
    )
    write(folder / "input.json", c)
    start = perf_counter()
    o = study(c)
    write(folder / "options.json", o)
    store.commit(
        "private_access",
        key="layout_options",
        expected_revision=0,
        value=o,
        validate=partial(validate_value, "layout_options", OPTIONS),
        dependencies=OPTIONS.dependencies,
    )
    calls = []
    records = []
    for j, m in enumerate(o["comparison"], 1):
        r = issue(store, folder, c, 1, j, m, calls)
        records.append(dict(revision=j, candidate=m["candidate"], geometry=r["proof"]["geometry_sha256"]))
    write(
        folder / "result.json",
        dict(issues=records, elapsed_s=perf_counter() - start, source=o["source_sha256"]),
    )
    return verify(folder)


if __name__ == "__main__":
    import sys
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=4) as pool:
        values = dict(pool.map(commission_trial, [(sys.argv[1], l) for l in sys.argv[2:]]))
    write(ROOT / sys.argv[1] / "audit.json", values)
