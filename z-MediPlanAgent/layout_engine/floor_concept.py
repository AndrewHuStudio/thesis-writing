"""Whole-floor constraints. A concept binds to a single traffic source, without room coordinates."""

from copy import deepcopy
from math import sqrt
import networkx as nx
from shapely import box, Polygon, union_all
from .coordination_graph import coordinate
from .orthogonal import FACES
from .traffic import OPENINGS, validate_graph


def owner(g, k):
    if k.startswith("@"):
        return k
    unit = g["nodes"][k]["group"]
    return k if unit in {"public", "back"} else unit


def compile_mass(g, sizes, concept):
    """Only reserve service envelopes and trunks. No internal door is placed here."""
    validate_graph(g)
    if concept["version"] != "building/1":
        raise ValueError("concept version")
    if not 6 <= concept["pitch"] <= 9 or concept["outline"] not in ("compact", "axial", "perimeter"):
        raise ValueError("outline / pitch")
    nodes, spans, groups = {}, {}, {}
    for k, node in g["nodes"].items():
        u = owner(g, k)
        if u == k and node["group"] in {"public", "back"}:
            nodes[k], spans[k] = node, sizes[k]
        else:
            groups.setdefault(u, []).append(k)
    if groups.keys() & nodes.keys():
        raise ValueError("unit and trunk ID collision")
    public = {k for k, v in nodes.items() if v["group"] == "public"}
    if set(concept["hierarchy"]) != public or 0 not in concept["hierarchy"].values():
        raise ValueError("rank each public space")
    directed = concept.get("orientation", {})
    if (
        not set(directed) <= public
        or any(axis not in (0, 1) for axis in directed.values())
        or any(k not in concept.get("min_length", {}) for k in directed)
        or not set(concept.get("clear_span", [])) <= public
        or any(rank < 0 for rank in concept["hierarchy"].values())
    ):
        raise ValueError("invalid public control")
    for u, ids in groups.items():
        area = sum(sizes[k]["area"] for k in ids)
        spans[u] = dict(area=area * 1.16, cap=area * 1.6 + 5, short=max(3, sqrt(area) / 1.6), aspect=2.6)
        nodes[u] = dict(group="back", name=u, kind="traffic")
    for a, b in concept["near"]:
        if a not in nodes or b not in nodes or a == b:
            raise ValueError("invalid affinity")
    links, seen = [], set()
    for edge in g["relations"]:
        if edge["level"] != "must" or edge["type"] not in OPENINGS:
            continue
        a, b = (owner(g, edge[k]) for k in ("a", "b"))
        if a == b or frozenset((a, b)) in seen:
            continue
        seen.add(frozenset((a, b)))
        links.append(edge | dict(a=a, b=b))
    for gate, scope in concept["catchments"].items():
        role = next((e.get("entrance_role") for e in g["relations"] if e["type"]=="interface" and e["b"]=="@"+gate and e.get("entrance_role")), None)
        role = role or ("patient" if gate == "main" else gate)
        net = nx.Graph()
        for edge in g["relations"]:
            if (
                edge["level"] == "must"
                and edge["type"] in {"open", "door", "interface"}
                and role in edge["roles"]
            ):
                net.add_edge(owner(g, edge["a"]), owner(g, edge["b"]))
        if not scope or "@" + gate not in net or not set(scope) <= nx.node_connected_component(net, "@" + gate):
            raise ValueError("unserved " + gate)
    if set(concept["catchments"]) != {e["b"][1:] for e in links if e["type"] == "interface"}:
        raise ValueError("entrance scope")
    court = concept.get("court")
    if court and (
        not set(court["fronts"]) <= public
        or len(set(court["fronts"])) < 4
        or not 7.6 <= court["min"] <= court["max"] <= 2.35 * court["min"]
    ):
        raise ValueError("court frontages / clearance")
    return g | dict(nodes=nodes, relations=links), spans, groups


def reserve_court(m, r, spec):
    # Free dimensions, orientation and receiving edges. Four full sides must be protected.
    sides = [m.new_int_var(0, 10000, "court") for _ in range(4)]
    for i in range(2):
        m.add_linear_constraint(sides[i + 2] - sides[i], round(10 * spec["min"]), round(10 * spec["max"]))
    for i in range(4):
        flags = []
        j = 1 - i % 2
        for k in spec["fronts"]:
            wall = r[k]
            flag = m.new_bool_var("border/" + k)
            flags.append(flag)
            m.add(wall[(i + 2) % 4] == sides[i]).only_enforce_if(flag)
            m.add(wall[j] <= sides[j]).only_enforce_if(flag)
            m.add(wall[j + 2] >= sides[j + 2]).only_enforce_if(flag)
        m.add_exactly_one(flags)
    for cell in r.values():
        from .orthogonal import separate

        separate(m, [a[j + 2] <= b[j] for a, b in [(cell, sides), (sides, cell)] for j in (0, 1)])


def structural_limits(m, r, c):
    from .floor_policy import public_spans, span_limits

    span_limits(m, r, public_spans(c))
    span_limits(m, r, c.get("retained_spans", {}).items())
    for k, axis in c["orientation"].items():
        m.add(r[k][axis + 2] - r[k][axis] >= round(10 * c["min_length"][k]))
        m.add(r[k][axis + 2] - r[k][axis] >= r[k][3 - axis] - r[k][1 - axis])
    if c.get("court"):
        reserve_court(m, r, c["court"])
    if c.get("exterior_uses"):
        from .handoff11 import reserve
        reserve(m,r,c)
    if "form" in c:
        from .form_intent import constrain

        constrain(m, r, c)


