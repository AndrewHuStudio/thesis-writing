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
    if env["axis_holes"] or env["wall_cavities_m2"] or env["unassigned_m2"]:
        return row | dict(errors=["enclosure"])
    row["grids"] = []
    for i, extra in enumerate([None, 0, 1, 2]):
        rec = dict(extra=extra, seed=seed + i, budget=1, workers=1)
        row["grids"].append(rec)
        try:
            plan.update(posts(plan, pitch, seed + i, extra, rec))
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
