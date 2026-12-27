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


def _distribution(row):
    """Room counts by receiving face, invariant to rotation and reflection."""
    from .orthogonal import FACES

    graph = row["graph"]
    hosts = {}
    for door in row["result"]["plan"]["doors"]:
        if door["kind"] not in ("door", "open"):
            continue
        a, b = door["a"], door["b"]
        transit = graph["nodes"][a].get("transit")
        if bool(transit) == bool(graph["nodes"][b].get("transit")):
            continue
        host, room = (a, b) if transit else (b, a)
        side = FACES.index(row["result"]["check"]["faces"][door["id"]])
        sides = hosts.setdefault(host, [set() for _ in FACES])
        sides[side if transit else (side + 2) % 4].add(room)

    def signature(sides):
        counts = [len(v) for v in sides]
        return min(tuple(seq[i:] + seq[:i]) for seq in (counts, counts[::-1]) for i in range(4))

    return tuple(sorted(signature(sides) for sides in hosts.values()))


def regional_choices(rows, valid, sizes, pitch, turn):
    """Shortlist different arrangements for the same joint placement problem."""
    from .boundaries import enclosure

    recess = {}
    def rank(i):
        result = rows[i]["result"]
        envelope = enclosure(result["plan"] | dict(pitch=pitch))
        recess[i] = envelope["unassigned_m2"]
        areas = result["check"]["areas"]
        errors = [abs(a / sizes[k]["programme_target"] - 1) for k, a in areas.items()
                  if sizes[k].get("programme_target")]
        cells = result["plan"]["boxes"].values()
        spans = [max(r[j+2] for r in cells) - min(r[j] for r in cells) for j in (0, 1)]
        # A reference bay is a preference only. Do not impose a rectangular
        # envelope or snap room walls to a prescribed column line.
        drift = sum(abs(v / pitch - max(1, round(v / pitch))) for v in spans) / 2
        return recess[i], sum(errors) / max(1, len(errors)) + drift, i

    by_form = {}
    for i in sorted(valid, key=rank):
        by_form.setdefault(_distribution(rows[i]), []).append(i)
    if len(by_form) < 2:
        return []
    # The two contact patterns compete simultaneously; no new embedding runs.
    # Prefer a clear frontage within each contact family. The measured
    # recess excludes reserved courts and is not empty bounding-box area.
    forms = [[i for i in group if recess[i] == recess[group[0]]] for group in by_form.values()]
    offset = turn % len(forms)
    return [ids[turn % len(ids)] for ids in (forms[offset:] + forms[:offset])[:2]]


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
    # A 360 mm wall post projects 80 mm beyond each 100 mm wall half.
    # At a waiting/branch junction allow for both wall lines before choosing
    # the room fronts. Keep the original width in the free fallback.
    reserve = set()
    if control.get("solver_mode") == "site-capacity/1":
        for e in g["relations"]:
            receiver = links.get(e["id"])
            if receiver not in interior or g["nodes"][receiver]["kind"] != "waiting":
                continue
            branch = e["a"] if e["a"] in keys else e["b"]
            if g["nodes"][branch]["kind"] == "traffic":
                reserve.add(branch)

    def trial(scale, pattern, cover=True):
        mapping = dict(zip(receivers, pattern))
        faces = {k: mapping[target] for k, target in links.items()}
        graph, rooms = local(g, sizes, keys, faces)
        if any(pattern):
            for k in reserve:
                rooms[k] = rooms[k] | dict(short=rooms[k]["short"] + 2 * (0.18 - 0.10))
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
        for j, scale in enumerate((1.41, 1.27, 1.18, 1.12, 1.03, 0.94, 0.88, 0.76)):
            trial(scale, preferred, cover=not (control.get("solver_mode") in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1") and j%2))
        if len(receivers) > 1:
            for pattern in alternatives(len(receivers)):
                if pattern != preferred:
                    trial(1, pattern)
    else:
        # Initial free-face proposals, then bounded, non-equivalent relative assignments.
        for scale in (1, 1.1, 0.83):
            trial(scale, ("W",) + (None,) * (len(receivers) - 1))
        for pattern in islice(alternatives(len(receivers)), 12):
            for j, scale in enumerate((1, 0.82, 1.22)):
                if trial(scale, pattern, cover=not(control.get("solver_mode") in ("occupied-cells/1", "partitioned-cells/1", "site-capacity/1") and j%2)):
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
