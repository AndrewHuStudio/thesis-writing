"""Counterfactual for access control and matched endpoint comparison on the paired commissions."""

import networkx as nx
from statistics import median
from concurrent.futures import ProcessPoolExecutor
from .audit import recheck, get, write, ROOT


def inspect(folder):
    record = get(folder / "r01.json")
    a, s, paths = recheck(get(folder / "input.json"), record)
    kinds = {r["id"]: r["type"] for r in a["audit"]["spaces"]}
    graph = nx.Graph((d["from_id"], d["to_id"]) for d in a["audit"]["openings"] if d["to_id"])
    corridors = {k for k, v in kinds.items() if v in ("hall", "corridor")}
    bypass = []
    for row in s["records"]:
        view = graph.subgraph((corridors | {row["clinic"], row["start"]}) - {row["hall"]})
        if nx.has_path(view, row["start"], row["clinic"]):
            bypass.append(row["clinic"])
    dest = {}
    for p in paths:
        dest[p["role"], p["target"]] = (p["length_m"], any(kinds[k] == "hall" for k in p["route"][1:-1]))
    return dict(bypass=len(bypass), clinics=len(s["records"]), through=record["metrics"]["through"]), dest


def pair(key):
    base, first = inspect(ROOT / "paired/standard" / key)
    relay, second = inspect(ROOT / "paired/relay" / key)
    out = {"standard": base, "relay": relay}
    for tag in ("staff", "logistics", "consultation"):
        common = sorted(
            k
            for k in first.keys() & second.keys()
            if k[0] == tag or (tag == "consultation" and k[1].startswith(("brief:first", "brief:clinic")))
        )
        if not common:
            continue

        def stats(matrix):
            trips = [matrix[k] for k in common]
            return dict(
                via_hall=sum(q[1] for q in trips),
                median=round(median(v for v, _ in trips), 3),
                longest=round(max(v for v, _ in trips), 3),
            )

        out[tag] = dict(
            endpoints=[k[1] for k in common], count=len(common), standard=stats(first), relay=stats(second)
        )
    return key, out


if __name__ == "__main__":
    data = get(ROOT / "paired/audit.json")
    pairs = [
        k
        for k in get(ROOT / "paired/inputs.json")
        if all(data["paired/" + arm + "/" + k] for arm in ("relay", "standard"))
    ]
    with ProcessPoolExecutor(max_workers=4) as pool:
        result = dict(pool.map(pair, pairs))
    write(ROOT / "matched_roles.json", result)
    for tag in ("staff", "consultation", "logistics"):
        rows = [v[tag] for v in result.values() if tag in v]
        print(
            tag,
            sum(z["count"] for z in rows),
            [sum(z[k]["via_hall"] for z in rows) for k in ("standard", "relay")],
        )
    print("If gates were open", sum(v["relay"]["bypass"] for v in result.values()))
