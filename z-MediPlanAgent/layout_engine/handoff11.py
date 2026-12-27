"""Measured feedback. A depth contradiction requires a signed band on the same axis."""

from math import ceil
from .floor_concept import owner


def axis_conflicts(d):
    """Necessary bounds from structural_limits and dimensions, both in integer dm."""
    c = d["concept"]
    for key in c.get("clear_span", ()):
        if key not in c.get("orientation", {}):
            continue
        # The oriented axis is the longer one. The other span can be no larger
        # than one bay plus the existing structural margin.
        cross = round(10 * c["pitch"]) + 4
        ratio = round(100 * d["sizes"][key].get("aspect", 2.35))
        maximum = 2 + ((cross - 2) * ratio) // 100
        requested = round(10 * c["min_length"][key])
        if requested > maximum:
            yield dict(
                node=key, unit=key, axis=c["orientation"][key], rooms=[],
                relations=[e["id"] for e in d["graph"]["relations"]
                           if e["level"] == "must" and key in (e["a"], e["b"])],
                available_m=maximum / 10, lower_bound_m=requested / 10,
                short_limit_m=cross / 10, max_net_aspect=ratio / 100,
                editable=["axes.bays", "public.shape", "pitch"],
                immutable=["room minima", "clinical access", "site"],
                reason="公共段轴向最小长度超过当前柱跨及净长宽比允许值。请复核空间性质、轴长意图或柱距。",
            )


def diagnose(d, report, errors):
    c = d["concept"]
    f = c["form"]
    g = d["graph"]
    conflicts = []
    if errors:
        for trunk, units, axis, sign in f["bands"]:
            choice = f["spec"]["depth"].get(trunk)
            if not choice or axis != choice[0]:
                continue
            available = round(choice[1] * c["pitch"] * 10)
            for u in units:
                need = max(ceil(10 * d["sizes"][k]["short"] - 1e-6) + 2 for k in f["units"][u])
                if need > available:
                    ids = [
                        e["id"]
                        for e in g["relations"]
                        if e["level"] == "must"
                        and trunk in (e["a"], e["b"])
                        and u in (owner(g, e["a"]), owner(g, e["b"]))
                    ]
                    conflicts.append(
                        dict(
                            node=trunk,
                            unit=u,
                            axis=axis,
                            side=sign,
                            rooms=f["units"][u],
                            relations=ids,
                            available_m=available / 10,
                            lower_bound_m=need / 10,
                            editable=["depth.bays", "bands.side/axis", "public.services"],
                            immutable=["room minima", "clinical access", "site"],
                            reason="单侧进深小于组内最大房间最小短边加墙厚。下界不保证整组可行。",
                        )
                    )
        conflicts.extend(axis_conflicts(d))
    return dict(
        stage=(
            "accepted"
            if not errors
            else (
                "macro"
                if errors[0] == "macro"
                else "inventory" if errors[0] == "local options exhausted" else "coordination"
            )
        ),
        status=report["coarse"]["status"],
        errors=errors[:5],
        conflicts=conflicts,
    )


def strip(v, e):
    f = e["side"]
    direction = 1 if f < 2 else -1
    r = list(v)
    r[(f + 2) % 4] = v[f]
    r[f] = v[f] - direction * (ceil(10 * e["depth"]) + 4)
    return r


def reserve(m, r, c):
    from .orthogonal import separate
    from .parcel import Parcel
    from shapely import Polygon

    for e in c.get("exterior_uses", []):
        if e["use"] == "unprogrammed":
            continue
        space = strip(r[e["node"]], e)
        site = c["reserve_domain"]
        Parcel(Polygon(site["exterior"], site.get("holes", [])), 0).contain(m, space)
        for k, v in r.items():
            if k != e["node"]:
                separate(m, [term for j in (0, 1) for term in (v[j + 2] <= space[j], space[j + 2] <= v[j])])


def outdoor_observations(c, plan, voids=()):
    """Classify intersections in the same pose. Never credit a void as usable space."""
    from shapely import box, Polygon, union_all

    gaps = union_all([Polygon(v["outline"], v.get("holes", [])) for v in voids])
    for e in c.get("exterior_uses", []):
        if e["use"] == "unprogrammed":
            continue
        q = strip([round(x * 10) for x in plan["boxes"][e["node"]]], e)
        site = c["reserve_domain"]
        region = box(*(x / 10 for x in q))
        inside = Polygon(site["exterior"], site.get("holes", [])).covers(region)
        busy = [k for k, b in plan["boxes"].items() if region.intersection(box(*b)).area > 1e-6]
        court = any(region.intersection(Polygon(v["outline"])).area > 1e-6 for v in plan.get("courts", ()))
        yield dict(node=e["node"], use=e["use"], side=e["side"], depth_m=e["depth"],
                   extent_m=list(region.bounds), inside=bool(inside), occupied=busy, court=court,
                   clear=bool(inside and not busy and not court),
                   coincident_void_m2=round(region.intersection(gaps).area, 4))


def protected(c, plan):
    for row in outdoor_observations(c, plan):
        if not row["clear"]:
            yield "outdoor use " + row["node"] + " " + row["use"]
