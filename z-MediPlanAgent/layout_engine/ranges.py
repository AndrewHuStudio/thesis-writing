"""Compile fractional axes against whole services without permutation or splitting."""

from collections import Counter
from itertools import accumulate
from .packing import Conflict
from .weave import parse
from .packing import widths


def sections(p, a, advice):
    bands = a["bands"]
    rays = a["wings"]
    groups = [b["units"] for b in bands]
    order = [k for g in groups for k in g]
    count = Counter(order + [s for w in rays for s in w["units"]])
    want = Counter(list(p["services"]))
    if count != want:
        raise Conflict(
            "各带units和wings合计每单元一次，缺少/多出",
            list((want - count).elements()),
            list((count - want).elements()),
        )
    areas = Counter()
    for r in p["rooms"].values():
        areas[r["service"]] += r["area"]
    n = len(bands)
    width, _ = advice["span"]
    axes = [{} for _ in bands]
    links = []

    def node(i, pos, key):
        axes[i].setdefault(pos, []).append(key)

    node(0, a["lobby"], "@main")
    for i, b in enumerate(bands):
        if i:
            g = b["gap"]
            if not g and b["gardens"]:
                raise Conflict("设置内院须留正间距，带号", i + 1)
            positions = sorted([b["axis"]] + [v["axis"] for v in b["gardens"]])
            if len(set(positions)) != len(positions):
                raise Conflict("同一庭区的跨接位置不能重合", i + 1, positions)
            for j, pos in enumerate(positions):
                key = f"@p{i}_{j}"
                # One real node may serve both the incoming and outgoing route.
                prev = axes[i - 1].get(pos, [])
                if prev and prev[-1].startswith("@p"):
                    key = prev[-1]
                else:
                    node(i - 1, pos, key)
                node(i, pos, key)
            links.append(
                dict(gap=g, garden=[v["name"] for v in sorted(b["gardens"], key=lambda x: x["axis"])])
            )
        elif b["gap"] or b["gardens"]:
            raise Conflict("第一带前无跨接，gap填0，gardens填[]")
        if b["centre"] != "none":
            node(i, b["axis"], "@" + b["centre"] + str(i))
    extensions = []
    for j, ray in enumerate(rays):
        i = 0 if ray["edge"] == "front" else n - 1
        k = f"@wing{j}"
        node(i, ray["axis"], k)
        extensions.append(dict(edge=ray["edge"], at=k, units=ray["units"]))
    if len(order) < n:
        raise Conflict("too few departments")
    rows = []
    for i, keys in enumerate(groups):
        marks = list(accumulate([areas[k] for k in keys], initial=0))
        breaks = [[] for _ in marks]
        # Keep distinct crossings on opposite sides of at least one service.
        crossing = [pos for pos, names in sorted(axes[i].items()) if any(k.startswith("@p") for k in names)]
        prior = 0
        for pos, names in sorted(axes[i].items()):
            available = range(len(marks))
            if pos in crossing and len(crossing) <= len(marks):
                remaining = len(crossing) - crossing.index(pos) - 1
                available = range(prior, len(marks) - remaining)
            index = min(available, key=lambda j: abs(marks[j] * 100 - pos * marks[-1]))
            if pos in crossing:
                prior = index + 1
            breaks[index].extend(names)
        tokens = []
        for j, k in enumerate(keys):
            tokens.extend(breaks[j])
            tokens.append(k)
        tokens.extend(breaks[-1])
        rows.append(dict(order=" ".join(tokens), load=bands[i]["load"]))
    ranges, joins = parse(p, rows, links, extensions)
    # Coincident distributor and public centre share one floor cell.
    for i, axis in enumerate(axes):
        for names in axis.values():
            centre = next((k for k in names if k.startswith(("@main", "@hall", "@sky"))), None)
            if centre:
                for k in names:
                    if k.startswith("@p"):
                        ranges[i]["parts"].remove(k)
                        ranges[i].setdefault("aliases", {})[k] = centre
    # A lower bound from individual room fronts, wall allowance and mandatory public nodes.
    spans = []
    for row, keys in zip(ranges, groups, strict=True):
        sides = 2 if row["load"] == "both" else 1
        minimum = 0
        for room in p["rooms"].values():
            if room["service"] in keys:
                fronts = [v[0] for d in range(36, 87) if (v := widths(room, d))]
                if not fronts:
                    raise Conflict("no section fits room", room["name"])
                minimum += min(fronts)
        span = minimum / (10 * sides)
        for key in row["parts"]:
            if isinstance(key, str):
                span += (
                    max(2.8, p["brief"]["lobby"] / (8.6 * sides + 5))
                    if key == "@main"
                    else 7 if key.startswith("@sky") else 5 if key.startswith("@hall") else 2.8
                )
        spans.append(round(span, 1))
    if max(spans) > width:
        raise Conflict("请把最长带部分单元移至短带或增加带数，逐带面宽下界与可用上限(m)", spans, width)
    return ranges, joins, extensions
