"""Pure graph decomposition. A wing is identified by its interface, never a name, ID or room ordinal."""

from hashlib import sha256
from itertools import pairwise
import networkx as nx
from shapely import box, union_all, set_precision, get_parts
from shapely.geometry import shape


class Unsupported(ValueError):
    pass


def only(seq, role):
    values = list(seq)
    if len(values) != 1:
        raise Unsupported(f"{role} requires a unique interface, found {len(values)}")
    return values[0]


def pieces(g):
    return [p for p in get_parts(g) if p.geom_type == "Polygon" and p.area > 1e-4]


def main_piece(g):
    return max(pieces(g), key=lambda t: t.area)


def snap(g):
    return set_precision(g, 0.00001)


def cut(surface, axis, target, reverse=False, connected=False):
    """Slice to an actual area across a non-rectangular mask, with optional island exclusion."""
    if target <= 0 or surface.area + 1e-5 < target:
        raise Unsupported(f"continuous capacity {surface.area:.2f} < {target:.2f}")
    lo, hi = surface.bounds[axis], surface.bounds[axis + 2]
    for _ in range(35):
        mid = (lo + hi) / 2
        bounds = list(surface.bounds)
        bounds[axis if reverse else axis + 2] = mid
        part = surface & box(*bounds)
        if connected and pieces(part):
            part = main_piece(part)
        if (part.area < target) != reverse:
            lo = mid
        else:
            hi = mid
    return snap(part)


class Program:
    def __init__(self, records):
        self.data = records
        site = records["site"]
        self.mm = site["mm_px"]
        self.shell = shape(site["shell"])
        self.cores = {k: snap(shape(g)) for k, g in site["cores"].items()}
        self.fixed = list(map(shape, site["structure"] + site["courts"]))
        self.free = snap(self.shell - union_all([*self.cores.values(), *self.fixed]))
        self.spaces = {s["id"]: s for s in records["brief"]["instances"]}
        self.area = {k: s["area_px2"] for k, s in self.spaces.items()}
        self.entries = {a["id"]: a for a in site["anchors"]}
        self.anchors = {a["target"]: a["wall"] for a in self.entries.values()}
        if len(self.entries) != len(site["anchors"]):
            raise Unsupported("Duplicate exterior entrance ID")
        self.edges = records["topology"]["relations"]
        self.graph = nx.Graph()
        self.graph.add_nodes_from(self.area)
        for r in self.edges:
            if r["type"] == "access":
                self.graph.add_edge(r["source"], r["target"], count=len(r["evidence"]))
        self.hubs = {k for k, s in self.spaces.items() if s["level"] == "open_space"}
        self.relays = self.hubs | set(self.cores)
        self.cells = dict(self.cores)
        self.log = []

    def sort(self, keys):
        return sorted(
            keys, key=lambda k: (-self.area[k], self.spaces[k]["type"], sha256(k.encode()).hexdigest())
        )

    def put(self, k, g):
        if k in self.cells:
            raise Unsupported("duplicate placement " + k)
        g = snap(g)
        if not g.is_valid or g.geom_type != "Polygon" or g.is_empty:
            raise Unsupported("non-contiguous placement " + k)
        if abs(g.area / self.area[k] - 1) > 0.01:
            raise Unsupported(f"area deviation {k} {g.area/self.area[k]-1:.3%}")
        self.cells[k] = g

    def local(self, hub):
        """Connected components on deleting every hub and all fixed cores."""
        normal = self.graph.subgraph(set(self.graph) - self.relays)
        linked = set(self.graph[hub])
        return [self.sort(c) for c in nx.connected_components(normal) if linked & c]

    def adjacent(self, hub, domain):
        return self.sort(set(self.graph[hub]) & set(domain))

    def root(self, hub, group):
        return only(self.adjacent(hub, group), "root of pendant component")

    def classify(self):
        # Derive supported leaf fans, transfer spines, gateways and shared halls from degree.
        halls = self.sort(k for k in self.hubs if self.spaces[k]["type"] == "hall")
        centre = max(halls, key=lambda k: self.area[k] * len(self.graph[k]))
        spines = self.sort(self.hubs - set(halls))
        carriers = {}
        for k in self.hubs:
            carriers[k] = [j for j in self.adjacent(k, self.anchors) if self.spaces[j]["type"] == "entrance"]
            if k in self.anchors:
                carriers[k].append(k)
        fans = [
            k
            for k in halls
            if len(self.adjacent(k, self.hubs)) == 1
            and not carriers[k]
            and len(self.local(k)) >= 2
            and not self.adjacent(k, self.cores)
        ]
        collectors = self.sort({only(self.adjacent(k, self.hubs), "fan parent") for k in fans})
        wings = [k for k in spines if carriers[k]]
        transfers = self.sort(set(spines) - set(wings))
        gates = [k for k in halls if k != centre and k not in collectors and carriers[k]]
        bridges = self.sort(set(halls) - {centre} - set(fans) - set(collectors) - set(gates))
        self.roles = dict(
            centre=centre,
            spines=wings,
            collectors=collectors,
            fans=fans,
            gates=gates,
            transfers=transfers,
            bridges=bridges,
            entrance_peers=carriers,
        )
        return self.roles

    def cap(self, hub):
        gate = only(self.roles["entrance_peers"][hub], "outer gate")
        u, v = self.anchors[gate]
        edge = [
            (min(x, a), max(x, a), y)
            for (x, y), (a, b) in pairwise(self.shell.exterior.coords)
            if y == b == v and min(x, a) < u < max(x, a)
        ]
        return only(edge, "horizontal projecting edge")
