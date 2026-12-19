"""Search translations jointly with growth. Raster tests prune; final inclusion uses polygons."""

import numpy as np
import shapely as sh

from tools.layout10.location import domain


class Field:
    def __init__(self, project):
        self.land = domain(project)
        self.main = next(e for e in project["layout_site"]["entrance_anchors"] if e.get("primary"))
        self.other = [e for e in project["layout_site"]["entrance_anchors"] if not e.get("primary")]
        self.x, self.y, u, v = self.land.bounds
        w, h = u - self.x, v - self.y
        self.span = (w, h)
        self.cell = max(0.45, max(w, h) / 560)
        self.step = max(1.8, max(w, h) / 58)
        xs = np.arange(self.x, u, self.step)
        ys = np.arange(self.y, v, self.step)
        self.tx, self.ty = (a.ravel() for a in np.meshgrid(xs, ys))
        s = self.cell
        sh.prepare(self.land)
        a = np.arange(self.x, u + s, s)
        b = np.arange(self.y, v + s, s)
        outside = ~sh.contains_xy(self.land, a[None, :], b[:, None])
        self.total = np.pad(outside.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        self.cache = {}

    def start(self, front, turn, gate):
        x, y = front
        a, b = self.main["point"]
        dx = self.tx + x - a
        dy = self.ty + y - b
        across, along = ((dx, dy), (dy, -dx), (-dx, -dy), (-dy, dx))[turn]
        price = np.hypot(dx, dy) + 2.7 * np.maximum(-along, 0) + 0.54 * np.abs(across)
        for entry in self.other:
            if entry["role"] in ("patient", "specialty"):
                continue
            u, v = entry["point"]
            price += 0.018 * np.hypot(self.tx - u, self.ty - v)
        self.order = np.argsort(price, kind="stable")
        self.prices = price[self.order]
        self.offsets = (self.tx[self.order], self.ty[self.order])
        self.main_index = gate

        return (1 << len(price)) - 1

    def mask(self, box):
        if box in self.cache:
            return self.cache[box]
        x, y, u, v = box
        a, b = self.offsets
        s = self.cell
        valid = (
            (a + x >= self.x + 0.155)
            & (a + u <= self.x + self.span[0] - 0.155)
            & (b + y >= self.y + 0.155)
            & (b + v <= self.y + self.span[1] - 0.155)
        )
        ids = np.flatnonzero(valid)
        if len(ids):
            X, Y = a[ids] - self.x, b[ids] - self.y
            i = np.ceil((X + x - 0.15) / s).astype(int)
            j = np.ceil((Y + y - 0.15) / s).astype(int)
            k = np.floor((X + u + 0.15) / s).astype(int) + 1
            l = np.floor((Y + v + 0.15) / s).astype(int) + 1
            g = self.total
            valid[ids] = (g[l, k] - g[j, k] - g[l, i] + g[j, i]) == 0
        bits = int.from_bytes(np.packbits(valid, bitorder="little").tobytes(), "little")
        self.cache[box] = bits
        return bits

    def feasible(self, mask, boxes):
        for box in boxes:
            mask &= self.mask(box)
            if not mask:
                break
        return mask

    def translate(self, mask, boxes, access):
        # Check the best ranked placements exactly; include assigned secondary doors in choice.
        best = None
        for _ in range(40):
            if not mask:
                break
            j = (mask & -mask).bit_length() - 1
            mask &= mask - 1
            cost = float(self.prices[j])
            if best and cost > best[0]:
                break
            dx, dy = (round(float(a[j]), 6) for a in self.offsets)
            for k, e in access:
                x, y = k
                cost += 0.22 * ((x + dx - e[0]) ** 2 + (y + dy - e[1]) ** 2) ** 0.5
            if best and cost >= best[0]:
                continue
            if all(
                self.land.covers(sh.box(x + dx - 0.161, y + dy - 0.161, u + dx + 0.161, v + dy + 0.161))
                for x, y, u, v in boxes
            ):
                best = cost, dx, dy
        return best
