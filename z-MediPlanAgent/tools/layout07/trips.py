"""Compare the additional registration and collection journeys on the same measured portals."""

from statistics import median

from tools.layout_journeys import Walking
from tools.layout_design import polygon


def extended(layout, report, journeys, project):
    audit = report["audit"]
    rooms = {r["id"]: polygon(r) for r in layout["spaces"]}
    by_type = {}
    for s in audit["spaces"]:
        by_type.setdefault(s["type"], []).append(s["id"])
    pair = [by_type.get(k, []) for k in ("registration", "pharmacy_counter")]
    if not all(len(x) == 1 for x in pair):
        return None
    reg, counter = (x[0] for x in pair)
    walk = Walking(rooms, audit["openings"])
    lengths = []
    for row in journeys["records"]:
        start = row["start"]
        route = [start, reg, row["hall"], row["clinic"], counter, start]
        available = []
        for auth in audit["entrances"]["assignments"]:
            if start not in auth["entrance_ids"] or not set(route[1:-1]) <= set(auth["reached_ids"]):
                continue
            allowed = set(auth["transit_ids"]) - set(project.get("prohibited_transit", []))
            legs = [walk.leg(x, y, allowed) for x, y in zip(route, route[1:])]
            if all(legs):
                available.append(sum(s["length_m"] for s in legs))
        if available:
            lengths.append(min(available))
    return dict(
        complete=len(lengths),
        median_m=round(median(lengths), 3) if lengths else None,
        longest_m=round(max(lengths), 3) if lengths else None,
    )
