"""Project actual entry windows and service links before locking a capacity floor."""
from collections import defaultdict
from math import ceil, floor

from .coordination_graph import coordinate
from .floor_concept import owner
from .receiver_fronts import max_span
from .site import anchors, approach_face
from .traffic import OPENINGS


def gate_bounds(p, graph, sizes, pitch, hint):
    """An adjoining rectangle must at least reach the extreme possible gate room.

    Adjust soft origins only. A violated bound is evidence against the hint,
    never a reason to reject the floor, remove an edge, or move the road anchor.
    """
    movable = {k for k, v in graph["nodes"].items() if v["group"] in ("public", "back")}
    neighbours = defaultdict(list)
    gates = []
    for e in graph["relations"]:
        if e["level"] != "must" or e["a"] not in movable:
            continue
        a, b = e["a"], e["b"]
        if e["type"] == "interface":
            gates.append(e)
        elif b in movable and e["type"] in OPENINGS | {"wall"}:
            neighbours[a].append((e["id"], b))
            neighbours[b].append((e["id"], a))
    corrected = {k: list(v) for k, v in hint.items()}
    violations = []
    for e in gates:
        host, gate = e["a"], e["b"][1:]
        j = 1 - approach_face(p, gate) % 2
        t = anchors(p)[gate][j] * 10
        margin = ceil(5 * e.get("width", 1.1)) + 6
        reach = max_span(sizes[host]) - margin
        lower = ceil(t - 10 * pitch - 1e-7) - reach
        upper = floor(t + 10 * pitch + 1e-7) + reach
        for relation, other in neighbours[host]:
            if other not in corrected:
                continue
            r = corrected[other]
            shift = max(0, lower - r[j+2]) + min(0, upper - r[j])
            if not shift:
                continue
            violations.append(dict(gate=e["id"], link=relation, axis=j,
                                   affected=[host, other], required_reach_dm=[lower, upper],
                                   proposed_dm=[r[j], r[j+2]], shift_dm=shift))
            r[j] += shift
            r[j+2] += shift
    return corrected, violations


def service_pair(p, graph):
    """Use service membership and role permissions, including generic room schedules."""
    rooms = p.get("rooms", {})
    for e in graph["relations"]:
        if e["level"] == "must" and "clinical_route" in e:
            return [e["clinical_route"]["waiting"], e["a"]]
    roles = defaultdict(set)
    for e in graph["relations"]:
        if e["level"] == "must" and e["type"] in ("door", "open"):
            for k in (e["a"], e["b"]):
                roles[k].update(e.get("roles", []))
    clinical = {r.get("service") for r in rooms.values() if r.get("kind") == "consultation"}
    order = {"office": 0, "staff_support": 1}
    for k, node in graph["nodes"].items():
        service = rooms.get(k, {}).get("service")
        if clinical and service not in clinical:
            continue
        if not service or node.get("kind") != "waiting" or "patient" not in roles[k]:
            continue
        work = [u for u, r in rooms.items() if u in graph["nodes"] and r.get("service") == service
                and roles[u] == {"staff"} and not graph["nodes"][u].get("transit")
                and (not clinical or r.get("kind") in order)]
        if work:
            return [k, min(work, key=lambda u: order.get(rooms[u].get("kind"), 2))]
    return []


