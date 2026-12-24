"""Independent remeasurement of the frozen-study files, including unaccepted trials."""

from pathlib import Path
import json
import networkx as nx
from shapely import box, union_all
from layout_engine.validation import fingerprint, measure
from layout_engine.form_intent import public_network
from .morph10 import W, load, write, offline


def footprint(t, b):
    polys = {k: box(*r) for k, r in b.items()}
    shell = union_all(list(polys.values()))
    public = t["concept"]["hierarchy"]
    pieces = [
        sum(a.area for k, a in polys.items() if (0 if k in public else 1 if k.startswith("B_") else 2) == j)
        for j in range(3)
    ]
    return dict(
        bounds=shell.bounds,
        occupied=round(shell.area, 2),
        distribution=[round(v, 2) for v in pieces],
        spans={
            k: [round(r[2] - r[0], 1), round(r[3] - r[1], 1)]
            for k, r in b.items()
            if k.startswith("B_") or k in public
        },
    )


def review(t, data):
    base = data["options"][t["variant"]]
    assert t["source"] == fingerprint(data)
    assert t["prior"] == fingerprint(base["preference"])
    item = dict(
        input=t["source"],
        prior=t["prior"],
        case=t["case"],
        errors=t["errors"],
        mode=t["mode"],
        seconds=t["seconds"],
        paths=t["paths"],
    )
    if "boxes" in t["coarse"]:
        item["coarse"] = footprint(t, t["coarse"]["boxes"])
    if t["mode"] != "detail":
        return item
    r = t["result"]
    item["passes"] = [
        dict(
            turn=e["turn"],
            status=e["position"]["status"],
            errors=e["errors"],
            sizes=footprint(t, e["position"]["boxes"]) if "boxes" in e["position"] else None,
        )
        for e in r["search"]["events"]
    ]
    if t["errors"]:
        return item
    z = r["plan"]
    original = data["problem"]
    g = r["intent"]["graph"]
    assert all(g["nodes"][k] == n for k, n in base["graph"]["nodes"].items())
    assert all(r["intent"]["sizes"][k] == v for k, v in base["sizes"].items())
    assert all(e in g["relations"] for e in base["graph"]["relations"])
    assert set(original["rooms"]) <= set(z["boxes"])
    check = measure(original, r["intent"], z)
    assert fingerprint(check) == fingerprint(r["check"]) and not check["errors"]
    assert not r["search"]["site_check"]["alerts"] and not r["search"]["operations"]["issues"]
    net = public_network(g)
    actual = nx.Graph()
    for e in z["doors"]:
        if e["a"] in net and e["b"] in net and "patient" in e["roles"] and e["kind"] in ["door", "open"]:
            actual.add_edge(e["a"], e["b"])
    assert {frozenset(e) for e in net.edges()} == {frozenset(e) for e in actual.edges()}
    paths = list(nx.all_simple_paths(actual, "MAIN", "CLIN"))
    assert sorted(paths) == sorted(t["paths"])
    item["plan"] = footprint(t, z["boxes"]) | dict(
        rooms=len(original["rooms"]),
        plan_id=check["plan_id"],
        gross=check["footprint"],
        net=check["net"],
        public_net=round(sum(check["areas"][k] for k in net), 2),
        actual=paths,
        legs=list(check["legs"]),
        enclosure=check["enclosure"],
        posts=check["posts"],
        courts=z["courts"],
        entry={e["b"]: e["point"] for e in z["doors"] if e["kind"] == "interface"},
    )
    return item


def run():
    data = load("frozen.json")
    return {p.stem: review(load(p.name), data) for p in sorted(W.glob("[0-9][0-9][a-z].json"))}


if __name__ == "__main__":
    import sys

    sys.addaudithook(offline)
    ledger = run()
    if "--record" in sys.argv:
        write("audit.json", ledger)
    for k, v in ledger.items():
        print(k, v["case"], v["errors"][:2], v.get("plan", {}).get("plan_id", "")[:16])
