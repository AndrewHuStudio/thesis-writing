"""Layout experiment. Explicit relations are executable at reservation and assembly.
The clinical assignment graph and the walkable public graph are independent.
"""

from copy import deepcopy
from math import ceil
import networkx as nx
from .floor_concept import owner, compile_mass
from .traffic import validate_graph
from .validation import fingerprint


def public_network(g):
    net = nx.Graph()
    net.add_nodes_from(k for k, n in g["nodes"].items() if n["group"] == "public")
    for e in g["relations"]:
        if (
            e["level"] == "must"
            and e["type"] in ("door", "open")
            and "patient" in e["roles"]
            and e["a"] in net
            and e["b"] in net
        ):
            net.add_edge(e["a"], e["b"])
    return net


def formulate(source, spec):
    """A design alternative, never an amendment to an existing project/store."""
    d = deepcopy(source)
    g, c = d["graph"], d["concept"]
    if "form" in c or set(spec) - {
        "axes",
        "before",
        "depth",
        "connections",
        "court",
        "bands",
        "plate",
        "passages",
        "spans",
    }:
        raise ValueError("unknown or nested form controls")
    passages = spec.get("passages", {})
    for k, item in passages.items():
        if not k or k.startswith("@") or k in g["nodes"] or k in d["sizes"] or item["short"] <= 0:
            raise ValueError("invalid passage")
        g["nodes"][k] = dict(kind="traffic", name=item["name"], group="public", transit=True)
        width = item["short"]
        d["sizes"][k] = dict(
            area=width**2,
            short=width,
            cap=d["effective"]["gross"][1],
            aspect=20,
            programme_target=width * c["pitch"],
        )
        c["hierarchy"][k] = item["rank"]
        c["clear_span"].append(k)
        c["catchments"]["main"].append(k)
    net = public_network(g)
    for a, b in spec.get("connections", []):
        if a == b or a not in net or b not in net or net.has_edge(a, b):
            raise ValueError("public route endpoints")
        if not all(g["nodes"][k].get("transit") for k in (a, b)):
            raise ValueError("nontransit")
        g["relations"].append(
            dict(
                id="form/" + a + "/" + b,
                a=a,
                b=b,
                type="open",
                width=1.8,
                level="must",
                roles=["patient", "staff"],
                source="layout-study",
                basis="本轮公共联系提案，仅用于离线试验",
            )
        )
        net.add_edge(a, b)
    if any(net.degree(k) < 2 or not any(k in path for path in nx.cycle_basis(net)) for k in passages):
        raise ValueError("unserved public return")
    validate_graph(g)
    if not nx.is_connected(net):
        raise ValueError("public network disconnected")
    pitch = c["pitch"]
    for k, (j, n) in spec.get("axes", {}).items():
        if k not in net or j not in (0, 1) or n <= 0:
            raise ValueError("invalid primary")
        c["orientation"][k] = j
        c["min_length"][k] = round(n * pitch, 1)
    if "court" in spec:
        court = spec["court"]
        ring = court["fronts"]
        if (
            len(ring) != 4
            or len(ring) != len(set(ring))
            or not all(net.has_edge(a, b) for a, b in zip(ring, ring[1:] + ring[:1]))
        ):
            raise ValueError("outdoor reserve needs a continuous perimeter route")
        c["court"] = deepcopy(court)
    graph, _, units = compile_mass(g, d["sizes"], c)
    # Use every pod belonging to a served branch; distinguish controlled work
    # fronts from patient-facing units of the same department.
    fronts = {}
    for e in g["relations"]:
        if e["level"] != "must" or e["type"] not in ("open", "door") or "patient" not in e["roles"]:
            continue
        for u, z in [(e["a"], e["b"]), (e["b"], e["a"])]:
            group = owner(g, z)
            if u in net and group in units:
                fronts.setdefault(u, set()).add(group)
    if any(a not in net or b not in net or j not in (0, 1) for a, b, j in spec.get("before", [])):
        raise ValueError("undefined public axis")
    # Each band constrains the whole group at both scales, not a first room.
    bands = []
    for trunk, services, axis, side in spec.get("bands", []):
        members = [
            u
            for u in sorted(fronts.get(trunk, ()))
            if any(d["sizes"][k].get("service") in services for k in units[u])
        ]
        if not members or axis not in (0, 1) or side not in (-1, 1):
            raise ValueError("band")
        bands.append([trunk, members, axis, side])
    for k, bays in spec.get("spans", {}).items():
        if k not in graph["nodes"] or k in units or bays <= 0:
            raise ValueError("invalid circulation span")
    for k, (axis, limit) in spec.get("depth", {}).items():
        if k not in fronts or axis not in [0, 1] or limit <= 0:
            raise ValueError("invalid service depth")
    for k, axis, limit in spec.get("plate", []):
        if k not in net or axis not in [0, 1] or limit <= 0:
            raise ValueError("invalid wing")
    c["form"] = dict(
        spec=deepcopy(spec),
        units=units,
        bands=bands,
        fronts={k: sorted(v) for k, v in fronts.items()},
        prior=fingerprint(d["preference"]),
    )
    return d


