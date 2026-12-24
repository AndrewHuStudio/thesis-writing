"""Traffic intent contract. An opening, its users and a service obligation are distinct."""

VERSION = "traffic/1"
OPENINGS = {"door", "open", "window", "interface"}
TYPES = OPENINGS | {
    "serves",
    "near",
    "wall",
    "no_wall",
    "no_door",
    "exterior",
    "court",
    "reachable",
    "different_group",
    "different_path",
}
ROLES = {"staff", "patient", "waste", "logistics", "escort"}


def validate_graph(graph):
    nodes = graph["nodes"]
    if graph["version"] != VERSION or not nodes:
        raise ValueError("missing nodes or unsupported traffic schema")
    for k, v in nodes.items():
        if not k or k.startswith("@") or not v["group"] or not v["name"]:
            raise ValueError(f"invalid node {k}")
        if v["kind"] not in {"room", "traffic", "waiting", "court"}:
            raise ValueError(f"invalid node kind {k}")
        if v["kind"] == "court" and v.get("transit") and not v.get("accessible"):
            raise ValueError(f"closed court {k}")
    seen = set()
    for e in graph["relations"]:
        key, typ = e["id"], e["type"]
        if key in seen:
            raise ValueError(f"duplicate relation {key}")
        seen.add(key)
        if (
            not key
            or typ not in TYPES
            or e["level"] not in {"must", "prefer"}
            or not e["source"]
            or not e["basis"]
        ):
            raise ValueError(f"invalid relation {key}")
        a, b = e["a"], e["b"]
        if (
            a not in nodes
            or a == b
            or (typ in {"exterior", "interface"} and not b.startswith("@"))
            or (typ not in {"exterior", "interface"} and b not in nodes)
        ):
            raise ValueError(f"{key} missing endpoint {a} {b}")
        if typ in OPENINGS | {"serves", "reachable", "different_path"}:
            if not e["roles"] or not set(e["roles"]) <= ROLES:
                raise ValueError(f"{key} missing roles")
            if any(
                nodes[k]["kind"] == "court" and not nodes[k].get("accessible")
                for k in (a, b)
                if k in nodes
            ):
                raise ValueError(f"{key} closed court")
        if e.get("face") not in {None, "W", "S", "E", "N"}:
            raise ValueError(f"{key} invalid face")
        if typ == "near" and e.get("limit", 0) <= 0:
            raise ValueError(f"{key} missing proximity")
    for e in graph["relations"]:
        if e["level"] != "must" or e["type"] not in {"no_wall", "no_door"}:
            continue
        for r in graph["relations"]:
            if r["level"] != "must" or {e["a"], e["b"]} != {r["a"], r["b"]}:
                continue
            conflict = {"open", "door"} if e["type"] == "no_door" else OPENINGS | {"wall"}
            if r["type"] in conflict:
                raise ValueError(f'{e["id"]} contradicts {r["id"]} {r["a"]} {r["b"]}')
    return graph
