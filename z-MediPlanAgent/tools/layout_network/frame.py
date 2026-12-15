"""Graph-derived rail interfaces, shared across arm orders. No input room geometry."""

from math import sqrt
from itertools import pairwise
import networkx as nx
from shapely import box, Point, LineString, union_all
from ortools.sat.python import cp_model

from .program import Program, only, Unsupported


def directions(p):
    rows = []
    for k, pt in p.anchors.items():
        seg = min(pairwise(p.shell.exterior.coords), key=lambda e: LineString(e).distance(Point(pt)))
        (x, y), (u, v) = seg
        rows.append(
            dict(
                key=k,
                edge=seg,
                axis=0 if x != u else 1,
                outward=[int(v > y) - int(v < y), int(x > u) - int(x < u)],
            )
        )
    return rows


def infer(p):
    # Core pairs sharing two transit neighbours bound a cross-connection.
    H, K = p.hubs, set(p.cores)
    graph = p.graph
    faces = directions(p)
    shared = {}
    for k in K:
        taps = tuple(sorted(H & set(graph[k])))
        if len(taps) > 1:
            shared.setdefault(taps, []).append(k)
    bundles = []
    for hubs, cores in sorted(shared.items()):
        if len(cores) < 2:
            continue
        geom = union_all([p.cores[k] for k in cores])
        x, y, u, v = geom.bounds
        bundles.append(
            dict(hubs=hubs, cores=sorted(cores), bounds=geom.bounds, alignment="x" if u - x >= v - y else "y")
        )
    components = []
    for group in sorted((sorted(c) for c in nx.connected_components(graph.subgraph(set(p.area) - H - K)))):
        near = set(graph.neighbors(group[0]))
        for k in group[1:]:
            near.update(graph[k])
        components.append(
            dict(
                group=group,
                feeds=sorted(H & near),
                pins=sorted((K & near) | (set(group) & set(p.anchors))),
                area=sum(p.area[k] for k in group),
            )
        )
    return dict(
        faces=faces,
        paired=bundles,
        branches=components,
        articulation=sorted(nx.articulation_points(graph)),
        interfaces=len(H),
    )


