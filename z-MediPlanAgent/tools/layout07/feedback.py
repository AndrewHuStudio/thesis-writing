"""A second generation driven by measured detours, waiting and cross-circulation."""

from shapely import Polygon, box, union_all
from tools.layout_network.program import Unsupported
from .fabric import weave
from .fit_site import dock_positions


def link(f):
    """Use the widest suitable pier gap near the staff entrance. Retain a 6 m court."""
    sx = sum(p[0] for p in f.exits[f.zoning.roles["staff"]["id"]]) / 2
    offsets = []
    for pod in f.zoning.pods:
        if f.facade[pod.hall.node][0] != 1:
            continue
        bounds = [f.shapes[r.id].bounds for r in [pod.hall, *pod.members]]
        offsets.append((min(b[0] for b in bounds), max(b[2] for b in bounds)))
    offsets.sort()
    choices = [
        (abs(edge - sx), edge)
        for (_, b), (c, _) in zip(offsets, offsets[1:])
        if c - b >= 8.5
        for edge in (b, round(c - 2.4, 3))
    ]
    occupied = union_all(list(f.shapes.values()))
    for _, left in sorted(choices):
        bounds = (
            left,
            f.shapes["street"].bounds[3],
            round(left + 2.4, 3),
            f.shapes["returnway"].bounds[1],
        )
        footprint = occupied | box(*bounds)
        if footprint.geom_type == "Polygon" and all(
            not Polygon(h).buffer(-2.99).is_empty for h in footprint.interiors
        ):
            break
    else:
        raise Unsupported("No protected cross-connection fits")
    f.put("stafflink", bounds, "医护联廊")
    f.connect("street", "stafflink")
    f.connect("stafflink", "returnway")


def revise_fabric(f, m, project, domain, locate, kind):
    z = f.zoning
    n = len(z.pods)
    params = f.log
    order = list(params["order"])
    worst = m["worst_hall"]
    hit = next(i for i, p in enumerate(z.pods) if p.hall.id == worst)
    # Reallocate the longest patient journey to the nearest dock, preserving the other wards.
    nearest = min(range(n), key=lambda i: abs(f.facade[z.pods[i].hall.node][1]))
    if hit != nearest:
        a, b = order.index(hit), order.index(nearest)
        order[a], order[b] = order[b], order[a]
    modes = params["modes"].copy()
    staff = m.get("staff", {})
    protected = kind == "protected"
    if kind in ("allocation", "clinical_loop"):
        if n < 2:
            return None
        split = n
        lateral = 0
        gap = 6.1
        modes = ["direct" if m["internal_max"][p.hall.id] >= 12 else "triage" for p in z.pods]
        if kind == "clinical_loop":
            if "staff" not in z.roles or n < 3 or any(p.mandatory for p in z.pods):
                return None
            modes = ["bypass"] * n
            gap = 8.6
    elif protected:
        if "staff" not in z.roles or n < 2 or not params["rear"]:
            return None
        modes = ["team"] * n
        split = n
        lateral = 0
        gap = 8.8
    else:
        modes[hit] = "direct" if f.modes[z.pods[hit].hall.node] != "direct" else "gate"
        split = params["split"]
        lateral = params["lateral"]
        gap = min(6.1, params["gap"])
    new = weave(z, order, split, modes, 5, gap, not params["flip"], params["rear"], lateral)
    new.log.update(
        modes=modes,
        policy=params["policy"],
        feedback=dict(
            parent=m["candidate"],
            kind=kind,
            worst=worst,
            longest_m=m["longest_m"],
            staff_via_wait=staff.get("via_wait"),
            shared=staff.get("shared_patient_doors"),
        ),
    )
    score = None
    if kind in ("allocation", "clinical_loop"):
        score = dock_positions(new, project, domain, m["internal_max"])
        if score is None:
            return None
    elif project.get("fixed_objects"):
        score = dock_positions(new, project, domain)
    if protected or kind == "clinical_loop":
        link(new)
    if score is None:
        score = locate(new, domain)
    return (score, new) if score is not None else None
