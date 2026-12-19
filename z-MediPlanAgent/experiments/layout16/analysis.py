"""Compare like-for-like clinical departments, separate external approaches and indoor exposures."""

from collections import Counter
from itertools import combinations
from statistics import mean

import shapely as sh

from experiments.layout14.batch import read, write
from tools.layout15.measure import schedule
from tools.layout16.analyst import program
from tools.layout16.review import frozen

from .draw import issued
from .survey import BASE, function


def shares(p):
    measured = schedule(p)["rooms"]
    totals = Counter()
    for r in p["rooms"]:
        group = r["group"]
        scope = {
            "急诊中心": "emergency",
            "住院联系": "inpatient",
            "检验中心": "shared_medical_technical",
            "医学影像": "shared_medical_technical",
            "共享医技": "shared_medical_technical",
        }.get(group)
        if r["kind"] == "lobby":
            scope = "shared_public_service"
        if group == "药房":
            category = "pharmacy"
        else:
            category = function(r | {"scope": scope})
        totals[category] += measured[r["id"]]["sqm"]
    return {k: round(v / totals.total(), 5) for k, v in totals.items()}


def outside(r):
    entries = r["clearance"]["entries"]
    lines = {k: sh.LineString(v["approach"]) for k, v in entries.items()}
    overlay = []
    for a, b in combinations(lines, 2):
        if entries[a]["role"] == entries[b]["role"]:
            continue
        cut = lines[a] & lines[b]
        if cut.is_empty:
            continue
        overlay.append(
            {
                "ids": [a, b],
                "roles": [entries[k]["role"] for k in (a, b)],
                "same_gate": entries[a]["point"] == entries[b]["point"],
                "shared_m": round(cut.length, 3),
                "points": sum(g.geom_type == "Point" for g in sh.get_parts(cut)),
            }
        )
    return {"overlap": overlay, "approach_m": {k: round(t.length, 2) for k, t in lines.items()}}


def common(r, groups, route="patient"):
    lookup = {x["id"]: x["group"] for x in r["plan"]["rooms"]}
    ts = r["review"]["journeys"]["routes"][route]
    selected = [t["length_m"] for t in ts if lookup[t["target"]] in groups]
    return round(mean(selected), 2)


def compare(row, old):
    groups = row["case"]["departments"]
    if old["request"] != row["request"] or any(old["case"]["departments"][g] != n for g, n in groups.items()):
        raise ValueError("Cohort conflict")
    return {
        "groups": list(groups),
        "n": sum(groups.values()),
        "linked_main_only": common(old, groups, "main_counter"),
        "updated_main_only": common(row, groups, "main_counter"),
        "linked": common(old, groups),
        "updated": common(row, groups),
    }


def main():
    summary = {}
    for row in read(BASE / "table.json"):
        label = row["label"]
        r = issued(label)
        if not r["ok"]:
            raise ValueError("Unreviewed " + label)
        p = r["plan"]
        v = r["review"]
        output = {"shares": shares(p), "exterior": outside(r)}
        if row["version"] == 16:
            errors = frozen(program(r["request"]), r["case"], r["organization"])
            if errors:
                raise ValueError(errors)
            walls = {w["id"]: w for w in p["walls"]}
            blocked = sh.union_all(
                [sh.box(*col["box"]) for col in p["grid"]["columns"]]
                + [sh.LineString(d["segment"]) for d in p["doors"]]
            )
            for w in p["windows"]:
                wall = walls[w["wall"]]
                seg = sh.LineString(w["segment"])
                if (
                    wall["kind"] != "exterior"
                    or not sh.LineString(wall["axis"]).buffer(0.00001).covers(seg)
                    or seg.intersects(blocked)
                ):
                    raise ValueError("Invalid facade glazing")
            paths = v["journeys"]["routes"]
            if paths.get("diagnosis") and "emergency" in paths:
                acute = sh.union_all([sh.LineString(t["points"]) for t in paths["emergency"]])
                tests = sh.union_all([sh.LineString(t["points"]) for t in paths["diagnosis"]])
                output["diagnosis_emergency_m"] = round((acute & tests).length, 2)
            if (
                label.split("-")[0] in ("Base", "Mixed", "Medium", "Large", "Campus", "Regional")
                and "-site-" not in label
            ):
                output["matched"] = compare(r, issued(label.split("-")[0] + "-linked"))
        print(
            label,
            output.get("matched"),
            len(output["exterior"]["overlap"]),
            output.get("diagnosis_emergency_m"),
        )
        summary[label] = output
    write(BASE / "comparison.json", summary)


if __name__ == "__main__":
    main()