def joint_hint(p, g, sizes, pool, pitch, *, seed, budget, concept=None):
    """One conditional witness in the existing CP, charged to this round.

    Use the actual paths between gate receivers and a same-service pair.
    Off-path rooms are omitted here and must still pass the final CP.
    """
    links = defaultdict(set)
    selected = {k for k, v in g["nodes"].items() if v["group"] == "public"}
    # Explicit service scopes identify the branch even for generic room registers.
    typed = any(r.get("kind") == "consultation" for r in p.get("rooms", {}).values()) or any(
        "clinical_route" in e and e["level"] == "must" for e in g["relations"]
    )
    # The generic register uses degree only to preserve multi-frontage receivers.
    # For shortest paths, exclude windows and non-walkable common walls.
    connections = {"door", "open", "interface"} if typed else OPENINGS | {"wall"}
    for e in g["relations"]:
        if e["level"] != "must" or e["type"] not in connections:
            continue
        u, v = owner(g, e["a"]), owner(g, e["b"])
        if u == v:
            continue
        if e["type"] == "interface":
            selected.add(u)
        links[u].add(v)
        links[v].add(u)
    pair = service_pair(p, g)
    selected.update(owner(g, k) for k in pair)
    if typed:
        # Typed registers identify the clinic directly. Keep the paths between
        # its two sides and every commissioned gate, without pulling in other
        # departments' separate supply, reception and disposal loops.
        import networkx as nx

        net = nx.Graph()
        for u in sorted(links):
            net.add_edges_from((u, v) for v in sorted(links[u]) if not v.startswith("@"))
        roots = {owner(g, e["a"]) for e in g["relations"] if e["type"] == "interface"}
        roots.update(owner(g, k) for k in pair)
        if roots and roots <= set(net):
            paths = nx.single_source_shortest_path(net, max(sorted(roots), key=lambda k: net.degree[k]))
            if roots <= paths.keys():
                selected = set().union(*(paths[u] for u in roots))
    else:
        selected.update(k for k, v in links.items() if len(v) > 1)
    # Structural adjacency alone cannot stand in for an office-to-clinic route.
    # Include one real serving branch in the bounded hint, not all departments.
    for e in g["relations"]:
        if e["level"] == "must" and "clinical_route" in e and e["a"] == pair[1]:
            from .clinical_routes import clinical_witness

            witness = clinical_witness(g, e)
            if witness:
                selected.update(owner(g, k) for path in witness.values() for k in path if k in g["nodes"])
                break
    nodes = {k: v for k, v in g["nodes"].items() if owner(g, k) in selected}
    if not pair or len(nodes) == len(g["nodes"]) or budget <= 0:
        return None
    edges = [e for e in g["relations"] if e["a"] in nodes and
             (e["b"] in nodes or e["b"].startswith("@"))]
    partial = g | dict(nodes=nodes, relations=edges)
    offers = {u: rows for u, rows in pool.items() if u in selected}

    def protect(m, rects):
        # Reserve the same main-door margin as the final guarded solve.
        # Partial witnesses have no authority to waive a final structural test.
        from .floor_policy import span_limits, support_span

        if concept:
            from .floor_concept import structural_limits
            from .joint_search import entry_limits

            axes = {k: v for k, v in concept.get("orientation", {}).items() if k in rects}
            spans = {k: v for k, v in concept.get("retained_spans", {}).items() if k in rects}
            structural_limits(m, rects, dict(pitch=pitch, orientation=axes, retained_spans=spans,
                                             min_length=concept.get("min_length", {}),
                                             clear_span=[k for k in concept.get("clear_span", ()) if k in rects]))
            if concept.get("frontage", {}).get("main") in rects:
                entry_limits(m, rects, concept)
        limit = support_span(pitch)
        limits = ((k, limit) for k in rects if k not in offers and max_span(sizes[k]) > limit
                  and ceil(sizes[k]["cap"] * 100) > (limit - 2)**2)
        span_limits(m, rects, limits)

    seed_positions = None
    entry_trial = None
    if offers and typed:
        # When the entry receivers already form one connected component, their
        # dimensions and actual approaches can seed the more expensive pose CP.
        entries = {e["a"] for e in edges if e["type"] == "interface"}
        if entries and entries <= selected and entries <= set(net) and nx.is_connected(net.subgraph(entries)):
            core = g | dict(nodes={k: v for k, v in nodes.items() if k in entries},
                            relations=[e for e in edges if e["a"] in entries and
                                       (e["b"] in entries or e["type"] == "interface")])
            entry_trial = coordinate(p, core, sizes, {}, exact=True, budget=budget * .4, seed=seed,
                                     report_time=True, gate_anchor_tolerance=pitch,
                                     frontage_probe=True, constrain=protect)
            seed_positions = entry_trial.get("state")
            budget -= entry_trial.get("deterministic", budget * .4)
            if budget <= 0:
                return dict(service_pair=pair, nodes=sorted(entries), witness=entry_trial,
                            scope="entry-only budget exhausted; no room placement")
    trial = coordinate(p, partial, sizes, offers, exact=True, seed=seed, budget=budget, hint=seed_positions,
                       compact_occupancy=True, gate_anchor_tolerance=pitch, frontage_probe=True,
                       report_time=True, constrain=protect)
    if entry_trial:
        trial["deterministic"] = trial.get("deterministic", budget) + entry_trial.get("deterministic", 0)
    return dict(service_pair=pair, nodes=sorted(nodes), witness=trial, entry_trial=entry_trial,
                scope="conditional joint interface hint; no whole-floor admission")


