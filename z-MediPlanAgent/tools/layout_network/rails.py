"""Two access rails with parallel public branches. All dimensions in survey units."""

from itertools import combinations
from copy import deepcopy
from shapely.affinity import affine_transform
from shapely.geometry import shape, mapping, Point
import networkx as nx
from shapely import box, union_all
from .program import Program, Unsupported, only, cut, snap, main_piece


def infer(p):
    graph = p.graph
    options = []
    for a, b in combinations(sorted(p.hubs), 2):
        shared = set(graph[a]) & set(graph[b]) & p.hubs
        if len(shared) < 2:
            continue
        pins = [sorted(set(graph[k]) & set(p.cores)) for k in (a, b)]
        options.append(
            dict(rails=[a, b], shared=sorted(shared), pins=pins, entries=sum(k in p.anchors for k in (a, b)))
        )
    options.sort(key=lambda t: (-len(t["shared"]), -t["entries"], t["rails"]))
    leaves = set(graph) - p.relays
    groups = [
        dict(
            members=sorted(c),
            feeds=sorted(set().union(*(graph[k] for k in c)) & p.relays),
            area=sum(p.area[k] for k in c),
        )
        for c in nx.connected_components(graph.subgraph(leaves))
    ]
    return dict(options=options, branches=sorted(groups, key=lambda r: r["members"]))


def choice(info):
    if info["options"] and info["options"][0]["entries"] == 2:
        return "parallel feeders"
    return "prior family"


def reframe(data, matrix):
    """Transform only the supplied site, preserving all identifiers including the voids."""
    out = deepcopy(data)
    site = out["site"]

    def convert(geom):
        return geom | mapping(affine_transform(shape(geom), matrix))

    for key in ["shell", "external_voids"]:
        site[key] = convert(site[key])
    for key in ["structure", "courts"]:
        site[key] = [convert(g) for g in site[key]]
    site["cores"] = {k: convert(v) for k, v in site["cores"].items()}
    for row in site["anchors"]:
        for key in ("observed", "wall"):
            row[key] = list(affine_transform(Point(row[key]), matrix).coords[0])
    return out


def orient(data):
    """Principal courtyard row and two access anchors determine the signs, not image north."""
    p = Program(data)
    info = infer(p)
    if choice(info) != "parallel feeders" or len(data["site"]["courts"]) < 2:
        return data, None
    street, back = p.sort(info["options"][0]["rails"])
    centers = [shape(g).centroid for g in data["site"]["courts"]]
    axes = [[c.x for c in centers], [c.y for c in centers]]
    axis = max(range(2), key=lambda i: max(axes[i]) - min(axes[i]))
    a = 1 if p.anchors[back][axis] < sum(axes[axis]) / len(centers) else -1
    b = 1 if p.anchors[street][1 - axis] > p.anchors[back][1 - axis] else -1
    if axis == 0 and a == b == 1:
        return data, None
    m = [0, a, b, 0, 0, 0] if axis else [a, 0, 0, b, 0, 0]
    return reframe(data, m), [m[0], m[2], m[1], m[3], 0, 0]


def subset(p, keys, capacity, weights=None):
    # Integer area subset with a stable rank for ties. No room outlines are built here.
    costs = weights or p.A
    states = {0: ()}
    for k in p.seq(keys):
        for a, v in list(states.items()):
            b = a + int(costs[k])
            if b <= capacity and b not in states:
                states[b] = v + (k,)
    return set(states[max(states)])


class Network(Program):
    def __init__(self, data, job):
        super().__init__(data)
        self.job = job
        self.A = self.area
        self.K = set(self.cores)
        self.G = self.graph
        self.H = self.hubs
        self.d = 1220 / self.mm
        self.info = infer(self)
        self.packs = {}
        for b in self.info["branches"]:
            for k in b["members"]:
                self.packs[k] = set(b["members"])

    def seq(self, keys):
        seq = self.sort(keys)
        if self.job["order"] == "alternate":
            seq = seq[::2] + seq[1::2][::-1]
        if self.job["order"] == "balanced":
            seq = seq[::2] + seq[1::2]
        return seq[::-1] if self.job["reverse"] else seq

    def near(self, k, scope=None):
        return set(self.G[k]) & (self.H if scope is None else scope)

    def leaves(self, k):
        return set(self.G[k]) - self.relays

    def cost(self, keys):
        return sum(self.A[k] for k in keys)

    def weight(self, k):
        return self.cost(self.packs.get(k, {k}))

    def bounds(self, k):
        return self.cells[k].bounds

    def put(self, k, g):
        super().put(k, g)
        self.log.append(dict(id=k, area=self.cells[k].area))

    def rect(self, k, x, y, u, v):
        if min(u - x, v - y) <= 0:
            raise Unsupported("nonpositive span " + k)
        self.put(k, box(x, y, u, v))

    def strip(self, seq, start, front, back, vertical=False):
        for k in seq:
            end = start + self.A[k] / abs(front - back)
            v, w = sorted([front, back])
            self.rect(k, v, start, w, end) if vertical else self.rect(k, start, v, end, w)
            start = end
        return start

    def pendant(self, k, shape, axis, reverse=False):
        shape = snap(shape)
        child = self.packs.get(k, {k}) - {k}
        if child:
            j = only(child, "pendant")
            tip = cut(shape, axis, self.A[j], reverse)
            self.put(j, tip)
            shape = main_piece(snap(shape - tip))
        self.put(k, shape)

    def chain(self, keys, left, right, top, bottom, reverse=False):
        at = left
        for k in self.seq(keys):
            end = at + self.weight(k) / (bottom - top)
            self.pendant(k, box(at, top, end, bottom), 1, reverse)
            at = end
        return at

    def axes(self):
        best = self.info["options"][0]
        self.street, self.rear = self.sort(best["rails"])
        self.feeds = set(best["shared"])
        self.front_cores = self.near(self.street, self.K)
        self.back_cores = self.near(self.rear, self.K)
        self.public = set(k for k in self.H if k in self.anchors) - {self.street, self.rear}
        self.links = only(
            (k for k in self.public if self.near(k) & self.public and self.street in self.near(k)), "transfer"
        )
        self.outer = only(self.public & self.near(self.links), "terminal")
        self.foyer = only(self.public - {self.links, self.outer}, "main lobby")
        self.support = only(self.near(self.street) - self.feeds - self.public, "support branch")
        self.lift = only(self.front_cores & self.near(self.links, self.K), "shared lift")
        self.landing = only(self.near(self.foyer, self.K), "lobby core")
        self.foot = only(self.near(self.outer, self.K), "terminal core")
        self.log.append(
            dict(
                role="rails",
                pair=best,
                transfer=self.links,
                outer=self.outer,
                lobby=self.foyer,
                support=self.support,
            )
        )
        ordered = sorted(self.fixed, key=lambda g: g.centroid.x)
        if len(ordered) + 1 != len(self.feeds):
            raise Unsupported("court intervals do not match feeder count")
        self.voids = ordered
        self.left = self.anchors[self.rear][0]
        self.right = self.shell.bounds[2]
        self.base = self.bounds(self.lift)[1]
        self.edge = self.bounds(self.foot)[1]
        self.feed_bottom = self.bounds(self.landing)[1]
        self.curb = min(
            y for x, y in self.shell.exterior.coords if x == self.right and y > self.anchors[self.street][1]
        )

    def spare(self):
        return snap(self.free - union_all(list(self.cells.values())))
