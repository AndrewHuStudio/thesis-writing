"""Infer parallel room banks from repeated two-sided access, independently of names."""

from itertools import combinations
from shapely import box, union_all
from .rails import Network, only, snap, main_piece, Unsupported, cut


def banks(p, minimum=3):
    shared = {}
    for a, b in combinations(sorted(p.H), 2):
        common = p.leaves(a) & p.leaves(b)
        if len(common) >= minimum:
            shared.setdefault(a, []).append(b)
            shared.setdefault(b, []).append(a)
    result = []
    for mid, ends in shared.items():
        if len(ends) != 2:
            continue
        caps = set.union(*(p.near(j) & p.near(mid) for j in ends))
        if len(caps) != 2:
            continue
        rails = set(ends) | {mid}
        keys = caps | rails
        members = keys | set.union(*(p.leaves(k) for k in keys))
        result.append(
            dict(
                mid=mid,
                ends=ends,
                caps=sorted(caps),
                area=p.cost(members),
                gates=sorted(rails & set(p.anchors)),
                members=sorted(members),
                pins=sorted(set.union(*(p.near(k, p.K) for k in keys))),
            )
        )
    return sorted(result, key=lambda r: r["mid"])


class Campus(Network):
    def finish_boundary(self):
        """Reproject rounded split vertices only. A larger overrun is a genuine rejection."""
        from shapely import Polygon, Point

        def correct(xy):
            point = Point(xy)
            delta = point.distance(self.shell)
            if not 0 < delta < 0.00001:
                return xy
            edge = self.shell.exterior
            foot = edge.interpolate(edge.project(point))
            # The split is vertical. Preserve its abscissa on both sides of the shared face.
            dy = foot.y - point.y
            if abs(dy) < delta / 2:
                return xy
            return point.x, point.y + delta**2 / dy * 1.001

        for k, g in list(self.cells.items()):
            if k not in self.K and not self.shell.covers(g):
                revised = Polygon([correct(pt) for pt in g.exterior.coords], g.interiors)
                if revised.is_valid and revised.hausdorff_distance(g) < 0.00002:
                    self.cells[k] = revised
                    self.log.append(dict(type="facade projection", id=k, delta_px2=(g ^ revised).area))

    def one(self, keys):
        return only(sorted(keys), "ambiguous graph role " + str(sorted(keys)))

    def spare(self):
        return snap(self.free - union_all(list(self.cells.values())))

    def choose(self):
        groups = banks(self)
        self.info["banks"] = groups
        # Full depth banks have an exit or an adjacent lift. A short bank can terminate early.
        eligible = len(groups) >= 2 and any(b["gates"] for b in groups) and len(self.fixed) > 1
        if not eligible:
            raise Unsupported("no anchored bank")
        self.gated = self.one_row(groups, lambda b: b["gates"])
        self.inner = self.one_row(groups, lambda b: not b["gates"] and b["pins"])
        self.short = self.one_row(groups, lambda b: not b["pins"] and not b["gates"])
        self.hall = max(self.H, key=self.A.get)
        self.trunk = self.one(self.near(self.hall) & set.union(*(self.near(k) for k in self.gated["caps"])))
        self.crown = self.one(self.near(self.hall) & self.near(self.trunk) - set(self.inner["caps"]))
        self.wall = self.shell.bounds[2]
        self.west = self.shell.bounds[0]
        self.base = self.shell.bounds[3]
        self.log.append(dict(type="junctions", hall=self.hall, trunk=self.trunk, crown=self.crown))

    @staticmethod
    def one_row(groups, predicate):
        rows = [r for r in groups if predicate(r)]
        if len(rows) != 1:
            raise Unsupported("no unique bank assignment")
        return rows[0]

    def layer(self, group, x, u, bottom, outer, extra=(), trim=0):
        """Place three parallel rails and two banks. Return the origin for the transverse cap."""
        mid = group["mid"]
        inner = self.one(set(group["ends"]) - {outer})
        shared = self.leaves(mid)
        left = self.leaves(inner)
        right = self.leaves(outer)
        loose = shared - left - right
        for k in self.sort(loose | set(extra)):
            (left if self.cost(left) < self.cost(right) else right).add(k)
        members = {mid, inner, outer} | left | right
        endcap = self.one(k for k in group["caps"] if inner not in self.G[k]) if trim else None
        h = (self.cost(members) + (self.A[endcap] if trim else 0)) / (u - x)
        y = bottom - h
        # The short end covers only the two connected rails. Solve its depth by area.
        start = y
        if trim:
            edge = x + (self.A[inner] + self.cost(left)) / h
            start = y + self.A[endcap] / (u - edge)
            self.rect(endcap, edge, y, u, start)
        at = x
        first = self.seq(left)
        if trim:
            first.sort(key=lambda k: self.A[k] * h / self.cost(left) - (start - y) < self.d)
        for seq, top in [
            ([inner], y),
            (first, y),
            ([mid], start),
            (self.seq(right), start),
            ([outer], start),
        ]:
            edge = at + self.cost(seq) / (bottom - top)
            self.strip(seq, top, at, edge, True)
            at = edge
        self.log.append(
            dict(type="bank", axis=[inner, mid, outer], span=[x, y, u, bottom], loose=sorted(loose))
        )
        return y

    def parallel(self):
        b = self.gated
        tail = self.one(k for k in b["caps"] if self.near(k, self.K))
        front = self.one(set(b["caps"]) - {tail})
        lower = self.bounds(self.one(self.near(tail, self.K)))
        upper = self.bounds(self.one(self.inner["pins"]))
        x, u = lower[2], self.wall
        garden = max((v for v in self.fixed if v.bounds[2] <= x), key=lambda v: v.bounds[3])
        y = garden.bounds[3]
        pad = box(upper[0], y, x, lower[1])
        attached = self.leaves(tail)
        aux = {k for k in self.G if not self.G[k] and self.spaces[k]["type"] != "building_services"}
        # Reserve contact to the neighbouring rail and to the fixed core along the lower return.
        depth = (self.A[tail] + self.cost(attached) - pad.area) / (u - x)
        bottom = lower[3] - depth
        k = max(attached, key=self.A.get)
        attached.remove(k)
        self.rect(k, upper[0], y, x, y + self.A[k] / (x - upper[0]))
        pad = pad - self.cells[k]
        shelf = self.cost(attached) / (u - x)
        self.strip(self.seq(attached), x, lower[3] - shelf, lower[3])
        self.put(tail, union_all([pad, box(x, bottom, u, lower[3] - shelf)]))
        start = self.layer(b, x, u, bottom, self.one(b["gates"]), aux)
        block = main_piece(self.spare() & box(x, self.shell.bounds[1], u, start))
        self.put(front, cut(block, 1, self.A[front], True))
        self.edge_start = self.bounds(front)[1]
        b = self.short
        foot = self.one(set(b["caps"]) & self.near(self.trunk))
        outer = self.one(k for k in b["ends"] if self.near(k) <= set(b["caps"]))
        pin = self.one(self.near(self.hall, self.K))
        end = self.bounds(pin)[1] - 0.65 * self.d
        attached = self.leaves(foot)
        start = end - (self.cost(attached) + self.A[foot]) / (u - x)
        width = u - x - 1.8 * self.d
        depth = self.cost(attached) / width
        self.strip(self.seq(attached), u - width, end - depth, end)
        self.put(foot, box(x, start, u, end) - box(u - width, end - depth, u, end))
        self.tip = self.layer(b, x, u, start, outer, trim=True)
        self.side = x
        b = self.inner
        top = self.one(set(b["caps"]) & self.near(self.hall))
        endhub = self.one(set(b["caps"]) - {top})
        outer = self.one(set(b["ends"]) & self.near(tail))
        lowerpin = min(self.K, key=lambda k: -self.bounds(k)[3])
        self.bottom_core = self.bounds(lowerpin)
        end = self.bottom_core[1]
        start = upper[1] - self.d * 1.6
        u = upper[0]
        x = u - b["area"] / (end - start)
        # Share the lateral reserve with the bank if the central waiting rail has a
        # single-sided seat at the first free pitch behind the end door.
        from math import sqrt, floor

        through = set(b["members"]) - {top, endhub} - self.leaves(endhub)
        width = (u - x) * self.A[b["mid"]] / self.cost(through)
        factor = 1000 / self.mm
        need = 2 * (1.2 + sqrt(0.611**2 - (1.2 - 0.613) ** 2)) * factor
        if width < need:
            # Avoid a sub-pitch remainder masking an end approach on the opposite face.
            pitch = 0.60 * factor
            length = floor(self.A[b["mid"]] / need / pitch) * pitch + 0.001 * factor
            delta = min(max(0, x - self.bottom_core[2]), self.cost(through) / length - (u - x))
            x -= delta
            end = start + b["area"] / (u - x)
            self.log.append(dict(type="clear end approach", width=width, need=need, delta=delta))
        attached = self.leaves(endhub)
        h = self.cost(attached) / (u - x)
        self.strip(self.seq(attached), x, end - h, end)
        end -= h
        y = end - self.A[endhub] / (u - x)
        self.rect(endhub, x, y, u, end)
        y = self.layer(b, x, u, y, outer)
        self.rect(top, x, start, u, y)
        self.inner_left = x
        self.link = upper
        self.support = endhub
        self.bridge = top
        self.return_pad = pad
        self.outlet = tail
        self.diag = self.one(self.near(endhub) - set(b["ends"]) - {b["mid"]})