def bounds(c, r):
    """Linear inequalities in dm. Resolve at pod, singleton or assembled scale."""
    form = c["form"]
    spec = form["spec"]
    pitch = 10 * c["pitch"]

    def faces(key, j):
        if key in r:
            return [r[key][j]]
        return [r[k][j] for k in form["units"][key]]

    for a, b, j in spec.get("before", []):
        yield a + " before " + b, r[a][j + 2] - r[b][j]
    for trunk, units, j, side in form["bands"]:
        for u in units:
            a, b = (trunk, u) if side > 0 else (u, trunk)
            for x in faces(a, j + 2):
                for y in faces(b, j):
                    yield "side " + trunk + " " + u, x - y
    # Total depth measured from the actual edge of a served public zone.
    for k, (axis, bays) in spec.get("depth", {}).items():
        for u in form["fronts"][k]:
            for x in faces(u, axis + 2):
                yield "depth " + u, x - r[k][axis + 2] - round(bays * pitch)
            for y in faces(u, axis):
                yield "depth " + u, r[k][axis] - y - round(bays * pitch)
    for a, axis, bays in spec.get("plate", []):
        for k, v in r.items():
            yield "plate " + a, v[axis + 2] - r[a][axis + 2] - round(bays * pitch)
            yield "plate " + a, r[a][axis] - v[axis] - round(bays * pitch)


def constrain(m, r, c):
    from .orthogonal import separate

    # Place staff and service trunks on a structural subspan too, leaving
    # the orientation and the number of longitudinal bays free.
    for key, maximum in spans(c):
        v = r[key]
        separate(m, [v[j + 2] - v[j] <= maximum for j in (0, 1)])
    for _, expr in bounds(c, r):
        m.add(expr <= 0)


def spans(c):
    for key, n in c["form"]["spec"].get("spans", {}).items():
        yield key, round(n * c["pitch"] * 10)


def verify(c, plan, g):
    r = {k: [round(x * 10) for x in v] for k, v in plan["boxes"].items()}
    for key, maximum in spans(c):
        if min(r[key][j + 2] - r[key][j] for j in (0, 1)) > maximum:
            yield "circulation span " + key
    for key, expr in bounds(c, r):
        if expr > 0:
            yield "form " + key
    net = public_network(g)
    real = nx.Graph()
    for e in plan["doors"]:
        if e["kind"] in ("open", "door") and "patient" in e["roles"] and e["a"] in net and e["b"] in net:
            real.add_edge(e["a"], e["b"])
    for a, b in net.edges():
        if not real.has_edge(a, b):
            yield "public connection " + a + " " + b
