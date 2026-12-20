"""Compare the labelled direct-access graph with actual openings. Do not estimate metres from pixels."""

from collections import Counter
from statistics import quantiles
from math import dist
import json
import networkx as nx
from shapely import Polygon
from tools.medigraph import DATASETS
from tools.layout_design import polygon
from .run import get, write, ROOT
from . import SOURCE


def built(folder):
    r = get(folder / "r01.json")
    t = {z["id"]: z["semantics"]["type"] for z in r["topology"]["instances"]}
    room = {z["id"]: polygon(z) for z in r["floor"]["spaces"]}
    edges = [(z["from_id"], z["to_id"]) for z in r["floor"]["openings"] if z["to_id"]]
    return t, room, edges


def surveyed():
    dataset = DATASETS
    manifest = get(dataset / "manifest.json")
    refs = {
        x["sample_id"]: x
        for x in map(
            json.loads, (dataset / "access_review/direct_access.jsonl").read_text("utf8").splitlines()
        )
    }
    for row in manifest["samples"]:
        path = SOURCE.parent / row["files"]["annotation"]["path"]
        spaces = json.loads(path.read_text("utf-8-sig"))["spaces"]
        types = {s["id"]: s["type"] for s in spaces}
        room = {
            s["id"]: Polygon(s["polygon_px"])
            for s in spaces
            if s["level"] == "room" and s["type"] == "consultation"
        }
        yield types, room, refs[row["sample_id"]]["access"]


def summarize(items):
    count = Counter()
    ratios = []
    loads = []
    hops = []
    hall_access = []
    for types, shapes, edges in items:
        count["drawings"] += 1
        g = nx.Graph()
        g.add_nodes_from(types)
        g.add_edges_from(edges)
        corridors = [k for k, t in types.items() if t == "corridor"]
        halls = [k for k, t in types.items() if t == "hall"]
        pub = g.subgraph(corridors + halls)
        count["branch"] += int(any(d >= 3 for _, d in pub.degree()))
        count["loop"] += int(bool(nx.cycle_basis(pub)))
        near = nx.multi_source_dijkstra_path_length(pub, halls) if halls else {}
        for k in corridors:
            n = sum(types[i] == "consultation" for i in g[k])
            if n:
                loads.append(n)
                count["corridor_with_staff"] += int(any(types[i] == "staff_support" for i in g[k]))
        for k, t in types.items():
            if t != "consultation":
                continue
            count["clinics"] += 1
            adj = {types[j] for j in g[k]}
            count["links_hall"] += int("hall" in adj)
            count["links_corridor"] += int("corridor" in adj)
            count["nurse_one_step"] += int("nurse_station" in adj)
            count["nurse_two_steps"] += int(
                any(any(types[j] == "nurse_station" for j in g[i]) for i in g[k] if i in pub)
            )
            ds = [near[i] + 1 for i in g[k] if i in near]
            if ds:
                hops.append(min(ds))
            if k in shapes:
                a, b, c = list(shapes[k].minimum_rotated_rectangle.exterior.coords)[:3]
                w, h = sorted((dist(a, b), dist(b, c)))
                ratios.append(h / w)
        for k in halls:
            n = sum(types[j] == "consultation" for j in g[k])
            if n:
                hall_access.append(n)

    def stats(x):
        return dict(
            n=len(x), q=[round(v, 4) for v in quantiles(x, n=4, method="inclusive")] if len(x) > 1 else x
        )

    return dict(
        **count,
        loads=stats(loads),
        aspect=stats(ratios),
        hops=stats(hops),
        direct_per_hall=stats(hall_access)
    )


def run():
    data = dict(survey=summarize(surveyed()))
    for mode in ("final", "blind", "relay", "paired/standard", "paired/relay", "courts", "courtyard"):
        folders = sorted(f.parent for f in (ROOT / mode).glob("*/r01.json"))
        data[mode] = summarize(map(built, folders))
    survey = get(ROOT / "survey.json")
    for k in ("drawings", "clinics", "branch", "loop"):
        assert survey["source"]["counts"][k] == data["survey"][k]
    assert survey["source"]["clinic_aspect"] == data["survey"]["aspect"]["q"][1]
    write(ROOT / "morphology.json", data)
    for k, d in data.items():
        print(k, d)


if __name__ == "__main__":
    run()
