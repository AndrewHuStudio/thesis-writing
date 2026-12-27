"""One footprint policy across mass guides, inventory rotations and measured plans.

All CP terms use 0.1 m units. A guide for multiple rooms is not occupied floor.
For an indivisible cell axis area equals net area plus 2*(w+h)-4.
"""
from math import ceil, floor, isqrt, sqrt
from .boundaries import EXTERIOR
from .orthogonal import separate


def member_floor(spec):
    """Integer axis dm² lower bound, without assuming a room aspect or orientation."""
    short = ceil(spec["short"] * 10 - 1e-7)
    net = max(short**2, ceil(spec["area"] * 100 - 1e-7))
    # w+h >= 2 sqrt(net) for clear dimensions. Round the sum upwards.
    return net + 2 * (isqrt(4 * net - 1) + 1) + 4


def lattice_floor(spec, extra=0):
    """Best integer width/depth without ports or posts. This is a bound only."""
    s = ceil(10 * spec["short"] - 1e-7)
    area = max(s * s, ceil(100 * (spec["area"] + extra) - 1e-7))
    return min((w + 2) * ((area + w - 1) // w + 2) for w in range(s, isqrt(area) + 1))


def occupied(cells):
    return sum((u - x) * (v - y) for x, y, u, v in cells.values())


def profile(offer, cells=None, faces=None):
    """One row, one coordinate frame. Never combine offsets across offers."""
    from .orthogonal import FACES

    if cells is None:
        cells = {k: [round(x * 10) for x in r] for k, r in offer["result"]["plan"]["boxes"].items()}
        faces = {k: FACES.index(s) for k, s in offer["ports"].items()}
    base = [min(r[i] for r in cells.values()) for i in (0, 1)]
    dims = [max(r[i+2] for r in cells.values()) - base[i] for i in (0, 1)]
    # Historic exchange probes know a side but no member. Leave the
    # interval unknown there. Actual CP offers still require a local graph.
    ports = {k: [FACES[i], None, None, None] for k, i in faces.items()}
    for e in offer.get("graph", {}).get("relations", ()):
        if e["type"] != "interface":
            continue
        i = faces[e["id"]]
        j = 1 - i % 2
        z = cells[e["a"]]
        ports[e["id"]] = [FACES[i], z[j] - base[j], z[j+2] - base[j], e["a"]]
    spans = {k: min(r[2] - r[0], r[3] - r[1]) for k, r in cells.items()}
    return dict(area_dm2=occupied(cells), dimensions_dm=dims, ports_dm=ports,
                max_short_dm=max(spans.values()), critical_member=max(spans, key=spans.get))


def member_bounds(units, sizes):
    return {k: sum(member_floor(sizes[j]) for j in ids) for k, ids in units.items()}


def wall_load(boxes):
    """Measured exterior wall increment in dm² for a trial's next axis."""
    from shapely import box, union_all

    axes = union_all([box(*r) for r in boxes.values()])
    return round(100 * (axes.buffer(EXTERIOR, join_style="mitre").area - axes.area))


def axis_limit(p, measured=None):
    """dm². A measured wall target is conditional on its pose, never a proof."""
    hi = p["gross"][1]
    if measured is not None:
        return floor(100 * (hi - measured["wall_m2"]) + 1e-7)
    # Relaxed outer bound before the real contour is known.
    return floor(100 * (hi - 4 * EXTERIOR * sqrt(hi) + 0.1))


def shell_debt(m, area, p, measured, *, movement_limit=0):
    """Soft distance to the gross interval in dm² using the last measured shell."""
    upper = axis_limit(p, measured)
    lower = ceil(100 * (p["gross"][0] - measured["wall_m2"]) - 1e-7)
    debt = m.new_int_var(0, 10**9, "projected gross deviation dm2")
    m.add(debt >= area - upper)
    m.add(debt >= lower - area)
    # A one-unit projected improvement precedes travel of local wall lines.
    # This does not prohibit any position and is never used as a gross check.
    return debt * (movement_limit + 1)


def axis_area(spec, slack, w, h):
    # dimensions() returns the excess over the net minimum in dm².
    return slack + ceil(spec["area"] * 100 - 1e-7) + 2 * (w + h) - 4


def allowance(m, terms, p):
    m.add(sum(terms) <= axis_limit(p))


def support_span(pitch):
    # The nearest reference intersection to a cell centre is within half
    # a grid step in each axis. If both dimensions exceed one step plus
    # twice the allowed post shift, it cannot reach any perimeter wall.
    # Applies to the reference grids in post_grid, not medical room sizes.
    return floor((pitch + .6012 + 2 * (pitch / 2)) * 10 + 1e-7)


def public_spans(c):
    for k in c.get("clear_span", ()):
        yield k, round(10 * c["pitch"]) + 4


def span_limits(m, r, limits):
    for k, maximum in limits:
        z = r[k]
        separate(m, [z[i + 2] - z[i] <= maximum for i in range(2)])


def span_excess(boxes_dm, limits):
    for k, maximum in limits:
        v = boxes_dm[k]
        width = min(v[i + 2] - v[i] for i in range(2))
        if width > maximum + 1e-5:
            yield k, width, maximum


def envelope_errors(env, gross=None):
    if gross and not gross[0] <= env["shell_m2"] <= gross[1]:
        yield "gross"
    if env["axis_holes"] or env["wall_cavities_m2"] or env["unassigned_m2"]:
        yield "enclosure"


class Occupation:
    """A relaxed CP proposal may guide search, never pass the admission check."""

    def __init__(self, p, label, minima, support):
        self.p, self.label = p, label
        self.minima = minima or {}
        self.support = support or {}
        self.items = {}
        self.inventory = {}
        self.widths = {}
        self.enforced = False
        self.limit = axis_limit(p)

    def cell(self, key, spec, slack, w, h):
        if key in self.minima:
            self.items[key] = self.minima[key]
        else:
            self.items[key] = axis_area(spec, slack + 100, w, h)
            self.widths[key] = (w, h, 2 + ceil(spec["short"] * 10 - 1e-7))

    def offer(self, key, q, options, select, eager):
        costs = [occupied(cells) for cells, _, _ in options]
        if eager:
            self.items[key] = select(costs)
        else:
            self.inventory[key] = (q, costs)

    def apply(self, m):
        for key, (q, costs) in self.inventory.items():
            lo, hi = min(costs), max(costs)
            cost = lo
            if hi > lo:
                cost = m.new_int_var(lo, hi, 'cells/' + key)
                m.add_element(q, costs, cost)
            self.items[key] = cost
        self.inventory.clear()
        allowance(m, self.items.values(), self.p)
        self.enforced = True

    def measure(self, solver):
        use = {k: solver.value(cost) for k, cost in self.items.items()}
        use.update({k: costs[solver.value(q)] for k, (q, costs) in self.inventory.items()})
        widths = {k: min(solver.value(v) for v in self.widths[k][:2]) for k in self.support}
        excess = {k: dict(observed_m=a / 10, maximum_m=self.support[k] / 10)
                  for k, a in widths.items() if a > self.support[k]}
        total = sum(use.values())
        return dict(stage=self.label, basis="member lower bounds + trunks" if self.minima else "cells",
                    occupied_m2=total / 100, axis_ceiling_m2=self.limit / 100,
                    gross_ceiling_m2=self.p["gross"][1], overflow_m2=max(total-self.limit, 0) / 100,
                    span=excess, by_node_m2={k: a / 100 for k, a in use.items()},
                    admitted=not excess and total <= self.limit)

    def tighten(self, m, r):
        if not self.enforced:
            self.apply(m)
        span_limits(m, r, self.support.items())
        # Linear support of w*h at the short-side floor. It is valid for
        # either orientation since (w-s)*(h-s) >= 0. Do not fix a corridor.
        projected = {k: s * (w + h - s) for k, (w, h, s) in self.widths.items()}
        allowance(m, [projected.get(k, v) for k, v in self.items.items()], self.p)


def admit(model, regions, ledger, solver, status, left, seed, workers, solve):
    """One separation pass, charged only to the residual deterministic budget."""
    from ortools.sat.python import cp_model as cp
    trace = dict(stage=ledger.label, axis_ceiling_m2=ledger.limit / 100,
                 gross_ceiling_m2=ledger.p["gross"][1], eager=ledger.enforced)
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return solver, status, trace, 0
    first = ledger.measure(solver)
    if first["admitted"]:
        return solver, status, trace | dict(accepted=first), 0
    trace["rejected"] = first
    if left <= 0:
        return solver, cp.UNKNOWN, trace, 0
    ledger.tighten(model, regions)
    if model.has_objective():
        model.clear_objective()  # remaining time seeks a legal position only
    solver, status, phases = solve(model, left, seed, workers)
    trace["separation"] = phases
    more = sum(t["deterministic"] for t in phases)
    if status in (cp.OPTIMAL, cp.FEASIBLE):
        current = ledger.measure(solver)
        if not current["admitted"]:
            raise RuntimeError("inconsistent floor occupation model")
        trace["accepted"] = current
    return solver, status, trace, more
