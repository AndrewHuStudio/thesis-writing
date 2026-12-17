"""Offline readback including door routes, morphological measures and quantitative selection evidence."""

from pathlib import Path
from itertools import combinations
from statistics import median
from shapely import union_all, affinity

from experiments.layout05_scale import write
from experiments.layout07_trials import get, ROOT, functional_digest
from tools.layout_design import polygon, Snapshot
from tools.layout_geometry.audit import fingerprint
from tools.layout_quality import measure
from tools.layout_embedding import formal_graph
from tools.layout_journeys import service
from tools.layout07.proposal import quality


def inputs(base, label):
    record = get(base / "baseline" / label / "gate" / "input.json")
    p, b = record["project"], record["brief"]
    assert fingerprint([p, b]) == get(base / "freeze.json")["sources"][label]
    return p, b


def check(base, label, data):
    p, b = inputs(base, label)
    f, t, m = data["floor"], data["topology"], data["metrics"]
    state = dict(project=(1, p), design_brief=(1, b), spatial_topology=(data["revision"], t))
    snapshot = Snapshot(lambda keys: {k: state[k] for k in keys})
    a = measure(snapshot, f)
    s = service(f, a, p)
    assert fingerprint(s) == data["proof"]["service_sha256"]
    assert s["complete"] == s["requested"] == len(a["furniture"])
    g = formal_graph(t)
    q = quality(f, a, s, g, p)
    assert q == {k: m[k] for k in q}
    return f, t, p, a, s


def control(base, label, mode):
    folder = base / "baseline" / label / mode
    meta = get(folder / "result.json")
    if not meta["selected"]:
        return None
    rows = get(base / "joint" / (label + "06.json"))[mode]
    return dict(
        floor=get(folder / "floor_layout.json"),
        topology=get(folder / "spatial_topology.json"),
        revision=1,
        metrics=next(r for r in rows if r["selected"]),
        proof=meta["publication"],
    )


def records(base, label):
    for mode in ("side", "gate"):
        if row := control(base, label, mode):
            yield "06-" + mode, row
    folder = base / "joint" / label
    for r in get(folder / "log.json")[:-1]:
        yield "07-" + str(r["candidate"]).zfill(2), get(folder / f"r{r['revision']:02}.json")


def descriptors(f, t, p, a, s):
    shapes = {u["id"]: polygon(u) for u in f["spaces"]}
    shape = union_all(list(shapes.values()))
    by_kind = {u["id"]: u["type"] for u in a["audit"]["spaces"]}
    group = {u["id"]: u["group_id"] for u in a["audit"]["spaces"]}
    rows = list(s["records"])
    public = [k for k, v in by_kind.items() if v in ("registration", "pharmacy", "pharmacy_counter")]
    pairs = [shapes[k] for k in public if by_kind[k] != "registration"]
    nonhome = 0
    for r in rows:
        nonhome += any(by_kind[k] == "hall" and k != r["hall"] for l in r["legs"] for k in l["route"])
    g = formal_graph(t)
    traffic = g.subgraph(k for k, v in by_kind.items() if v in ("entrance", "corridor", "hall"))
    hall_targets = sum(any(by_kind[j] == "hall" for j in g[k]) for k in a["furniture"])
    angles = shape.simplify(0.0001).exterior.coords
    rects = 0
    for i in range(len(angles) - 1):
        u, v, w = (angles[j % (len(angles) - 1)] for j in (i - 1, i, i + 1))
        if abs((u[0] - v[0]) * (w[1] - v[1]) - (u[1] - v[1]) * (w[0] - v[0])) > 1e-5:
            rects += 1
    branches = {u["node_id"]: u["id"] for u in t["instances"] if not u["room_id"]}
    zone = branches["main"]
    return dict(
        corners=rects,
        public_on_hub=sum(g.has_edge(k, zone) for k in public),
        pharmacy_wall=round(pairs[0].boundary.intersection(pairs[1].boundary).length, 2),
        via_other_hall=nonhome,
        clinic_on_hall=hall_targets,
        maximum_public_degree=max(dict(traffic.degree()).values()),
        clean_waste_touch=sum(
            (shapes[i].boundary & shapes[j].boundary).length > 0.001
            for i in by_kind
            if by_kind[i] == "sterile_supply"
            for j in by_kind
            if by_kind[j] == "waste_handling"
        ),
        groups={
            k: round(
                union_all([shapes[i] for i in shapes if group[i] == k and i.startswith("brief:")]).area, 2
            )
            for k in sorted(set(group.values()))
            if k in "ABC"
        },
    )


def metrics(base):
    result = {}
    for key in "MNH":
        rows = {}
        signatures = {}
        for name, data in records(base, key):
            f, t, p, a, s = check(base, key, data)
            rows[name] = data["metrics"] | descriptors(f, t, p, a, s)
            l = union_all([polygon(r) for r in f["spaces"]])
            nodes = {u["id"]: u["node_id"] if not u["room_id"] else u["id"] for u in t["instances"]}
            node_set = {tuple(sorted([nodes[i], nodes[j]])) for i, j in formal_graph(t).edges}
            signatures[name] = (affinity.translate(l, -l.centroid.x, -l.centroid.y), node_set)
        diversity = {}
        for version in ("06", "07"):
            pairs = [v for k, v in signatures.items() if k.startswith(version)]
            if len(pairs) < 2:
                continue
            overlaps = [(x & y).area / (x | y).area for (x, _), (y, _) in combinations(pairs, 2)]
            diversity[version] = dict(
                eligible_published=len(pairs),
                unique_access_sets=len({frozenset(e) for _, e in pairs}),
                median_centered_iou=round(median(overlaps), 3),
            )
        folder = base / "joint" / key
        log = get(folder / "log.json")
        assert len(log) == 1 + len(get(folder / "options.json")["comparison"])
        for rec in [log[0], log[-1]]:
            data = get(folder / f"r{rec['revision']:02}.json")
            f, t, _, _, s = check(base, key, data)
            assert functional_digest(t, f, s) == rec["functional"] == log[0]["functional"]
        result[key] = dict(rows=rows, diversity=diversity)
        print(key, diversity, flush=True)
    live = get(base / "live2/recovery.json")
    check(base, "M", live)
    assert live["metrics"] == get(base / "joint/M/r02.json")["metrics"]
    return result


if __name__ == "__main__":
    import sys

    base = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    result = metrics(base)
    if base == ROOT:
        write(base / "verified.json", result)
    else:
        assert result == get(base / "verified.json")
