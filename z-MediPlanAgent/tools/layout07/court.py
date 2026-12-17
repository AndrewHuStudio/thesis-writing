"""Close a public loop around an unbuilt core. The actual inner boundary participates in every check."""

from itertools import permutations, product
from tools.layout_design import polygon
from .assembly import place
from .units import variations, front_priority


def courtyards(project, context, entry, groups, rooms, data, log):
    if len(groups) != 3:
        return
    axis, domain, offsets = context
    dx, dy = axis
    fixed = [polygon(r) for r in project.get("fixed_objects", []) if r["kind"] == "court"]
    # Fix the unbuilt centre to an actual site feature where available.
    target = fixed[0].envelope if fixed else None
    adjacent = sorted(
        [r for r in rooms if r.public and r.kind in ("pharmacy", "registration", "pharmacy_counter")],
        key=front_priority,
    )
    menus = []
    for hall, rows in groups.values():
        mandatory = hall.id in project["joint_program"].get("mandatory_halls", [])
        options = list(variations(hall, [r for r in rows if r not in adjacent], mandatory, [], data))
        best = {}
        for u in options:
            if u.mode not in best or u.risk < best[u.mode].risk:
                best[u.mode] = u
        menus.append(list(best.values()))
    rim = 2.8
    tested = 0
    fits = {}
    for group_set in product(*menus):
        if len(rooms) + 5 - sum(u.mode == "bypass" for u in group_set) > 60:
            continue
        for west, north, east in permutations(group_set):
            if north.mode == "cross":
                continue
            order = west, north, east
            width = max(north.width, sum(round(r.area / 5, 3) for r in adjacent) + 4.2, 2 * rim + 6)
            length = max(min(west.width, 16), min(east.width, 16), 2 * rim + 7)
            shifts = offsets[:25]
            if target is not None:
                a, b, c, d = target.bounds
                width = max(width, 2 * rim + abs(dy) * (c - a) + abs(dx) * (d - b))
                length = max(length, 2 * rim + abs(dx) * (c - a) + abs(dy) * (d - b))
                u, v = entry["point"]
                x, y = target.centroid.x - u, target.centroid.y - v
                shifts = [(x * dy - y * dx, x * dx + y * dy - length / 2 - (5 if adjacent else 3.6))]
            trial = None
            for shift in (0, -2.5, 2.5) if fixed else (0,):
                tested += 1
                trial = place(
                    order,
                    ("W", "N", "E"),
                    adjacent,
                    0,
                    entry,
                    axis,
                    domain,
                    shifts,
                    60,
                    ring=(round(width, 3), round(length, 3), rim, shift),
                )
                if trial:
                    break
            if not trial:
                continue
            style = sum(i.mode == "cross" for i in order)
            if style not in fits or trial.score < fits[style].score:
                fits[style] = trial
    log["court_trials"] = tested
    if not fits:
        log["rejected"].append(dict(family="围院", reason="no ring with required interfaces fits"))
    for k in sorted(fits, reverse=True)[:2]:
        yield fits[k], dict(
            change="绕固定庭院布置公共环廊" if fixed else "在公共厅内部围合露天庭院", cross_units=k
        )
