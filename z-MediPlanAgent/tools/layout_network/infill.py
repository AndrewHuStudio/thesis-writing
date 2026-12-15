from math import sqrt
from shapely import box, union_all
from .program import pieces, snap, Unsupported


def infill(p):
    # Isolated nodes may have a service edge even with no access edge.
    missing = set(p.area) - set(p.cells)
    if any(p.G.degree(k) or k in p.services for k in missing):
        raise Unsupported("unassigned nodes with outstanding interface")
    for k in p.sort(missing):
        residual = p.free - union_all(list(p.cells.values()))
        opts = []
        for part in pieces(residual):
            if part.area < p.A[k]:
                continue
            x, y, u, v = part.bounds
            sides = {sqrt(p.A[k]), u - x, p.A[k] / (v - y)}
            corners = list(part.exterior.coords)
            corners.extend((x0, y0) for x0 in (x, u) for y0 in (y, v))
            for w in sorted(sides):
                h = p.A[k] / w
                if max(h / w, w / h) > 5:
                    continue
                for x0, y0 in corners:
                    for a, b in [(x0, y0), (x0 - w, y0), (x0, y0 - h), (x0 - w, y0 - h)]:
                        g = snap(box(a, b, a + w, b + h))
                        if part.covers(g):
                            aspect = max(w / h, h / w)
                            key = (
                                (aspect > 2.5, part.area, aspect) if p.job["compact"] else (aspect, part.area)
                            )
                            opts.append((key, g))
        if not opts:
            raise Unsupported("isolated infill lacks a contiguous site")
        p.put(k, min(opts, key=lambda a: a[0])[1])
    p.log.append(dict(role="disconnected", members=sorted(missing)))
