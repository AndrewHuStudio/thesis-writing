"""Change an authorised external room boundary without silently changing a neighbour."""

from copy import deepcopy

from tools.layout_geometry.audit import fingerprint

from .detail import issue
from .program import develop
from .review import audit


def revise(case, parent, key, area):
    if fingerprint({k: v for k, v in parent.items() if k != "digest"}) != parent.get("digest"):
        raise ValueError("Parent revision mismatch")
    if not audit(case, parent)["ok"]:
        raise ValueError("Parent was not accepted")
    edited = deepcopy(case)
    spec = next((s for s in edited["schedule"] if s.get("key") == key), None)
    if not spec or spec["count"] != 1 or case["brief"]["detailed"] or not spec.get("adjustable"):
        raise ValueError("Requires a single editable room in an open program")
    if not spec["min_area"] <= area <= spec["max_area"]:
        raise ValueError("Outside the authorised interval")
    spec.update(area=area, adjustable=False)
    edited = develop(edited, use_priors=case["brief"]["use_priors"])
    instance = f"brief:{key}:1"
    rooms = deepcopy(parent["rooms"])
    target = next(r for r in rooms if r["id"] == instance)
    x, y, u, v = target["box"]
    bounds = target["box"]
    results = []
    for wall in parent["walls"]:
        if wall["spaces"] != [instance]:
            continue
        dx, dy = wall["normal"]
        dim = 0 if dx else 1
        index = dim if dx + dy > 0 else dim + 2
        if abs(wall["length"] - (v - y if dx else u - x)) > 1e-5:
            continue
        size = area / (wall["length"] - 0.16) + 0.16
        change = deepcopy(rooms)
        room = next(r for r in change if r["id"] == instance)
        room["box"][index] = round(bounds[(index + 2) % 4] - (dx + dy) * size, 6)
        room["target"] = area
        try:
            candidate = issue(edited, change, parent["params"] | {"edit": key})
        except ValueError as exc:
            results.append([wall["id"], str(exc)])
            continue
        report = audit(edited, candidate)
        results.append([wall["id"], report["issues"]])
        if report["ok"]:
            candidate.update(
                revision=parent["revision"] + 1,
                parent=parent["digest"],
                metrics=report["metrics"],
                issues=report["issues"],
            )
            candidate["digest"] = fingerprint(candidate)
            return {"case": edited, "plan": candidate, "report": report, "attempts": results}
    return {"case": edited, "plan": None, "attempts": results, "return_to": "Layout"}
