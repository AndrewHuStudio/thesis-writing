"""Secondary work-route study. Kept separate from the locked generator and its blind data."""

from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy

import shapely as sh

from experiments.layout10.clearance import clear
from tools.layout10.doors import opening
from tools.layout10.walls import solids
from tools.layout12.compose import passage
from tools.layout12.detail import issue
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

from .bench import OUT, dump, read

HEADS = {"triage", "nurse_station", "treatment", "examination", "laboratory"}


def extend(rows):
    """Only continue a transverse work rail where a complete flank is physically free."""
    added = []
    for rail in rows:
        if not rail["id"].endswith("-rail"):
            continue
        name = rail["id"][:-5]
        group = [r for r in rows if r.get("unit") == name and r.get("zone") != "staff"]
        if not group:
            continue
        x, y, u, v = rail["box"]
        axis = 0 if u - x > v - y else 1
        for sign in (-1, 1):
            new = list(rail["box"])
            for d, fn in ((1 - axis, min), (3 - axis, max)):
                new[d] = fn(new[d], fn(r["box"][d] for r in group))
            start = new[axis + (2 if sign == 1 else 0)]
            new[axis], new[axis + 2] = sorted([start, start + 2.75 * sign])
            poly = sh.box(*new)
            if any((poly & sh.box(*r["box"])).area > 1e-6 for r in rows + added):
                continue
            sides = [
                r
                for r in group
                if r["kind"] in HEADS | {"consultation"} and (sh.box(*r["box"]) & poly).length >= 2.75
            ]
            if len(sides) < 2:
                continue
            token = f"work-wing-{name}-{sign}"
            added.append(passage(token, "医护侧廊", new, zone="back"))
            # Turn the end of an exposed flank into the service hall. No existing room moves.
            for end in rows:
                if end["kind"] != "lobby":
                    continue
                border = end["box"]
                edge = border[axis + 2] if sign > 0 else border[axis]
                if not 0 <= sign * (start - edge) <= 2.5:
                    continue
                j = 1 - axis
                gate = list(new)
                gate[axis if sign > 0 else axis + 2] = edge
                if abs(border[j + 2] - new[j]) < 1e-6:
                    gate[j], gate[j + 2] = new[j] - 2.8, new[j]
                elif abs(border[j] - new[j + 2]) < 1e-6:
                    gate[j], gate[j + 2] = new[j + 2], new[j + 2] + 2.8
                else:
                    continue
                if not any((sh.box(*gate) & sh.box(*r["box"])).area > 1e-6 for r in rows + added):
                    added.append(passage(token + "-T", "医护门厅", gate, zone="back"))
    return added


def release(plan):
    """A staff door to the treatment point needs a usable approach on both sides."""
    rooms = {r["id"]: r for r in plan["rooms"]}
    doors = plan["doors"]
    for w in plan["walls"]:
        if len(w["spaces"]) != 2 or w["length"] < 2.75:
            continue
        a, b = sorted(w["spaces"], key=lambda k: rooms[k].get("zone") == "back")
        if rooms[b].get("zone") != "back" or rooms[a]["kind"] not in HEADS:
            continue
        own = [d for d in doors if d["spaces"][0] == a]
        if len(own) > 1:
            continue
        furniture = [f for f in plan["furniture"] if f["room_id"] == a]
        for rev in (False, True):
            d = opening(
                w, [b, a], "sliding", w["length"] - 1.48 if rev else 0.32, 1.15, "staff", "W-" + a, rev
            )
            panel = sh.LineString(d["sliders"][0]["travel"]).buffer(0.04)
            if any(panel.intersects(sh.box(*f["box"])) for f in furniture):
                continue
            if any(panel.intersects(sh.Polygon(leaf["sweep"])) for q in own for leaf in q["leaves"]):
                continue
            if not clear({"rooms": [rooms[a]], "doors": own + [d], "furniture": furniture}, 0.9):
                doors.append(d)
                break
    plan["solid"] = solids(plan["walls"], doors)


def variant(case, parent, name):
    if name not in ("door", "wing"):
        raise ValueError(name)
    if not audit(case, parent)["ok"]:
        raise ValueError("Original did not pass the commissioned checks")
    rooms = deepcopy(parent["rooms"])
    if name == "wing":
        rooms += extend(rooms)
    candidate = issue(case, rooms, parent["params"] | {"work_test": name})
    release(candidate)
    review = audit(case, candidate)
    candidate.update(
        parent=parent["digest"],
        revision=parent["revision"] + 1,
        metrics=review["metrics"],
        issues=review["issues"],
    )
    candidate["digest"] = fingerprint(candidate)
    return candidate, review


def report(task):
    dest, key, c, p = task
    case, plan = read(c), read(p)
    place = dest / key
    place.mkdir()
    fields = (
        "patient_m",
        "full_m",
        "staff_m",
        "staff_wait",
        "staff_count",
        "clean_soiled_overlap_m",
        "waste_public",
        "traffic_share",
        "footprint_m2",
        "exposed",
        "clinics",
        "doors",
        "approach_m",
    )
    result = {"base": {k: plan["metrics"][k] for k in fields}}
    for name in ("door", "wing"):
        try:
            change, review = variant(case, plan, name)
        except ValueError as exc:
            result[name] = {"error": str(exc)}
            continue
        dump(place / (name + ".json"), {"plan": change, "report": review})
        if review["ok"]:
            result[name] = {k: review["metrics"][k] for k in fields}
            result[name]["additions"] = len(change["rooms"]) - len(plan["rooms"])
        else:
            result[name] = {"issues": review["issues"]}
    dump(place / "comparison.json", result)
    return key, result


def run():
    dest = OUT / "workstudy"
    dest.mkdir()
    roots = sorted((OUT / "runs/open").glob("*/r01.json"))
    tasks = [(dest, p.parent.name, p.parent / "input.json", p) for p in roots if p.parent.name != "Resize"]
    tasks.append((dest, "live", OUT / "review/live-case.json", OUT / "review/live-first.json"))
    with ProcessPoolExecutor(max_workers=6) as pool:
        results = dict(pool.map(report, tasks))
    dump(dest / "comparison.json", results)
    for key, r in results.items():
        print(key, *[x.get("staff_wait", str(x)[:60]) for x in r.values()])


if __name__ == "__main__":
    run()
