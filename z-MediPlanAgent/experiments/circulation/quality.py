from statistics import mean
from shapely import box, LineString
from layout_engine.structure import network


def usage(project, plan, check):
    """Distinguish exposure from overlap, and full arrival from the indoor portion."""
    g = network(plan)
    routes = check["routes"]
    waiting = {k for k, r in project["rooms"].items() if r["kind"] == "hall"}
    groups = {role: [r for r in routes if r["role"] == role] for role in check["indoor"]}
    supply = groups.get("logistics", [])
    waste = groups.get("waste", [])
    same = set().union(*(set(r["cells"]) & set(g) for r in supply))
    lengths = {
        role: dict(
            n=len(trips),
            indoor_m=round(mean(t["indoor"] for t in trips), 2),
            outside_m=round(mean(t["outdoor"] for t in trips), 2),
            combined_m=round(mean(t["outdoor"] + t["indoor"] for t in trips), 2),
        )
        for role, trips in groups.items()
    }

    def path(t):
        pts = t["points"]
        return LineString(pts) if len(pts) > 1 else LineString()

    return dict(
        travel_by_task=lengths,
        crossing_waiting=[
            t["id"] for t in groups.get("staff", []) if set(t["cells"]) & waiting - set(t["stops"])
        ],
        waste_shares_circulation=[t["id"] for t in waste if set(t["cells"]) & same],
        waste_supply_pairs=len(supply) * len(waste),
        overlap_pairs_over_10cm=sum(
            path(a).intersection(path(b)).length > 0.1 for a in waste for b in supply
        ),
        incl_waiting_ratio=round(
            (check["traffic"] + sum(box(*plan["boxes"][k]).area for k in waiting)) / check["axis_area"], 5
        ),
    )