def prefreeze(graph, sizes, position, pitch, seed, budget):
    """Probe door and grid compatibility before retaining a rigid macro pose."""
    from .fit_detail import cuts
    from .post_grid import posts
    from .packing import Conflict

    widths = {k: sizes[k]["short"] for k, n in graph["nodes"].items() if n.get("transit")}
    record = {}
    try:
        plan = dict(boxes=position["boxes"], doors=cuts(graph, position), _strip_widths=widths)
        grid = posts(plan, pitch, seed, None, record, budget=budget)
    except Conflict as exc:
        return record | dict(keep=False, conflict=str(exc))
    return record | dict(keep=True, columns=len(grid["columns"]))


def repair_scope(g, pool, compat, hint):
    """Failures of the proposed poses, never a CP infeasibility certificate.

    Keep the first endpoint fixed. For every compatible face, give the normal
    displacement and tangent range of the second owner, ignoring other rooms.
    The caller can re-open either endpoint or change the offered orientation.
    """
    from .coordination_graph import rotations
    from .orthogonal import FACES

    cells = {}
    ports = {}
    for u, rect in hint.items():
        if u not in pool:
            cells[u] = rect
            continue
        poses = (pose for row in pool[u] if row["result"]["status"] == "verified"
                 for pose in rotations(row))
        shape, faces = next(pose for i, pose in enumerate(poses) if i == rect[-1])
        ports[u] = faces
        for k, r in shape.items():
            cells[k] = [x + rect[i % 2] for i, x in enumerate(r)]

    edges = {e["id"]: e for e in g["relations"]}
    result = []
    for row in compat["edges"]:
        a, b = row["a"], row["b"]
        if a not in cells or b not in cells:
            continue
        u, v = row["owners"]
        e = edges[row["id"]]
        width = row["required_dm"]
        x, y = cells[a], cells[b]
        options = []
        for face in e.get("face") or FACES:
            i = FACES.index(face)
            opposite = (i + 2) % 4
            if ports.get(u, {}).get(e["id"], i) != i or ports.get(v, {}).get(e["id"], opposite) != opposite:
                continue
            j = 1 - i % 2
            if min(x[j+2] - x[j], y[j+2] - y[j]) < width:
                continue
            normal = x[i] - y[opposite]
            low = x[j] + width - y[j+2]
            high = x[j+2] - width - y[j]
            cost = abs(normal) + max(0, low, -high)
            options.append(dict(face=face, normal_axis=i % 2, normal_dm=normal,
                                tangent_dm=[low, high], minimum_l1_dm=cost))
        if any(item["minimum_l1_dm"] == 0 for item in options):
            continue
        result.append(dict(id=e["id"], a=a, b=b, owners=[u, v], roles=e.get("roles", []),
                           kind=e["type"], required_dm=width, move_b=options,
                           reason="offset" if options else "change pose or receiver dimensions"))
    return dict(scope="conditional on hints only; recheck site, all neighbours and posts",
                conflicts=result, release=sorted({u for item in result for u in item["owners"]}))


def attach_hints(p, g, sizes, pool, joint):
    """Attach incident offers to measured cells. Every CP variable stays movable."""
    from .skeleton_seed import connected_seeds

    fixed = joint["boxes"]
    positions = {k: [round(x * 10) for x in r] for k, r in fixed.items()}
    units = {u: v for u, v in pool.items() if u not in joint["state"]}
    singles = {k: k for k, n in g["nodes"].items() if k not in fixed and n["group"] in ("public", "back")}
    result, progress = connected_seeds(p, g, units, positions, singletons=singles, sizes=sizes)
    return {k: r for k, r in result.items() if k not in positions} | joint["state"], progress
