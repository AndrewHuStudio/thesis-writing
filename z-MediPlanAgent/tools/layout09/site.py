"""Configuration-space test for fixed exclusions. Price exposed entrances before adoption."""

import numpy as np
import shapely as sh
from shapely.affinity import translate
from tools.layout08.search import pose, locate
from tools.layout07.search import lattice
from tools.layout_design import polygon
from tools.layout_geometry.routes import visible_path


def axis(low, high, want, side, obs):
    base = list(lattice(low, high, want))
    for start, stop in obs:
        for v in side:
            for x in [start - v, stop - v]:
                if low <= x <= high:
                    base.append(round(x, 3))
    return np.unique(base)


def fit(block, z, service, domain):
    fixed = [polygon(t) for t in service.get("fixed_objects", [])]
    if not fixed:
        return locate(block, z, domain, 1e6)
    allowed = sh.union_all([polygon(g) for g in service["layout_site"]["buildable_areas"]])
    property_line = polygon(service["layout_site"]["boundary"])
    obstacle = sh.union_all(fixed)
    sh.prepare(allowed)
    west, south, east, north = allowed.bounds
    rectangles = all(p.equals(p.envelope) for p in fixed)
    anchors = {v["id"]: v["point"] for v in z.roles.values()}
    targets = np.array([anchors[k] for k in block.outside])
    points = np.array([np.mean(e, axis=0) for e in block.outside.values()]) * 0.001
    arr = np.array([b for _, b in block.parts]) * 0.001
    win = None
    for turn in range(4):
        q, r = pose(arr[:, :2], turn), pose(arr[:, 2:], turn)
        lower, upper = np.minimum(q, r), np.maximum(q, r)
        a, b = lower.min(axis=0)
        c, d = upper.max(axis=0)
        if c - a > east - west or d - b > north - south:
            continue
        skin = sh.union_all(sh.box(*np.column_stack((lower, upper)).T), grid_size=0.001).simplify(0)
        vertices = sh.get_coordinates(skin)
        centers = pose(points, turn)
        desired = targets - centers
        xx = axis(
            west - a,
            east - c,
            desired[0, 0],
            vertices[:, 0],
            [(g.bounds[0], g.bounds[2]) for g in fixed],
        )
        yy = axis(
            south - b,
            north - d,
            desired[0, 1],
            vertices[:, 1],
            [(g.bounds[1], g.bounds[3]) for g in fixed],
        )
        x, y = [v.ravel() for v in np.meshgrid(xx, yy)]
        valid = np.ones(len(x), bool)
        if rectangles:
            for ox, oy, ex, ey in [g.bounds for g in fixed]:
                for (u, v), (s, t) in zip(lower, upper):
                    valid &= (
                        (x + s <= ox + 1e-7)
                        | (y + t <= oy + 1e-7)
                        | (x + u >= ex - 1e-7)
                        | (y + v >= ey - 1e-7)
                    )
        x, y = x[valid], y[valid]
        if not len(x):
            continue
        costs = sum(np.hypot(x - i, y - j) * (1 if n == 0 else 0.22) for n, (i, j) in enumerate(desired))
        # Prefer unobstructed sight lines to all entrances. For a bent approach, require
        # the very path used by the publication checker to clear every fixed object.
        rays = np.zeros(len(x), bool)
        for (i, j), point in zip(centers, targets):
            p = np.column_stack((x + i, y + j))
            rays |= sh.intersects(
                obstacle, sh.linestrings(np.stack([p, np.broadcast_to(point, p.shape)], axis=1))
            )
        order = np.argsort(costs + 45 * rays)
        for idx in order[:6]:
            if win and costs[idx] >= win[0]:
                continue
            origin = [float(x[idx]), float(y[idx])]
            g = sh.set_precision(translate(skin, *origin), 0.001)
            if not allowed.covers(g) or g.intersection(obstacle).area > 1e-7:
                continue
            doors = np.round(centers + origin, 3)
            paths = []
            for pt, dest in zip(targets, doors):
                line = sh.LineString([pt, dest])
                if line.intersection(g).length > 1e-6:
                    path = visible_path(property_line - g, tuple(pt), tuple(dest))
                    if not path:
                        break
                    line = sh.LineString(path)
                if line.intersects(obstacle):
                    break
                paths.append(line.length)
            if len(paths) == len(doors):
                price = paths[0] + 0.22 * sum(paths[1:])
                if not win or price < win[0]:
                    win = (price, origin, turn)
                break
    return win