def constraints(c, guide=None, estimates=None, *, archived=False):
    def apply(m, r):
        terms = []
        for k, spec in (estimates or {}).items():
            width = sqrt(spec["area"] + 1)
            bound = int(width * 10 * 1.18 + 3)
            narrow = int(width * 10 / 1.18 + 3)
            bit = m.new_bool_var("axis/" + k)
            m.add(r[k][2] - r[k][0] == narrow + bit * (bound - narrow))
            m.add(r[k][3] - r[k][1] == bound - bit * (bound - narrow))
        structural_limits(m, r, c)

        def distance(expr):
            v = m.new_int_var(0, 20000, "deviation")
            m.add_abs_equality(v, expr)
            return v

        # The original offline matrix used an envelope tie-break in the first detailed turn.
        # Retain only for explicit replay. The initial feasibility model has no objective.
        if archived or estimates:
            extents = []
            for i in range(2):
                lo, hi = (m.new_int_var(0, 10000, "extent") for _ in range(2))
                m.add_min_equality(lo, [v[i] for v in r.values()])
                m.add_max_equality(hi, [v[i + 2] for v in r.values()])
                extents.append(hi - lo)
            if c["outline"] == "compact":
                terms.extend(3 * v for v in extents)
                terms.append(distance(extents[0] - extents[1]))
            elif c["outline"] == "axial":
                terms.append(3 * extents[c["axis"] ^ 1])
            else:
                terms.extend(extents)
        for a, b in c["near"]:
            for i in range(2):
                terms.append(distance(r[a][i] + r[a][i + 2] - r[b][i] - r[b][i + 2]))
        for k, rank in c["hierarchy"].items():
            if rank == 0:
                # Prefer full bays in the main public zones before detailing.
                for i in range(2):
                    count = m.new_int_var(1, 100, "bays")
                    terms.append(3 * distance(r[k][i + 2] - r[k][i] - count * round(10 * c["pitch"])))
        if guide:
            for k, target in guide.items():
                for i, v in enumerate(r[k]):
                    terms.append(distance(v - target[i]))
        if not estimates:
            m.minimize(sum(terms))

    return apply


def massing(p, g, sizes, c, seed, budget):
    graph, spans, units = compile_mass(g, sizes, c)
    q = coordinate(
        p,
        graph,
        spans,
        {},
        budget=budget,
        seed=seed,
        constrain=constraints(c, estimates={k: spans[k] for k in units}),
    )
    return q, units


def resolve(g, sizes, c, guide, units, attempt):
    """Select from authored alternatives only, after envelope placement."""
    graph, specs = deepcopy(g), deepcopy(sizes)
    selected = {}
    for family in c["alternatives"]:
        unit = family["unit"]
        cell = guide[unit]
        if unit not in units or unit in selected:
            raise ValueError("alternative unit " + unit)
        ports = front(g, unit, guide)
        axis = FACES.index(next(iter(ports.values()))) % 2
        ratio = (cell[axis + 2] - cell[axis]) / (cell[3 - axis] - cell[1 - axis])
        ranked = sorted(family["options"], key=lambda x: abs(x["aspect"] - ratio))
        choice = ranked[attempt % len(ranked)]
        selected[unit] = choice["id"]
        for k, node in choice["nodes"].items():
            if k in specs or node["group"] != unit:
                raise ValueError(k)
            specs[k] = node["size"]
            graph["nodes"][k] = {a: b for a, b in node.items() if a != "size"}
        for e in choice["links"]:
            if any(owner(graph, e[k]) != unit for k in ("a", "b")):
                raise ValueError("alternative crosses unit")
            graph["relations"].append(e)
    return validate_graph(graph), specs, selected


def front(g, u, guide):
    result = {}
    for e in g["relations"]:
        if e["level"] != "must" or e["type"] not in OPENINGS:
            continue
        a, b = (owner(g, e[k]) for k in ("a", "b"))
        if a == b or u not in (a, b):
            continue
        other = a if b == u else b
        if other.startswith("@"):
            result[e["id"]] = e.get("face")
            continue
        r, target = guide[u], guide[other]
        result[e["id"]] = next(FACES[i] for i in range(4) if r[i] == target[(i + 2) % 4])
    return result


def failures(c, plan, g):
    if c.get("exterior_uses"):
        from .handoff11 import protected
        yield from protected(c,plan)
    if "form" in c:
        from .form_intent import verify

        yield from verify(c, plan, g)
    if plan["reference_pitch"] != c["pitch"]:
        yield "reference pitch"
    for k, axis in c["orientation"].items():
        r = plan["boxes"][k]
        length = r[axis + 2] - r[axis]
        if length + 1e-6 < max(c["min_length"][k], r[3 - axis] - r[1 - axis]):
            yield "axis " + k
    from .floor_policy import public_spans, span_excess
    dm = {k: [v * 10 for v in plan["boxes"][k]] for k, _ in public_spans(c)}
    for k, _, _ in span_excess(dm, public_spans(c)):
        yield "span " + k
    spec = c.get("court")
    if len(plan["courts"]) != int(bool(spec)):
        yield "unplanned or missing court"
    elif spec:
        yard = Polygon(plan["courts"][0]["outline"])
        a = yard.bounds
        if any(not spec["min"] - 1e-6 <= a[i + 2] - a[i] <= spec["max"] + 1e-6 for i in range(2)):
            yield "court size"
        if yard.boundary.difference(union_all([box(*plan["boxes"][k]) for k in spec["fronts"]])).length > 1e-6:
            yield "court frontage"
