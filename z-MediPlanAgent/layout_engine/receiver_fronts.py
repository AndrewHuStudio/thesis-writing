"""Metric landing capacity for movable receivers. All lengths here are in dm."""
from collections import defaultdict
from math import ceil, floor, isqrt

from .orthogonal import FACES


def max_span(spec):
    """Largest possible axis length from the same integer bounds as dimensions()."""
    small = ceil(spec["short"] * 10 - 1e-7)
    top = floor(spec["cap"] * 100 + 1e-7)
    ratio = round(spec.get("aspect", 2.35) * 100)
    return 2 + min(top // max(1, small), isqrt(top * ratio // 100))


class ReceiverFronts:
    def __init__(self):
        self.loads = defaultdict(dict)
        self.centres = defaultdict(list)
        self.openings = []

    def gate(self, key, side, anchor, margin):
        # Door approaches may share a clear strip. Only their widest margin
        # is additive with interior occupants; gate order is checked separately.
        loads = self.loads[key, side]
        loads[None] = max(loads.get(None, 0), 2 * margin)

    def link(self, model, edge, choices, centre, width, public):
        a, b = edge["a"], edge["b"]
        pair = tuple(sorted((a, b)))
        # Repeated openings on the same physical wall share the common interval.
        # Neither input order nor a nominal centre may force their order.
        for other, span, _ in self.centres[pair]:
            before = model.new_bool_var("opening order")
            gap = ceil((width + span) / 2) + 1
            model.add(centre - other >= gap).only_enforce_if(before)
            model.add(other - centre >= gap).only_enforce_if(before.Not())
        self.centres[pair].append((centre, width, edge["id"]))
        self.openings.append((edge, choices, centre, width))
        for active, _, _, side in choices:
            for key, other, face in ((a, b, side), (b, a, (side + 2) % 4)):
                if key in public:
                    self.loads[key, face][other] = active * (2 * (ceil(width / 2) + 3))

    def apply(self, model, dimensions):
        # Disjoint neighbours consume disjoint segments. For repeated cuts use
        # the weaker single-cut bound here and the exact gaps above.
        for (key, side), parts in self.loads.items():
            if key in dimensions:
                model.add(sum(parts.values()) <= dimensions[key][1 - side % 2])

    def witness(self, value, boxes):
        result = {}
        for e, choices, centre, width in self.openings:
            side = next(i for active, _, _, i in choices if value(active))
            j = 1 - side % 2
            a, b = (boxes[e[k]] for k in ("a", "b"))
            margin = ceil(width / 2) + 3
            lo = round(10 * max(a[j], b[j])) + margin
            hi = round(10 * min(a[j+2], b[j+2])) - margin
            result[e["id"]] = dict(face=FACES[side], interval_dm=[lo, hi], centre_dm=value(centre))
        return result