class Frame(Program):
    def __init__(self, data, job):
        super().__init__(data)
        self.job = job
        self.K = set(self.cores)
        self.H = self.hubs
        self.G = self.graph
        self.A = self.area
        self.pins = set(self.anchors)
        self.bands = infer(self)
        self.services = nx.Graph([(r["source"], r["target"]) for r in self.edges if r["type"] == "service"])
        self.free_nodes = set(self.area) - self.relays
        self.step = 1300 / self.mm

    def adj(self, k, members=None):
        return set(self.G[k]) & (self.H if members is None else set(members))

    def leaf(self, k):
        return self.adj(k, self.free_nodes)

    def ends(self, k):
        return self.adj(k, self.K)

    def reach(self, k):
        return set().union(*map(set, self.local(k)))

    def common(self, *nodes):
        return only(set.intersection(*(self.adj(k) for k in nodes)), "shared transit")

    def ab(self, k):
        return self.cells[k].bounds

    def total(self, keys):
        return sum(self.A[k] for k in keys)

    def rect(self, k, x, y, r, b):
        if r <= x or b <= y:
            raise Unsupported(f"negative span for {k}")
        self.put(k, box(x, y, r, b))

    def order(self, keys):
        seq = self.sort(keys)
        if self.job["order"] == "alternate":
            seq = seq[::2] + seq[1::2][::-1]
        if self.job["reverse"]:
            seq.reverse()
        return seq

    def strip(self, keys, face, back, pos, axis=0):
        for k in keys:
            end = pos + self.A[k] / abs(back - face)
            if axis:
                self.rect(k, min(face, back), pos, max(face, back), end)
            else:
                self.rect(k, pos, min(face, back), end, max(face, back))
            pos = end
        return pos

    def bank(self, keys, lo, hi, face, sign, axis=0, compact=False):
        if not keys:
            return
        required = self.total(keys) / (hi - lo)
        depth = required
        if compact:
            depth = max(required, sqrt(self.total(keys) / len(keys)) * self.job["shape"])
        self.strip(self.order(keys), face, face + sign * depth, lo, axis)

    def select(self, keys, capacity, lower=0):
        """Allocate an intact subset to a face. No exploratory room or building placements."""
        model = cp_model.CpModel()
        order = self.order(keys)
        v = [model.new_bool_var(str(i)) for i in range(len(order))]
        load = sum(int(self.A[k]) * x for k, x in zip(order, v))
        model.add(load <= int(capacity))
        model.add(load >= int(lower))
        model.maximize(load)
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 2029
        solver.parameters.max_deterministic_time = 0.5
        status = solver.solve(model)
        if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
            raise Unsupported(f"no whole branch allocation {capacity=}")
        take = {k for k, x in zip(order, v) if solver.value(x)}
        self.log.append(
            dict(
                role="frontage allocation",
                pool=order,
                load=self.total(take),
                capacity=capacity,
                take=sorted(take),
                status=solver.status_name(status),
            )
        )
        return take

    def roles(self):
        # The supported family has a pair of lift banks and a second pair around a void.
        pairs = self.bands["paired"]
        if len(pairs) != 2:
            raise Unsupported("requires two separate paired transit interfaces")
        head, tail = sorted(pairs, key=lambda a: a["bounds"][1])
        self.head, self.tail = head, tail
        self.lobby = only((k for k in head["hubs"] if self.leaf(k) & self.pins), "entry hall")
        self.cross = only(set(head["hubs"]) - {self.lobby}, "lift crossbar")
        self.bridge = max(tail["hubs"], key=lambda k: len(self.G[k]))
        self.rest = only(set(tail["hubs"]) - {self.bridge}, "rest hall")
        self.deck = only(self.adj(self.rest) - {self.bridge}, "distributor")
        self.trunks = {}
        for side in self.adj(self.bridge) - {self.rest}:
            for lower in self.adj(side) & self.adj(self.deck):
                top = self.common(side, self.cross)
                self.trunks[side] = (top, lower)
        if len(self.trunks) != 2:
            raise Unsupported("missing bilateral trunk interfaces")
        self.west, self.east = sorted(
            self.trunks,
            key=lambda k: min(
                self.cores[j].centroid.x
                for j in self.ends(self.trunks[k][0])
                | self.ends(self.trunks[k][1])
                | set().union(*(self.ends(n) for n in self.adj(k)))
            ),
        )
        # Match the flank where the trunk has a direct approach to a fixed outer core.
        if not self.ends(self.trunks[self.west][0]):
            raise Unsupported("unsupported reflected trunk assembly")
        self.log.append(
            dict(
                role="paired trunks",
                head=head,
                tail=tail,
                deck=self.deck,
                trunks=self.trunks,
                west=self.west,
                east=self.east,
            )
        )

    def divide(self, keys, front, back, depth, max_rear):
        """Score cross-sections alone. Never build a floor to test a subset."""
        if len(keys) > 12:
            return self.select(keys, front * depth)
        seq = self.order(keys)
        opts = []
        for bits in range(1, 2 ** len(seq) - 1):
            chosen = {k for i, k in enumerate(seq) if bits >> i & 1}
            a, b = self.total(chosen) / front, self.total(keys - chosen) / back
            if a > depth or b > max_rear:
                continue
            cost, chairs = [], 0
            for k in seq:
                d = a if k in chosen else b
                w = self.A[k] / d
                cost.append(max(w / d, d / w))
                if self.spaces[k]["type"] == "consultation":
                    chairs += w * self.mm >= 3350 and d * self.mm >= 4200
            opts.append(((-chairs, max(cost), sum(cost), bits), chosen))
        if not opts:
            raise Unsupported("no two-sided allocation")
        rank, chosen = min(opts)
        self.log.append(
            dict(
                role="dimension split", analysed=len(opts), take=sorted(chosen), fits=-rank[0], worst=rank[1]
            )
        )
        return chosen
