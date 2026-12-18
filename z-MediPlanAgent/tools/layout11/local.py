"""Scoped brief change on a free facade. No redistribution of other rooms' areas."""

from copy import deepcopy
from math import isfinite

import shapely as sh

from tools.layout10.location import domain, place
from tools.layout10.partition import instances
from tools.layout_geometry.audit import fingerprint

from . import VERSION
from .detail import detail
from .search import checked


def expand(case, plan, key, extra):
    """Return a changed single-instance schedule and verified child; otherwise fail closed."""
    if not isfinite(extra) or extra <= 0:
        raise ValueError("Requested expansion must be positive")
    if plan["version"] != VERSION or plan["digest"] != fingerprint(
        {k: v for k, v in plan.items() if k != "digest"}
    ):
        raise ValueError("Unverified parent")
    revised = deepcopy(case)
    project, rows, required = (revised[k] for k in ("project", "schedule", "required"))
    if plan["params"]["source"] != fingerprint([project, rows, required]):
        raise ValueError("Stale brief")
    offset = next(i for i, r in enumerate(instances(rows)) if r["id"] == key)
    for item in rows:
        if offset < item["count"]:
            break
        offset -= item["count"]
    if item["count"] != 1:
        raise ValueError("An individual instance needs its own schedule line")
    item["area"] += extra
    original = next(r for r in plan["rooms"] if r["id"] == key)
    bounds = original["box"]
    fixed = sh.union_all([sh.box(*r["box"]) for r in plan["rooms"] if r["id"] != key])
    options = []
    for side in range(4):
        axis = side % 2
        span = bounds[3 - axis] - bounds[1 - axis]
        edge = span - 2 * plan["inset"]
        trial = bounds[:]
        trial[side] += extra / edge * (-1 if side < 2 else 1)
        rect = sh.box(*trial)
        if (rect & fixed).area > 1e-6 or not domain(project).covers(
            rect.buffer(plan["outset"], join_style="mitre")
        ):
            continue
        rooms = deepcopy(plan["rooms"])
        changed = next(r for r in rooms if r["id"] == key)
        changed.update(target=item["area"], box=trial)
        rooms = place({"rooms": rooms}, (0, 0, 0, False, False), plan["inset"])
        params = plan["params"] | {
            "source": fingerprint([project, rows, required]),
            "addition": {"room": key, "delta_m2": extra, "side": side},
        }
        try:
            p = checked(
                project, detail(project, rooms, params, required, plan["changes"], plan), required
            )
        except ValueError as e:
            raise ValueError("Detail failed at changed frontage") from e
        if not p["issues"] and p["metrics"]["structure"] == plan["metrics"]["structure"]:
            options.append(p)
    if not options:
        raise ValueError("No free frontage with verified circulation")
    return revised, min(options, key=lambda p: p["metrics"]["design_cost"])
