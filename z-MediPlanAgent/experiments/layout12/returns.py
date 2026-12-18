"""Exploratory second route for collection from planar, aligned clinical service rows."""

from copy import deepcopy

import shapely as sh

from tools.layout10.doors import opening
from tools.layout10.walls import solids
from tools.layout12.compose import passage
from tools.layout12.detail import issue
from tools.layout12.review import audit
from tools.layout_geometry.audit import fingerprint

from .bench import OUT, dump, read


def form(rooms, align=False):
    rails = [r for r in rooms if r["id"].endswith("-rail")]
    x, y, u, v = rails[0]["box"]
    axis = int(u - x < v - y)
    along = 1 - axis
    strips = []
    for rail in sorted(rails, key=lambda r: r["box"][axis]):
        support = [r for r in rooms if r.get("via") == rail["id"]]
        if not support:
            raise ValueError("No support band")
        side = 1 if support[0]["box"][along] > rail["box"][along] else -1
        end = along + (2 if side > 0 else 0)
        edge = support[0]["box"][end]
        if any(abs(r["box"][end] - edge) > 1e-5 for r in support):
            raise ValueError("Stepped support room")
        strips.append((rail["box"][axis], rail["box"][axis + 2], edge, side, rail["id"]))
    if len({s[3] for s in strips}) != 1:
        raise ValueError("Different facing")
    width = 2.7

    def build(x0, x1, y0, y1, name):
        bounds = [0.0] * 4
        bounds[axis], bounds[axis + 2] = x0, x1
        bounds[along], bounds[along + 2] = sorted((y0, y1))
        return passage("return-" + name, "回收通道", bounds, zone="back")

    lanes = []
    for i, (start, stop, edge, sign, key) in enumerate(strips):
        rear = edge + sign * width
        lanes.append(build(start, stop, edge, rear, key))
        if i == 0:
            continue
        _, previous, depth, _, _ = strips[i - 1]
        near = next(
            (
                r
                for r in rooms
                if r.get("zone") == "back"
                and abs(r["box"][axis] - previous) < 1e-5
                and abs(r["box"][axis + 2] - start) < 1e-5
            ),
            None,
        )
        if not near:
            raise ValueError("No connecting controlled work bay")
        front = near["box"][along + (2 if sign > 0 else 0)]
        far = max(sign * rear, sign * depth + width) * sign
        if align:
            for bank in (lanes[-1], next(el for el in lanes if el["id"] == "return-" + strips[i - 1][4])):
                offset = along + (2 if sign > 0 else 0)
                size = sign * (bank["box"][offset] - front)
                if size < 2.25:
                    bank["box"][offset] = round(front + sign * 2.25, 6)
        lanes.append(build(previous, start, front, far, "link" + str(i)))
    return lanes


def assign(case, rooms, lanes):
    updated = deepcopy(case)
    choices = [r for r in rooms if r["id"].endswith("-rail")]
    access = updated["project"]["layout_site"]["entrance_anchors"]
    reserved = set()
    for e in sorted(access, key=lambda row: row["role"]):
        if e["role"] not in {"staff", "logistics", "waste"} or e.get("first"):
            continue
        pool = [
            r
            for r in (lanes if e["role"] == "waste" else (choices[:1] + choices[-1:]))
            if r["id"] not in reserved and not r["id"].startswith("return-link")
        ]
        if not pool:
            raise ValueError("No separate staff and supply sides")
        point = sh.Point(e["point"])
        selected = min(pool, key=lambda r, point=point: point.distance(sh.box(*r["box"])))
        e["first"] = selected["id"]
        reserved.add(selected["id"])
    return updated


def handoff(plan):
    rooms = {r["id"]: r for r in plan["rooms"]}
    for wall in plan["walls"]:
        if len(wall["spaces"]) != 2:
            continue
        k, peer = sorted(wall["spaces"], key=lambda t: t.startswith("return-"))
        if not peer.startswith("return-u") or rooms[k]["kind"] != "waste_handling":
            continue
        # Keep the room's original receiving door. Put the return track on the collection side.
        length = wall["length"]
        d = opening(wall, [peer, k], "sliding", length - 1.32, 1.10, "logistics", "collection-" + k, True)
        plan["doors"].append(d)
        f = next(item for item in plan["furniture"] if item["room_id"] == k)
        x, y, u, v = rooms[k]["clear"]
        p, q = d["segment"]
        f["box"] = [x + 0.12, y + 0.12, x + 1.24, y + 0.68]
        if p[0] == q[0]:
            i = x + 0.16 if p[0] < x else u - 0.72
            f["box"] = [i, y + 0.12, i + 0.56, y + 1.24]
        elif p[1] > v:
            f["box"] = [x + 0.12, v - 0.72, x + 1.24, v - 0.16]
    plan["solid"] = solids(plan["walls"], plan["doors"])


