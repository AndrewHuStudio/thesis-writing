"""Optional Layout-only proposal and conflict neighbourhood policy.
Never accepts a floor. Full concept and measured graph are authoritative.
"""

from .form_intent import bounds, spans
from .cold_floor import linked_units
from .floor_policy import profile


def proposal(c, stage):
    # A separate CP branch with deferred ordering constraints. Core graph,
    # interfaces, physical court, site, support and every minimum stay active.
    if stage != "screen":
        return c
    controls = {k: v for k, v in c.items() if k != "form"} | dict(orientation={}, min_length={})
    if "form" in c:
        controls["retained_spans"] = dict(spans(c))
    return controls


def conflicts(c, boxes):
    r = {k: [round(v * 10) for v in z] for k, z in boxes.items()}
    errors = [label for label, value in bounds(c, r) if value > 0]
    for k, axis in c["orientation"].items():
        v = r[k]
        if v[axis + 2] - v[axis] < max(round(c["min_length"][k] * 10), v[3 - axis] - v[1 - axis]):
            errors.append("axis " + k)
    from .floor_policy import span_excess
    errors.extend("span " + k for k, _, _ in span_excess(r, spans(c)))
    return sorted(set(errors))


def release(g, gaps, singles):
    # Union across attempts, then release the receiving interface as well.
    return {singles.get(k, k) for k in linked_units(g, gaps)}


def signature(data):
    return (tuple((k, *v) for k, v in sorted(data["ports_dm"].items())),
            *data["dimensions_dm"], data["area_dm2"], data["max_short_dm"])


def exchange(rows, ids, previous):
    # A different offset can unlock a receiver even on the same face.
    valid = {i: signature(profile(row)) for i, row in enumerate(rows)
             if row["result"]["status"] == "verified"}
    existing = {valid[i] for i in ids + previous if i in valid}
    choices = [j for j, mark in valid.items() if mark not in existing]
    if choices:
        return ids + [max(choices, key=lambda j: valid[j][0] not in {v[0] for v in existing})]
    return ids


def fit_pool(rows, ids, dimensions, turn, *, available=None):
    """Keep realizable contact spans, even if two offers have identical side labels."""
    if available is None:
        available = {i: profile(row) for i, row in enumerate(rows) if row["result"]["status"] == "verified"}
    if not available:
        return ids
    a, h = sorted(dimensions[j + 2] - dimensions[j] for j in (0, 1))

    def rank(i):
        data = available[i]
        width, depth = sorted(data["dimensions_dm"])
        return data["area_dm2"] + (0.4 if turn == 1 else 0.1) * (abs(width - a) * h + abs(depth - h) * a)

    unique = {}
    for i in sorted(available, key=rank):
        unique.setdefault(signature(available[i]), i)
    return list(unique.values()) if turn != 4 else list(dict.fromkeys(ids + list(unique.values())))


def inventory_budget(units, sizes, options, coarse, pitch):
    """Reconcile the provisional envelope only with current-run local witnesses.

    This arithmetic can reject fixed trunks but cannot authorize a floor.
    Single rooms are free variables in coordinate (including its area reserve).
    """
    from .floor_policy import lattice_floor, support_span

    account = coarse["occupation"]
    accepted = account["accepted"]
    loads = accepted["by_node_m2"]
    limit = round(100 * account["axis_ceiling_m2"])
    trunk = sum(round(100 * z) for k, z in loads.items() if k not in units)
    bound = sum(lattice_floor(sizes[k]) for keys in units.values() for k in keys)
    support = support_span(pitch)
    ready, invalid, floors = {}, {}, {}
    for u, keys in units.items():
        if len(keys) == 1:
            floors[u] = lattice_floor(sizes[keys[0]], extra=1)
            continue
        rows = ready[u] = {}
        for i, item in enumerate(options[u]):
            if item["result"]["status"] != "verified":
                continue
            data = profile(item)
            if data["max_short_dm"] > support:
                invalid.setdefault(u, []).append(dict(index=i, member=data["critical_member"],
                                                      observed_dm=data["max_short_dm"]))
                continue
            rows[i] = data
        if rows:
            floors[u] = min(r["area_dm2"] for r in rows.values())
    missing = sorted(set(units) - set(floors))
    available = None if missing else sum(floors.values())
    summary = dict(
        provisional=True, axis_limit_m2=limit / 100, trunks_m2=trunk / 100,
        lattice_m2=bound / 100, fixed_trunk_lattice_gap_m2=(bound + trunk - limit) / 100,
        support_dm=support, unsupported=invalid, missing=missing,
        inventory_m2=None if missing else available / 100,
        fixed_trunk_inventory_gap_m2=None if missing else (available + trunk - limit) / 100,
        reallocate=not missing and trunk + available > limit,
        groups={k: z / 100 for k, z in floors.items()},
        # List of records stays stable through JSON round trips.
        offers={k: [dict(index=i, **r) for i, r in rows.items()] for k, rows in ready.items()},
    )
    return ready, summary


def budget_pool(rows, ids, dimensions, turn, available):
    """Redistribute the existing turns over real, exchangeable local options."""
    order = fit_pool(rows, ids, dimensions, turn, available=available)
    order = [i for i in order if i in available]
    by_area = sorted(order, key=lambda i: available[i]["area_dm2"])
    multi = len(available[order[0]]["ports_dm"]) > 1
    if not multi:
        # One mobile receiver. Change the interface length on later turns.
        if turn == 0:
            return order[:1]
        if turn == 2:
            return list(dict.fromkeys(by_area[:1] + order[:1]))
        if turn == 4:
            return by_area[1:2] or by_area[:1]
        return by_area[:1]
    if turn in (0, 2, 4):
        # In particular do not drop a larger clinical group solely because a
        # cheaper one exposes the same two faces at the wrong separation.
        return order
    by_faces = {}
    for i in by_area:
        ports = available[i]["ports_dm"]
        shape = tuple(ports[k][0] for k in sorted(ports))
        by_faces.setdefault(shape, []).append(i)
    if turn == 1:
        return [seq[0] for seq in by_faces.values()]
    return [seq[min(len(seq) - 1, 1)] for seq in by_faces.values()]


def section(m, r, g, sizes, c, turn):
    """For one offer, give loaded fronts room to turn. Other dimensions stay live."""
    from .orthogonal import separate
    from math import ceil, sqrt

    public = {k for k, v in g["nodes"].items() if v["group"] in ("public", "back")}
    ring = set(c["court"]["fronts"])
    for k, v in r.items():
        if k not in sizes:
            continue
        s = sizes[k]
        dx = v[2] - v[0]
        dy = v[3] - v[1]
        if k in public:
            # Receiver carries one extra connection at a corner. Let
            # it borrow one additional strip of depth during coordination.
            step = (1.0, 1.5, 2.0, 1.0)[turn - 1]
            extra = step if k in ring and k in c["form"]["fronts"] else 0
            limit = ceil((s["short"] + step + extra) * 10 + 2)
            separate(m, [dx <= limit, dy <= limit])
        elif turn <= 2:
            m.add(dx + dy <= ceil(20 * max(s["short"], sqrt(s["area"] + 1))) + 15)
