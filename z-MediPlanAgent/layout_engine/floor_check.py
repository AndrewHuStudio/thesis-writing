"""Use the same reference bay and actual interfaces at both review points."""

from .boundaries import enclosure
from .building_review import audit
from .fit_detail import cuts
from .post_grid import posts
from .openings import resolve_exterior
from .packing import Conflict
from .yard_fit import assess


def entries(plan):
    return [d | dict(kind="entry") for d in plan["doors"] if d["kind"] == "interface"]


def support_plan(plan, position, g, sizes):
    """Carry confirmed movement bands into post selection and refits."""
    macro = position.get("partition", {}).get("joint_macro", {})
    if not g.get("explicit_passages") and "capacity_refinement" not in macro and position.get("gate_anchor_tolerance") is None:
        return plan
    widths = {k:sizes[k]["short"] for k in plan["boxes"] if g["nodes"][k].get("transit")}
    return plan | dict(_strip_widths=widths)


def clear_widths(plan, graph):
    """Continuous straight strip after both wall linings and post projections."""
    from .boundaries import INTERIOR

    widths = {}
    for key, r in plan["boxes"].items():
        if not graph["nodes"][key].get("transit"):
            continue
        along = 0 if r[2]-r[0] >= r[3]-r[1] else 1
        j = 1-along
        lo, hi = r[j]+INTERIOR, r[j+2]-INTERIOR
        clear = 0.0
        for a,b in sorted((pt[j]-.18,pt[j]+.18) for pt in plan["columns"]
                          if pt[along]+.18 > r[along]+INTERIOR+1e-8
                          and pt[along]-.18 < r[along+2]-INTERIOR-1e-8):
            if a < hi and b > lo:
                clear = max(clear, a-lo)
                lo = max(lo,b)
        clear = max(clear,hi-lo)
        widths[key] = clear
    return widths


def passage_errors(plan, graph, sizes):
    return [f"column clearance {k}: {w:.4f} m < {sizes[k]['short']} m"
            for k,w in clear_widths(plan,graph).items() if w < sizes[k]["short"]-1e-6]


def envelope(plan):
    pitch = plan["reference_pitch"]
    if plan.get("pitch", pitch) != pitch:
        raise ValueError("conflicting diagnostic pitch")
    return enclosure(plan | dict(pitch=pitch, doors=entries(plan)))


def assemble(p, g, sizes, position, pitch, seed=0):
    try:
        doors = cuts(g, position)
    except Conflict as exc:
        return dict(errors=[str(exc)], pending="entry-dependent recesses")
    plan = dict(
        version="orthogonal/1",
        boxes=position["boxes"],
        doors=doors,
        parts={k: [k] for k in position["boxes"]},
        pitch=pitch,
        reference_pitch=pitch,
    )
    gates = entries(plan)
    try:
        resolve_exterior(p, plan | dict(doors=gates, columns=[]))
    except Conflict as exc:
        return dict(errors=[str(exc)], pending="unverified approach")
    paths = {d["id"]: d["path"] for d in gates}
    for d in doors:
        if d["id"] in paths:
            d["path"] = paths[d["id"]]
    plan["courts"], env = assess(g, plan | dict(doors=gates))
    if env != envelope(plan):
        raise RuntimeError("early review diverged")
    row = dict(plan=plan, enclosure=env, gaps=env["voids"])
    from .floor_policy import envelope_errors
    # Enclosure and actual gross bounds refer to exactly these axes and doors.
    problems = list(envelope_errors(env, p["gross"] if "commission09" in p else None))
    if problems:
        return row | dict(errors=problems)
    row["grids"] = []
    for i, extra in enumerate([None, 0, 1, 2]):
        rec = dict(extra=extra, seed=seed + i, budget=1, workers=1)
        row["grids"].append(rec)
        try:
            reference=position.get("reference_grid") if i==0 and g.get("explicit_passages") else None
            plan.update(posts(support_plan(plan, position, g, sizes), pitch, seed + i, extra, rec, reference=reference))
        except Conflict as exc:
            rec["errors"] = [str(exc)]
            continue
        check = audit(p, g, sizes, plan)
        if env != check["enclosure"]:
            raise RuntimeError("final review diverged")
        rec["errors"] = check["errors"]
        if not check["errors"]:
            return row | dict(check=check, errors=[])
    return row | dict(errors=["post/geometry review"] + row["grids"][-1]["errors"])
