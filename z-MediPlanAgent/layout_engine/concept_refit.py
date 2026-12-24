"""Supplementary local trials. Grow a wall into a measured rectangular void, trim opposite rooms."""
from copy import deepcopy

from shapely import Polygon, box, union_all
from .concept_grid import review_with_grid
from .floor_concept import failures
from .validation import measure


def alternatives(position, gap, sizes):
    bounds = gap["bounds"]
    hole = Polygon(gap["outline"], gap["holes"])
    if hole.envelope.area - hole.area > 1e-6:
        return
    rects = position["boxes"]
    start = union_all([box(*r) for r in rects.values()] + [hole])
    for key in gap["spaces"]:
        for side in range(4):
            i = side % 2
            j = 1 - i
            r = rects[key]
            if r[side] != bounds[(side + 2) % 4] or r[j] > bounds[j] or r[j+2] < bounds[j+2]:
                continue
            trial = deepcopy(position)
            deltas = trial["boxes"]
            change = {key}
            deltas[key][side] = bounds[side]
            shape = box(*deltas[key])
            for other, v in rects.items():
                if other == key or shape.intersection(box(*v)).area < 1e-6:
                    continue
                deltas[other][(side + 2) % 4] = bounds[side]
                change.add(other)
            if not all(accepts(sizes[k], deltas[k]) for k in change):
                continue
            target = union_all([box(*r) for r in deltas.values()])
            if target.symmetric_difference(start).area > 1e-6:
                continue
            if abs(target.area - sum(box(*r).area for r in deltas.values())) > 1e-6:
                continue
            yield trial, sorted(change)


def accepts(s, r):
    a,b = sorted(r[i+2]-r[i]-.2 for i in (0,1))
    return (a >= s["short"]-1e-6 and b <= a*s.get("aspect",2.35)+1e-6
            and s["area"]-1e-6 <= a*b <= s["cap"]+1e-6)


def retry(data, intent, event):
    c = data["concept"]
    base = min([event] + [r for r in event.get("repairs",[]) if r.get("review")],
               key=lambda r:r.get("review",r.get("initial",{})).get("enclosure",{}).get("unassigned_m2",1e8))
    holes = (base.get("review") or base["initial"]).get("gaps",[])
    if not 1 <= len(holes) <= 3:
        return dict(errors=["scope"])
    todo = [(base["position"], [])]
    for gap in holes:
        todo = [(next_pos, changes + [diff]) for pos, changes in todo
                for next_pos,diff in alternatives(pos,gap,intent["sizes"])][:10]
    p, g = data["brief"]["problem"], intent["graph"]
    reports = []
    for pos, changes in todo:
        row = review_with_grid(p,g,intent["sizes"],pos,c["pitch"],event["position"]["seed"])
        report = dict(changes=changes,errors=row["errors"],grids=row.get("grids"))
        reports.append(report)
        if row["errors"]:
            continue
        check=measure(p,intent,row["plan"])
        report["errors"] = check["errors"] + list(failures(c,row["plan"],g))
        if not report["errors"]:
            return dict(errors=[],trials=reports,plan=row["plan"],check=check,intent=intent,concept=c)
    return dict(errors=["no verified wall shift"],trials=reports)
