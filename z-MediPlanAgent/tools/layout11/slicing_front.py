"""Fit local recursive programs to free depth measured along candidate passage axes."""

from itertools import groupby
from math import ceil, log, sqrt

import numpy as np
import shapely as sh

from tools.layout10.partition import corridor

from .slicing_shapes import shapes


def _free(land, u, v, ext):
    """Raster samples guide the search only. Actual outlines are checked analytically."""
    base = land.bounds
    xs = np.arange(base[0] + ext, base[2] - ext, 1)
    ys = np.arange(base[1] + ext, base[3] - ext, 1)
    if min(len(xs), len(ys)) < 10:
        return
    free = sh.contains_xy(land.buffer(-ext, join_style="mitre"), xs[:, None], ys[None, :])
    if not u[0]:
        xs, ys, free = ys, xs, free.T
    if min(v) < 0:
        ys = ys[::-1]
        free = free[:, ::-1]
    index = np.arange(len(xs))[:, None]
    left = index - np.maximum.accumulate(np.where(free, -1, index), axis=0) - 1
    right = np.minimum.accumulate(np.where(free, len(xs), index)[::-1], axis=0)[::-1] - index - 1
    return xs, ys, left, right


def _zones(groups, t, length):
    options = []
    count = min(len(groups), max(1, round(length / 32)))
    for i in range(count):
        start = round(i * len(groups) / count)
        end = round((i + 1) * len(groups) / count)
        group = [row for package in groups[start:end] for row in package]
        sizes = shapes(group, t)(0, len(group))
        if not sizes:
            return []
        samples = []
        for s in sizes:
            for j in (1, 3, 5, 7, 9):
                x, d = s.front[j], s.reach[j]
                cost = s.loss * 0.05 + 0.006 * x * d + abs(log(x / d)) * 0.65
                samples.append((x, d, cost, s))
        options.append(samples)
    return options


def _extend(profiles, capacities, forecast):
    """A shallower site releases more frontage. Keep alternative lengths for later groups."""
    states = [(0, 0, [])]
    for order, group in enumerate(profiles, 1):
        distinct = {}
        for _, start, prior in states:
            for width, depth, price, shape in group:
                end = start + width
                if ceil(end) >= len(capacities):
                    continue
                if min(capacities[int(start) : ceil(end) + 1]) < depth:
                    continue
                cost = sum(x[2] for x in prior) + price + 0.12 * abs(end - forecast * order)
                bucket = int(end / 3)
                if bucket not in distinct or distinct[bucket][0] > cost:
                    distinct[bucket] = cost, end, prior + [(width, depth, price, shape)]
        states = sorted(distinct.values(), key=lambda x: x[0])[:3]
        if not states:
            return []
    return states


def _fit(domain, xs, ys, left, right, banks, along, anchor, length):
    bounds = domain.bounds
    axis = 1 - along
    intervals = []
    minima = [sum(min(option[0] for option in row) for row in bank) for bank in banks]
    demand = max(length * 0.65, max(minima))
    for i in range(3, len(xs) - 5, max(2, len(xs) // 36)):
        usable = (right[i] >= 4) & (left[i] >= 0)
        ends = np.flatnonzero(np.diff(np.r_[False, usable, False]))
        for start, stop in ends.reshape(-1, 2):
            if stop - start < demand:
                continue
            for j in range(start, max(start + 1, stop - int(demand)), max(3, len(ys) // 24)):
                front = abs(xs[i] + 1.95 - anchor[axis]) + abs(ys[j] - anchor[along])
                center = abs(xs[i] + 1.95 - (bounds[axis] + bounds[axis + 2]) / 2)
                margin = min(stop - j, int(length))
                coverage = np.mean(np.minimum(left[i, j : j + margin], right[i + 4, j : j + margin]))
                intervals.append((float(front * 0.46 + center - coverage * 2), i, j, stop))

    for _, i, j, stop in sorted(intervals):
        choices = []
        for bank, available in zip(banks, (left[i], right[i + 4])):
            widths = available[j:stop].tolist()
            options = _extend(bank, widths, length / len(bank))
            if not options:
                break
            choices.append(options)
        if len(choices) == 2:
            for a, b in sorted(
                ((a, b) for a in choices[0] for b in choices[1]),
                key=lambda pair: sum(s[0] for s in pair) + 0.25 * abs(pair[0][1] - pair[1][1]),
            )[:2]:
                origin = float(xs[i]), float(ys[j])
                yield origin if along else origin[::-1], a[2], b[2]


def _compile(origin, u, v, a, b, land, ext):
    def xy(x, y):
        return tuple(base + x * ax + y * ay for base, ax, ay in zip(origin, u, v))

    def rect(x, y, width, depth):
        p, q = xy(x, y), xy(x + width, y + depth)
        return [min(i, j) for i, j in zip(p, q)] + [max(i, j) for i, j in zip(p, q)]

    def fits(bounds):
        x, y, w, h = bounds
        return land.covers(sh.box(x - ext, y - ext, w + ext, h + ext))

    length = max(sum(item[0] for item in bank) for bank in (a, b))
    center = rect(0, 0, 3.9, length)
    if not fits(center):
        return
    result = [corridor("M-slice", center, "公共通廊")]
    profiles = []
    for sign, offset, parts in ((-1, 0, a), (1, 3.9, b)):
        start = 0.0
        for span, _, _, section in parts:
            outline = rect(offset, start, sign * section.depth(span), span)
            if not fits(outline):
                return
            profiles.append(outline)
            section.draw(
                span,
                lambda x, y, offset=offset, sign=sign, start=start: xy(offset + sign * y, start + x),
                "M-slice",
                result,
            )
            start += span
    return result, profiles


def steps(units, u, v, land, anchor, t, ext, share):
    groups = [list(rows) for _, rows in groupby(units, key=lambda row: row[0]["group"])]
    if len(groups) < 2:
        return
    along = 1 - u.index(1)
    cells = _free(land, u, v, ext)
    if cells is None:
        return
    xs, ys, left, right = cells
    axis = u.index(1)
    # The public approach may be parallel to an end of a cross passage.
    lateral = (anchor[axis] - land.bounds[axis]) / (land.bounds[axis + 2] - land.bounds[axis])
    ratio = 0.5 if not 0 < lateral < 1 else 0.32 + 0.36 * share
    index = max(1, min(len(groups) - 1, round(ratio * len(groups))))
    net = sum(r["target"] for row in units for r in row)
    length = sqrt(net * 1.65 * len(ys) / len(xs))
    banks = _zones(groups[:index], t, length), _zones(groups[index:], t, length)
    if not all(banks):
        return
    for origin, a, b in _fit(land, xs, ys, left, right, banks, along, anchor, length):
        result = _compile(origin, u, v, a, b, land, ext)
        if result:
            yield result
