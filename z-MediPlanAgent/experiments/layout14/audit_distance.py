"""Cross-check geometry variation at a resolution independent of the solver's 48 x 48 signature."""

from itertools import combinations
from statistics import median

import numpy as np
import shapely as sh


def mask(plan):
    """64 x 64 occupied cell centres normalised to a square. All eight rigid orientations."""
    mass = sh.union_all([sh.box(*r["box"]) for r in plan["rooms"]])
    a, b, c, d = mass.bounds
    z = (np.arange(64) - 31.5) * max(c - a, d - b) / 64
    sh.prepare(mass)
    cells = sh.contains_xy(mass, z[None, :] + (a + c) / 2, z[:, None] + (b + d) / 2)
    return [
        int.from_bytes(np.packbits(np.rot90(v, k)).tobytes(), "big")
        for v in (cells, cells.T)
        for k in range(4)
    ]


def distance(a, b):
    """Minimum symmetric difference divided by union over the eight orientations."""
    return min((a[0] ^ v).bit_count() / max(1, (a[0] | v).bit_count()) for v in b)


def comparison(masks):
    """Pair frequencies are descriptive. A 10% cutoff is a sensitivity readout, not a design rule."""
    data = [distance(a, b) for a, b in combinations(masks, 2)]
    return {
        "pairs": len(data),
        "identical_masks": sum(v == 0 for v in data),
        "near_duplicate_pairs": sum(v <= 0.10 for v in data),
        "median_distance": round(median(data), 6) if data else None,
        "max_distance": round(max(data), 6) if data else None,
    }
