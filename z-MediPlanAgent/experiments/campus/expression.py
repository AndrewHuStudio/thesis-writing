"""Locked five-unit expression trial. Only scalar size evidence enters the solver."""

from math import ceil, sqrt
import json
import sys
import networkx as nx
from shapely import Polygon
from core.workspace import ACCEPTANCE
from layout_engine.orthogonal import embed
from .traffic_cases import READINGS, sample
from .traffic_samples import assets, source


def inputs(sid):
    g = sample(sid)
    if sid == "28":
        for e in g["relations"]:
            if e["id"] in {"28-01", "28-06", "28-07", "28-08", "28-09"}:
                e["roles"] = e["roles"] + ["escort"]
                e["role_basis"] = "护送经前侧控制室仅作角色试验，原图未确认门禁"
    if sid == "107":
        g["relations"].append(
            dict(
                id="107-side",
                a="S088",
                b="@staff",
                type="interface",
                roles=["staff"],
                level="must",
                source="research",
                basis="302西南侧门，另一侧归属未确认",
            )
        )
    data = json.loads(source(assets()[sid], "annotation").read_bytes())
    spaces = {r["id"]: r for r in data["spaces"] if r["id"] in g["nodes"]}
    if sid == "70":
        areas = {k: Polygon(r["polygon_px"]).area * (32 / 966) ** 2 for k, r in spaces.items()}
    else:
        unit = min(r["area_ratio"] for r in spaces.values())
        areas = {k: 4.5 * r["area_ratio"] / unit for k, r in spaces.items()}
    rooms = {
        k: dict(area=a * 0.92, cap=a * 1.08, short=1.8, aspect=8 if g["nodes"][k]["transit"] else 3)
        for k, a in areas.items()
    }
    width = ceil(sqrt(sum(areas.values())) * 1.65)
    return dict(graph=g, rooms=rooms, site=dict(size=[width, width]), targets=areas, metric=sid == "70")


def audit(data):
    row = data["result"]
    if row["status"] != "verified":
        return {"status": row["status"]}
    g = data["graph"]
    p = row["plan"]
    expected = {
        (e["a"], e["b"], e["type"], tuple(sorted(e["roles"])))
        for e in g["relations"]
        if e["type"] in {"door", "open", "interface", "window"}
    }
    built = {(d["a"], d["b"], d["kind"], tuple(sorted(d["roles"]))) for d in p["doors"]}
    assert built == expected and len(built) == len(p["doors"])
    assert set(p["boxes"]) == set(g["nodes"])
    assert set(row["check"]["verified"]) == {e["id"] for e in g["relations"]}
    routes = {}
    for role, origin, targets in {
        "69": [("patient", "@public", ["S022", "S023", "S024"])],
        "107": [
            ("staff", "@staff", ["S089", "S090", "S091", "S092", "S093"]),
            ("patient", "@public", ["S093"]),
        ],
        "28": [("staff", "@staff", ["S049", "S050", "S051"]), ("escort", "@public", ["S049", "S051"])],
        "44": [("patient", "@public", ["S031"]), ("staff", "@staff", ["S018", "S019", "S020", "S034"])],
        "70": [
            ("patient", "@public", ["S019", "S020", "S023", "S024", "S025", "S026"]),
            ("staff", "@public", ["S027"]),
        ],
    }[g["id"]]:
        net = nx.Graph()
        net.add_edges_from(
            (d["a"], d["b"]) for d in p["doors"] if role in d["roles"] and d["kind"] != "window"
        )
        routes[role] = {k: nx.shortest_path(net, origin, k) for k in targets}
        if role == "patient":
            for k in {"44": ["S021"], "107": ["S088"], "70": ["S027"]}.get(g["id"], []):
                assert k not in nx.node_connected_component(net, origin)
    return dict(
        status="verified",
        routes=routes,
        openings=len(built),
        nodes=len(p["boxes"]),
        max_relative_error=max(
            abs(a / data["targets"][k] - 1) for k, a in row["check"]["areas"].items()
        ),
    )


def run(folder, budget):
    folder.mkdir(exist_ok=False)
    for sid in READINGS:
        d = inputs(sid)
        d["result"] = embed(d["graph"], d["rooms"], d["site"], budget=budget, attempts=10)
        d["audit"] = audit(d)
        (folder / (sid + ".json")).write_text(
            json.dumps(d, ensure_ascii=False, indent=1), encoding="utf8"
        )
        print(
            sid,
            d["audit"]["status"],
            d["result"].get("seconds"),
            len(d["result"].get("history", [])),
            flush=True,
        )


if __name__ == "__main__":
    run(ACCEPTANCE / sys.argv[1] / sys.argv[2], float(sys.argv[3]))
