from itertools import pairwise
from math import dist

from domain.inputs import boundary_from


def measurements(source):
    boundary = boundary_from(source)
    lengths = [dist(a, b) for a, b in pairwise(boundary["local_ring"])]
    return dict(boundary["summary"], perimeter_m=round(sum(lengths), 2),
                edges_m=[round(value, 2) for value in lengths], longest_m=round(max(lengths), 2),
                entrance_selected=not boundary["entrance_suggested"])


def inventory(source):
    floor = source.get("floor") or {}
    program = source.get("program") or {}
    analysis = floor.get("agent_analysis") or source.get("analysis") or {}
    spaces = floor.get("spaces") or program.get("rooms", [])
    return {"space_count": len(spaces), "project": floor.get("project") or program.get("project_type"),
            "blockers": floor.get("blockers", []),
            "spaces": [{k: r[k] for k in ("id", "name", "type", "count", "target_net_m2", "min_area_m2", "max_area_m2",
                                          "source") if k in r} for r in spaces],
            "area_account": floor.get("area_account"), "missing": program.get("missing", []),
            "findings": [{k: f[k] for k in ("title", "reading", "source", "quote", "question") if k in f}
                         for f in analysis.get("findings", [])]}
