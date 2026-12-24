import json, sys
from .plates10b import load, ROOT, W
from .morph10 import public_network
from layout_engine.validation import measure, fingerprint
from layout_engine.floor_concept import failures
from shapely import box
from .audit10 import review
from .morph10 import offline
import networkx as nx


def inspect(label):
    base = load("03n")["result"]
    test = load(label)
    row = test["result"]
    f = json.loads((ROOT / "frozen.json").read_bytes())
    p = f["problem"]
    ix = row["intent"]
    c = measure(p, ix, row["plan"])
    assert not c["errors"] and fingerprint(c) == fingerprint(row["check"])
    assert not row["search"]["operations"]["issues"] and not row["search"]["site_check"]["alerts"]
    info = ix["concept"]["hall_split"]
    a, b = info["main"], info["stem"]
    old = base["plan"]
    z = row["plan"]

    def rels(entries):
        return {
            e["id"]: tuple(a if k == b else k for k in (e["a"], e["b"]))
            + (e.get("kind", e.get("type")), e.get("width"), tuple(sorted(e.get("roles", []))))
            for e in entries
            if e["id"] != "hall/" + b
        }

    assert rels(old["doors"]) == rels(z["doors"])
    assert rels(ix["graph"]["relations"]) == rels(base["intent"]["graph"]["relations"])
    assert all(ix["sizes"][k] == s for k, s in base["intent"]["sizes"].items())
    assert all(ix["graph"]["nodes"][k] == s for k, s in base["intent"]["graph"]["nodes"].items())
    assert not row["trace"]["resized"] and len(c["legs"]) == len(p["trips"]) == 9

    def links(z):
        return {e["b"]: e["point"] for e in z["doors"] if e["kind"] == "interface"}

    pts = links(z)
    delta = {
        k: round(c["areas"][k] - base["check"]["areas"][k], 3)
        for k in p["rooms"]
        if abs(c["areas"][k] - base["check"]["areas"][k]) > 0.0001
    }
    from itertools import groupby

    def contract(sub):
        return [k for k, _ in groupby(a if v == b else v for v in sub)]

    journeys = {key: [contract(leg) for leg in trip] for key, trip in c["legs"].items()}
    assert journeys == base["check"]["legs"]
    assert not list(failures(ix["concept"], z, ix["graph"]))
    before = [v for v in base["check"]["enclosure"]["other_recesses"] if v["condition"] == "entry"]
    assert any(v["bounds"] == info["strip"] for v in before)
    assert [v for v in c["enclosure"]["other_recesses"] if v["condition"] == "entry"] == [
        v for v in before if v["bounds"] != info["strip"]
    ]
    from shapely import union_all

    from layout_engine.boundaries import EXTERIOR

    axes = union_all([box(*v) for v in z["boxes"].values()])
    old_pocket = box(*info["strip"])
    residual = old_pocket.difference(axes).area
    assert old_pocket.difference(axes.buffer(EXTERIOR, join_style="mitre")).area < 1e-6
    assert not c["posts"]["door_hits"]
    assert all(old["boxes"][k] == z["boxes"][k] for k in old["boxes"] if k not in row["trace"]["active"])
    assert len(p["rooms"]) == 86 and all(
        all(
            abs((old["boxes"][k][j + 2] - old["boxes"][k][j]) - (z["boxes"][k][j + 2] - z["boxes"][k][j]))
            < 1e-6
            for j in (0, 1)
        )
        for k in p["rooms"]
    )
    actual = nx.Graph()
    pub = ix["concept"]["hierarchy"]
    for e in z["doors"]:
        if e["a"] in pub and e["b"] in pub and "patient" in e["roles"] and e["kind"] in ("door", "open"):
            actual.add_edge(e["a"], e["b"])
    assert nx.is_connected(actual) and {frozenset(e) for e in actual.edges} == {
        frozenset(e) for e in public_network(ix["graph"]).edges
    }
    hall = sum(c["areas"][k] for k in (a, b))
    assert ix["sizes"][a]["area"] <= hall <= ix["sizes"][a]["cap"]
    return dict(
        axis_residual=round(residual, 4),
        room_delta=delta,
        entry=pts,
        original=links(old),
        original_hall=base["check"]["areas"][a],
        new_hall=hall,
        changed=row["trace"]["changed"],
        new_id=c["plan_id"],
        public=list(actual.edges),
        paths={k: nx.shortest_path(actual, a, k) for k in pub},
        gross=c["footprint"],
        meters=box(*z["boxes"][a]).bounds,
        legs=list(c["legs"]),
        columns=c["posts"],
        same_relations_after_contraction=True,
    )


def verify():
    d = json.loads((ROOT / "frozen.json").read_bytes())
    first = inspect("hallR")
    assert first == inspect("hallE")
    a, b = [review(load(k) | dict(mode="detail"), d)["plan"] for k in ("dockE", "dockF")]
    assert a == b and a["entry"] == load("admission")["runs"]["04a"]["plan"]["entry"]
    assert load("dockE")["result"]["plan"]["courts"] == load("04a")["result"]["plan"]["courts"]
    print("entry", first["new_id"][:20], "dock", a["plan_id"][:20])
    if "--record" in sys.argv:
        with (W / "local-audit.json").open("x", encoding="utf8") as f:
            json.dump(dict(hall=first, dock=a), f, ensure_ascii=False)


if __name__ == "__main__":
    sys.addaudithook(offline)
    verify()
