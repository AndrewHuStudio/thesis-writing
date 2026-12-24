"""Independent receiving faces and metric options, with no floor coordinates."""

from itertools import islice, product
from math import ceil, sqrt

from .traffic import OPENINGS
from .orthogonal import embed
from .unit_fit import split, local


def alternatives(count):
    # Quotient by whole-unit rotations and mirror symmetry. Only the local
    # frame is normalised. Each distinct receiver can still take any side.
    if count <= 1:
        yield ("W",) * count
        return
    for rest in product("NESW", repeat=count - 1):
        vertical = next((v for v in rest if v in "NS"), "N")
        if vertical == "N":
            yield ("W", *rest)


def frontage(row):
    rects = row["result"]["plan"]["boxes"]
    a, b = [max(r[i] for r in rects.values()) for i in [2, 3]]
    return b, a * b


def inventory(g, sizes, unit, control):
    keys = split(g)[unit]
    links = {}
    for e in g["relations"]:
        a, b = e["a"], e["b"]
        if (
            (a in keys) != (b in keys)
            and e["type"] in OPENINGS
            and e["level"] == "must"
        ):
            links[e["id"]] = b if a in keys else a
    receivers = list(dict.fromkeys(links.values()))
    interior = [k for k in receivers if not k.startswith("@")]
    rows, seen = [], set()

    def trial(scale, pattern, cover=True):
        mapping = dict(zip(receivers, pattern))
        faces = {k: mapping[target] for k, target in links.items()}
        graph, rooms = local(g, sizes, keys, faces)
        length = sqrt(sum(r["area"] for r in rooms.values())) * 1.32
        ratio = control["stretch"] * scale
        size = [ceil(length * ratio), ceil(length / ratio)]
        token = tuple(size), pattern, cover
        if token in seen:
            return False
        seen.add(token)
        site = dict(size=size, cover=cover, envelope=True, workers=1, first=True)
        result = embed(
            graph,
            rooms,
            site,
            budget=control["local"],
            seed=control["seed"],
            attempts=5,
        )
        if result["status"] == "verified":
            faces = {k: result["check"]["faces"][k] for k in links}
        rows.append(
            dict(
                unit=unit,
                graph=graph,
                ports=faces,
                site=site,
                result=result,
                pattern=pattern,
            )
        )
        return result["status"] == "verified"

    if len(interior) <= 1:
        preferred = tuple("N" if k.startswith("@") else "W" for k in receivers)
        for scale in (1.41, 1.27, 1.18, 1.12, 1.03, 0.94, 0.88, 0.76):
            trial(scale, preferred)
        if len(receivers) > 1:
            for pattern in alternatives(len(receivers)):
                if pattern != preferred:
                    trial(1, pattern)
    else:
        # Initial free-face proposals, then bounded, non-equivalent relative assignments.
        for scale in (1, 1.1, 0.83):
            trial(scale, ("W",) + (None,) * (len(receivers) - 1))
        for pattern in islice(alternatives(len(receivers)), 12):
            for scale in (1, 0.82, 1.22):
                if trial(scale, pattern):
                    break
    if not any(r["result"]["status"] == "verified" for r in rows):
        for scale in (1, 1.2, 0.8):
            if trial(scale, (None,) * len(receivers), False):
                break
    return rows


def shortlist(rows, variant):
    valid = [(i, r) for i, r in enumerate(rows) if r["result"]["status"] == "verified"]
    if not valid:
        return []
    ports = [e for e in rows[0]["graph"]["relations"] if e["type"] == "interface"]
    external = any(e.get("source") == "brief" for e in ports)
    if variant <= 1 and (len(rows[0]["pattern"]) <= 1 or external and variant == 1):
        return [min(valid, key=lambda x: frontage(x[1]))[0]]
    by_face = {}
    for i, r in sorted(valid, key=lambda t: frontage(t[1])[1]):
        mask = tuple(r["ports"].values())
        by_face.setdefault(mask, []).append(i)
    if variant >= 2:
        return [ids[min(variant - 2, len(ids) - 1)] for ids in by_face.values()]
    spread = max(len(set(k)) for k in by_face)
    return [
        ids[0]
        for mask, ids in by_face.items()
        if len(set(mask)) == spread
        or (spread >= 3 and len(set(mask)) >= 2 and mask[0] == mask[1])
    ]
