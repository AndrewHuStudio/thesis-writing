from pilot import *
from check import shapes, check
from shapely import Point
import networkx as nx
import traceback


def audit(base, plan):
    facts = check(b, plan, base)
    metrics = review(b, plan, design)
    continuous = continuity(b, plan, design, metrics)
    polys = shapes(plan)
    nets = {"public": nx.Graph(), "staff": nx.Graph()}
    for d in plan["doors"]:
        a, z, m = d["a"], d["b"], d["mode"]
        if m in ("counter", "pending"):
            continue
        if m in ("public", "patient", "main"):
            nets["public"].add_edge(a, z or "@main")
        if m != "main":
            nets["staff"].add_edge(a, z or "@office")
    paths = {}
    for name, g in nets.items():
        start = "@main" if name == "public" else "@office"
        # No route may cut through a treatment room.
        for k in list(g):
            if k not in members and k in aim and g.degree(k) > 1:
                if any(
                    a == k and m == "controlled" or z == k and m == "controlled"
                    for a, z, m in b["links"]
                ):
                    g.remove_node(k)
                    for d in plan["doors"]:
                        if k in (d["a"], d["b"]) and d["mode"] == "controlled" and name == "staff":
                            t = d["b"] if d["a"] == k else d["a"]
                            g.add_edge(t, (k, t))
        paths[name] = {str(k): v for k, v in nx.single_source_shortest_path(g, start).items()}
    # Read only the intended handoff pair, never positions or prior geometry.
    pairs = {tuple(mark["rooms"]) for mark in json.loads(source.read_bytes())["handoff_notes"]}
    walls = []
    for a, z in sorted(pairs):
        segment = polys[a].boundary.intersection(polys[z].boundary)
        walls.append(
            [
                a,
                z,
                segment.length * design["metres_per_unit"],
                [d["mode"] for d in plan["doors"] if {d["a"], d["b"]} == {a, z}],
            ]
        )
    posts = [Point(x, y) for x, y in product(*plan["grid"])]
    clear = [(k, pt.x, pt.y) for k, s in polys.items() for pt in posts if s.contains(pt)]
    return dict(
        audit=facts,
        metrics=metrics,
        continuous=continuous,
        paths=paths,
        walls=walls,
        free_posts=clear,
    )


if __name__ == "__main__":
    for tag in sys.argv[1:]:
        for f in (HERE / tag).glob("*[0-9].json"):
            row = json.loads(f.read_bytes())
            plan = row["plan"]
            print(tag, f.name, row["base"]["draw"], plan["status"], end=" ")
            if not "parts" in plan:
                print()
                continue
            try:
                facts = audit(row["base"], plan)
                print(facts["metrics"]["widths"], facts["continuous"], facts["walls"])
            except Exception:
                print(traceback.format_exc().splitlines()[-3:])
