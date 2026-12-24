"""Paired boundary tests on immutable rooms, no calls to the agent runtime."""

import json
import sys
from core.workspace import ACCEPTANCE
from layout_engine.orthogonal import embed
from .run import frozen
from .traffic_cases import PUBLIC, STAFF, node, graph


def clinical(key):
    p = frozen("M")
    rooms = {k: r for k, r in p["rooms"].items() if r["service"] == key}
    nodes = {k: node(r["name"], key) for k, r in rooms.items()}
    wait = key + "01"
    nodes[wait].update(kind="waiting", transit=True)
    edges = [("interface", wait, "@public", PUBLIC, dict(face="W"))]
    if key == "B":
        nodes[wait]["distribution"] = True
        for i in range(2, 8):
            k = f"B0{i}"
            edges.extend([("door", wait, k, PUBLIC), ("serves", wait, k, ["patient"])])
        edges.extend([("door", "B08", "B07", STAFF), ("door", "B08", "B02", STAFF)])
    elif key == "G":
        nodes["work"] = node("医护通道", key, "traffic")
        rooms["work"] = dict(area=25, cap=60, short=2.4, aspect=8)
        edges.append(("interface", "work", "@staff", STAFF))
        for k in ["G02", "G04", "G06", "G07", "G08"]:
            edges.extend([("door", wait, k, PUBLIC), ("serves", wait, k, ["patient"])])
        for k in ["G03", "G05", "G09"]:
            edges.append(("door", "work", k, STAFF))
        edges.extend([("door", "G02", "G03", STAFF), ("door", "G04", "G05", STAFF)])
    else:
        edges.extend(
            [
                ("window", wait, "J02", ["patient"]),
                ("serves", wait, "J02", ["patient"]),
                ("door", wait, "J05", PUBLIC),
                ("door", "J02", "J03", STAFF),
                ("door", "J03", "J04", ["staff", "logistics"]),
                ("interface", "J04", "@staff", ["staff", "logistics"]),
            ]
        )
    return graph(key, nodes, edges, "research", "冻结M单元离线意图，开口和权限由研究者指定"), rooms


def trial(key, condition, other):
    g, r = clinical(key)
    site = dict(
        size=[32, 26], ports={"@public": {"W": [1, 25]}}, columns=[[8, 8], [16, 8], [8, 16], [16, 16]]
    )
    if condition == "narrow":
        site.update(
            size=[40, 16], columns=[[8, 8], [16, 8], [24, 8]], ports={"@public": {"W": [1, 15]}}
        )
    if condition == "court":
        site["holes"] = {"void": [12, 10, 18, 16]}
        g["nodes"]["void"] = node("院落", "open", "court")
        g["relations"].append(
            dict(
                id=key + "-court",
                type="court",
                a=key + "02",
                b="void",
                roles=[],
                level="must",
                source="research",
                basis="试验要求临院",
            )
        )
    target = dict(B="B05", G="G08", J="J05")[key]
    g["relations"].append(
        dict(
            id=key + "-edge",
            type="exterior",
            a=target,
            b="@outside",
            roles=[],
            face="S" if other else "N",
            level="must",
            source="research",
            basis="改变同一房间临边",
        )
    )
    return g, r, site


def run(folder, budget):
    folder.mkdir(exist_ok=False)
    for key in "BGJ":
        for condition in ("outer", "court", "narrow"):
            for other in [False, True]:
                g, r, s = trial(key, condition, other)
                result = embed(g, r, s, budget=budget, attempts=9)
                name = f"{key}-{condition}-{int(other)}"
                (folder / (name + ".json")).write_text(
                    json.dumps(
                        dict(graph=g, rooms=r, site=s, result=result), ensure_ascii=False, indent=1
                    ),
                    encoding="utf8",
                )
                print(
                    name,
                    result["status"],
                    round(result.get("seconds", 0), 2),
                    [row["check"]["errors"][:2] for row in result.get("history", [])],
                    flush=True,
                )


if __name__ == "__main__":
    run(ACCEPTANCE / sys.argv[1] / sys.argv[2], float(sys.argv[3]))
