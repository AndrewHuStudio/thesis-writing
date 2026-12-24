"""Read-only comparison of archived doors. No dependency from design or search."""

from collections import Counter
import sys
import json
import networkx as nx
from core.workspace import ACCEPTANCE
from tools.group_design import handoff
from layout_engine.validation import fingerprint
from layout_engine.accessibility import allowed
from .run import frozen
from .traffic_recheck import ReadOnly

ARCHIVES = [
    ("unit21d", "L"),
    ("unit21e", "M"),
    ("unit21c", "S"),
    ("permissions", "M"),
    ("revision", "L"),
]


def archive(name, size):
    path = (
        ACCEPTANCE
        / ("sites-1222" if name.startswith("unit") else "sites-1223")
        / name
        / (size + ".sqlite3")
    )
    store = ReadOnly(path)
    p = frozen(size)
    if store.read(["project"])["project"][1] != p:
        raise ValueError("frozen task differs")
    evidence = handoff(store)
    f = evidence["floor"]
    plan = f["plan"]
    nodes = {}
    for k, kind in plan["kinds"].items():
        name = plan["names"][k]
        is_wait = "候诊" in name or "取药等候" in name or "候梯" in name
        nodes[k] = dict(
            name=name,
            group=plan["groups"][k],
            transit=kind != "room",
            kind="traffic" if kind != "room" else "waiting" if is_wait else "room",
            hall=kind == "hall",
        )
    doors = [
        d
        | dict(
            kind="interface" if d["kind"] == "entry" else d["kind"],
            roles=d.get("roles", ["patient", "staff"] if allowed(plan, d, "patient") else ["staff"]),
        )
        for d in plan["doors"]
    ]
    data = dict(
        graph=dict(nodes=nodes),
        result=dict(status="verified", plan=plan | dict(parts={k: [k] for k in nodes}, doors=doors)),
        site={},
    )
    offers = {}
    with store.connection() as db:
        for rev, raw in db.execute(
            "select revision,value from artifact_revisions where key='ground_study' order by revision"
        ):
            study = json.loads(raw)
            for tr, rec in zip(study["trials"], study["report"], strict=True):
                key = (study["sources"]["ground_organization"], fingerprint(tr["control"]))
                if bool(tr["errors"]) != bool(rec["errors"]):
                    raise ValueError("report mismatch")
                offers[key] = dict(revision=rev, errors=tr["errors"], candidate=rec["candidate"])
    req = f["intent"]["care"].get("requirements")
    return data, dict(
        input=fingerprint(p),
        delivery=f["delivery"],
        trials=list(offers.values()),
        must=None if req is None else sum(e["level"] == "must" for e in req),
        preferred=None if req is None else sum(e["level"] == "prefer" for e in req),
        relaxed=evidence["check"].get("relations", {}).get("relaxed"),
    )


def measure_network(p, data):
    nodes = data["graph"]["nodes"]
    plan = data["result"]["plan"]
    rooms = p["rooms"]
    if not set(rooms) <= set(nodes):
        raise ValueError("incomplete")
    net = nx.Graph()
    for d in plan["doors"]:
        if d["kind"] != "window" and "patient" in d["roles"]:
            net.add_edge(d["a"], d["b"])
    public = {k for k, v in nodes.items() if v["group"] == "public"}
    t = {k for k, v in nodes.items() if v["transit"]}
    lanes = {k for k in t - public if nodes[k]["kind"] == "traffic" and nodes[k]["group"] != "back"}

    def axis(k):
        a, b, c, d = plan["boxes"][plan["parts"][k][0]]
        return "x" if c - a > d - b else "y" if c - a < d - b else "square"

    # Collapse contiguous fragments of the same transport space. Do not merge
    # across junctions with rooms, a change of direction, lobby or entry.
    alias = {k: k for k in net}
    for a, c in net.copy().edges:
        if a not in public or c not in public or any(nodes[k].get("hall") for k in (a, c)):
            continue
        if axis(a) != axis(c) or min(net.degree(a), net.degree(c)) != 2:
            continue
        src, dst = alias[c], alias[a]
        alias = {k: (dst if v == src else v) for k, v in alias.items()}
    net = nx.relabel_nodes(net, alias)
    net.remove_edges_from(list(nx.selfloop_edges(net)))
    t = {alias.get(k, k) for k in t}
    public = {alias.get(k, k) for k in public}
    local = net.subgraph(t - public)
    public_graph = net.subgraph(public)
    corridors = []
    for group in nx.connected_components(local):
        inner = group & lanes
        if not inner:
            continue

        def near(k):
            return set(net[k]) - group

        interfaces = [v for k in group for v in near(k) if v in public]
        destinations = {v for k in group for v in near(k) if v in rooms}
        if not destinations or not interfaces:
            continue
        service = sorted({rooms[k]["service"] for k in destinations | (group & rooms.keys())})
        corridors.append(
            dict(
                members=sorted(group),
                service=service,
                axes=sorted({axis(k) for k in inner}),
                interfaces=sorted(interfaces),
                bridge=len(set(interfaces)) >= 2,
            )
        )
    depths = {}
    waits = {}
    for k, r in rooms.items():
        if "诊室" in r["name"] and "急诊" not in r["name"]:
            g = net.subgraph(t | {"@main", k})
            if k in g and nx.has_path(g, "@main", k):
                depths[k] = nx.shortest_path_length(g, "@main", k) - 1
            else:
                depths[k] = None
        if "候诊" in r["name"]:
            waits[k] = sorted(
                v
                for v in (net[k] if k in net else [])
                if v in rooms and rooms[v]["service"] == r["service"]
            )
    teams = sorted({rooms[k]["service"] for k in depths})
    direct = {
        s: [
            k
            for k in depths
            if rooms[k]["service"] == s and any(k in targets for targets in waits.values())
        ]
        for s in teams
    }
    return dict(
        rooms=len(rooms),
        doors=len(plan["doors"]),
        public=sorted(public),
        public_edges=sorted(map(sorted, public_graph.edges)),
        sections=corridors,
        axes=dict(Counter(a for r in corridors for a in r["axes"])),
        mixed=sum(len(r["service"]) > 1 for r in corridors),
        crossing=sum(r["bridge"] for r in corridors),
        levels=depths,
        histogram=dict(Counter(str(v) for v in depths.values())),
        waiting=waits,
        consult=direct,
    )


def compare(batch):
    out = {}
    for name, size in ARCHIVES:
        data, record = archive(name, size)
        out[name] = record | measure_network(frozen(size), data)
    d = json.loads((batch / "finalM.json").read_bytes())
    out["offline"] = measure_network(frozen("M"), d)
    return out


if __name__ == "__main__":
    folder = ACCEPTANCE / sys.argv[1]
    rows = compare(folder)
    with (folder / sys.argv[2]).open("x", encoding="utf8") as out:
        json.dump(rows, out, ensure_ascii=False, indent=2)
