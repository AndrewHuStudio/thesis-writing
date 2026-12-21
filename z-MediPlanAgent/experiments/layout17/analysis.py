"""Read the final geometry back against the original commission and compare like for like."""

import csv
import json
from functools import lru_cache
from itertools import combinations
from zipfile import ZipFile

import shapely as sh

from core.workspace import ROOT
from experiments.layout14.batch import read, write
from experiments.layout16.analysis import outside, shares
from tools.layout10.location import domain
from tools.layout15.measure import schedule
from tools.layout17.frame import world
from tools.layout17.generate import unchanged
from tools.layout17.measure import distance, distinct, facts, mass
from tools.layout17.topology import program

from .blind import verify
from .cases import inputs, lots
from .survey import BASE


@lru_cache(maxsize=5)
def issued(label):
    if label.startswith("Alt-"):
        return read(BASE / "arrival" / (label[4:] + ".json"))
    if label.startswith("Old-"):
        key = label[4:] + "-ring.json"
        path = BASE.parent / "layout16/issued" / key
        if path.exists():
            return read(path)
        with ZipFile(ROOT / "../docs/layout/layout16/evidence.zip") as z:
            return json.loads(z.read("layout16/issued/" + key))
    for folder in ("confirmed", "holdout", "cross"):
        p = BASE / folder / "issued" / (label + ".json")
        if p.exists():
            return read(p)
    raise FileNotFoundError(label)


def names(extended=True):
    labels = []
    for folder in ("confirmed", "holdout", "cross"):
        for f in sorted((BASE / folder / "runs").glob("*.json")):
            labels += read(f)["keys"]
    if extended:
        labels.extend("Alt-" + t["id"] for t in read(BASE / "arrival.json") if t["changed"])
    return labels


def inspect(r):
    assert r["ok"] and all(r[k]["ok"] for k in ["report", "check", "clearance", "review"])
    c = program(r["request"])
    p = r["plan"]
    if not c["compact"]:
        assert not unchanged(c, r["case"], r["organization"])
    assert r["case"]["vertical"] == c["vertical"]
    raw = r["request"]
    project = raw.get("project") or {"layout_site": {"units": "m", **raw}, "fixed_objects": []}
    physical = world(mass(p).buffer(p["outset"], join_style="mitre"), c)
    assert domain(project).covers(physical)
    assert not r["clearance"]["square_post_hits"]
    walls = {w["id"]: w for w in p["walls"]}
    obstacles = sh.union_all(
        [sh.box(*col["box"]) for col in p["grid"]["columns"]]
        + [sh.LineString(d["segment"]) for d in p["doors"]]
    )
    for w in p["windows"]:
        wall = walls[w["wall"]]
        seg = sh.LineString(w["segment"])
        assert wall["kind"] == "exterior" and sh.LineString(wall["axis"]).buffer(0.00001).covers(seg)
        assert not seg.intersects(obstacles)
    f = facts(r)
    assert json.loads(json.dumps(f)) == r["facts"]
    contacts = r["review"]["journeys"]["contacts"]
    return f | {
        "external": outside(r),
        "contacts": contacts,
        "shape": sh.to_geojson(physical),
        "shares": shares(p),
        "rooms_net": r["review"]["metrics"]["area_m2"],
        "warnings": r["review"]["warnings"],
        "clinical": r["case"]["vertical"],
        "windows": len(p["windows"]),
        "load": c["load"],
        "inferred": c["inferred"],
        "mark": r["method"],
        "world_checked": True,
    }


def compare(x, y):
    a, b = [issued(i)["plan"] for i in (x, y)]
    return {"names": [x, y], "different_graph": distinct(a, b), "d4_distance": distance(mass(a), mass(b))}


def main():
    verify()
    data = {}
    labels = names(extended=False)
    for name in labels:
        data[name] = inspect(issued(name))
    assert set(inputs()) - {n.split("-")[0] for n in data} == set()
    allnames = [k for k in data if k.startswith("Campus-")]
    assert len(allnames) == 5 and all(
        issued(n)["request"] == issued(allnames[0])["request"] for n in allnames
    )
    d = [compare(x, y) for x, y in combinations(allnames, 2)]
    assert all(q["different_graph"] and q["d4_distance"] >= 0.16 for q in d)
    assert all(data[n]["clinical"] == data["Elbow"]["clinical"] for n in lots())
    boundaries = [compare(x, y) for x, y in combinations(lots(), 2)]
    controls = [compare("Elbow", n) for n in ["Turn", "Inset"]]
    previous = {}
    for key in ["Small", "Base", "Medium", "Large", "Campus", "Regional"]:
        old = issued("Old-" + key)
        name = "Campus-1" if key == "Campus" else key
        new = issued(name)
        assert old["request"] == new["request"] and old["case"]["vertical"] == new["case"]["vertical"]
        q = old["review"]
        previous[name] = {
            "walks_m": q["metrics"]["outpatient_m"],
            "staff_wait": q["metrics"]["staff_wait"],
            "waste_public": q["metrics"]["waste_public"],
            "straight_m": q["metrics"]["straight"]["m"],
            "circulation": shares(old["plan"])["circulation"],
            "clean_dirty": q["journeys"]["contacts"].get("waste-logistics", {}),
            "external": outside(old),
        }
        terms = ["walks_m", "staff_wait", "waste_public", "circulation", "straight_m"]
        print(name, [(previous[name][k], data[name][k]) for k in terms])
    print(
        "Site pairs",
        sum(p["different_graph"] for p in boundaries),
        sum(p["d4_distance"] >= 0.16 for p in boundaries),
    )
    print(controls, min(p["d4_distance"] for p in d), max(p["d4_distance"] for p in d))
    write(
        BASE / "analysis.json",
        {"outcomes": data, "layout16": previous, "same": d, "lots": boundaries, "controls": controls},
    )
    write(BASE / "schedules.json", {name: schedule(issued(name)["plan"]) for name in labels})
    with (BASE / "summary.csv").open("w", encoding="utf-8-sig", newline="") as out:
        keys = [
            "load",
            "rooms",
            "clinic_count",
            "area_m2",
            "fill",
            "land_share",
            "margin_m",
            "outside_m2",
            "junctions",
            "cycles",
            "turns",
            "centres",
            "pitch",
            "columns",
            "windows",
            "walks_m",
            "main_approach_m",
            "staff_wait",
            "waste_public",
            "circulation",
            "straight_m",
            "fissure_m2",
            "residual_m2",
            "warnings",
        ]
        w = csv.writer(out)
        w.writerow(["id", *keys])
        for label, r in data.items():
            w.writerow([label, *[r[k] for k in keys]])


if __name__ == "__main__":
    main()