def separate(plan, align):
    """Keep a single controlled staff crossing and prohibit passage through transfer hatches."""
    rooms = {r["id"]: r for r in plan["rooms"]}
    walls = {w["id"]: w for w in plan["walls"]}
    gates = []
    keep = []
    for d in plan["doors"]:
        x, y = sorted(d["spaces"], key=lambda k: k.startswith("return-"))
        if y.startswith("return-link") and x.startswith("service-"):
            gates.append(d)
        else:
            keep.append(d)
    if not gates:
        raise ValueError("Missing staff crossover")
    g = gates[0]
    wall = walls[g["wall_id"]]
    keep.append(opening(wall, g["spaces"], "automatic", (wall["length"] - 1.15) / 2, 1.15, "staff", g["id"]))
    for w in walls.values():
        if len(w["spaces"]) != 2:
            continue
        a, b = sorted(w["spaces"], key=lambda k: rooms[k]["kind"] != "waste_handling")
        if rooms[a]["kind"] != "waste_handling" or b.startswith("return-") or not b.endswith("-rail"):
            continue
        keep.append(opening(w, [a, b], "window", (w["length"] - 1.1) / 2, 1.1, "staff", "transfer-" + a))
        if align:
            item = next(v for v in plan["furniture"] if v["room_id"] == a)
            x, y, u, v = rooms[a]["clear"]
            first, last = keep[-1]["segment"]
            gap = 0.94
            if first[0] == last[0]:
                depth = min(2.0, u - x - 2 * gap)
                if depth < 0.90:
                    raise ValueError("Insufficient collection space")
                item["box"] = [x + gap, v - 0.60, x + gap + depth, v - 0.06]
            else:
                depth = min(2.0, v - y - 2 * gap)
                if depth < 0.90:
                    raise ValueError("Insufficient collection space")
                item["box"] = [u - 0.60, y + gap, u - 0.06, y + gap + depth]
    plan["doors"] = keep
    plan["solid"] = solids(plan["walls"], keep)


def explore(case, source, transfer=False, align=False):
    rows = deepcopy(source["rooms"])
    lanes = form(rows, align)
    new = assign(case, rows, lanes)
    if transfer:
        for r in rows:
            if r["kind"] == "waste_handling":
                r["via"] = "return-" + r["via"]
    plan = issue(new, rows + lanes, source["params"] | {"collect": True})
    if transfer:
        separate(plan, align)
    else:
        handoff(plan)
    report = audit(new, plan)
    plan.update(
        revision=source["revision"] + 1,
        parent=source["digest"],
        metrics=report["metrics"],
        issues=report["issues"],
    )
    plan["digest"] = fingerprint(plan)
    return {"case": new, "plan": plan, "report": report}


def run(stage):
    dest = OUT / stage
    dest.mkdir()
    tasks = {"live": (read(OUT / "review/live-case.json"), read(OUT / "review/live-first.json"))}
    for f in sorted((OUT / "runs/open").glob("*/trial07.json")):
        o = read(f)
        if o["report"]["ok"] and any(
            a["role"] == "waste" for a in o["plan"]["project"]["layout_site"]["entrance_anchors"]
        ):
            tasks[f.parent.name] = (read(f.parent / "input.json"), o["plan"])
    results = {}
    for label, (case, parent) in tasks.items():
        try:
            response = explore(
                case, parent, stage.startswith(("return03", "return04")), stage.startswith("return04")
            )
        except ValueError as exc:
            results[label] = {"error": str(exc)}
            print(label, str(exc))
            continue
        dump(dest / (label + ".json"), response)
        row = response["report"]
        if not row["ok"]:
            results[label] = {"errors": row["issues"]}
            print(label, row["issues"][:3])
            continue
        fields = [
            "clean_soiled_overlap_m",
            "clean_soiled_spaces",
            "waste_m",
            "staff_m",
            "staff_wait",
            "traffic_share",
            "waste_public",
            "patient_m",
            "footprint_m2",
            "full_m",
            "exposed",
            "approach_m",
        ]
        results[label] = {k: [parent["metrics"][k], row["metrics"][k]] for k in fields}
        print(label, results[label]["clean_soiled_overlap_m"], results[label]["staff_wait"])
    dump(dest / "summary.json", results)


if __name__ == "__main__":
    import sys

    run(sys.argv[1])
