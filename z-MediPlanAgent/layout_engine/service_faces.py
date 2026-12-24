"""Reduce degrees of freedom by coupling compatible room fronts, then release on failure."""

from math import ceil, sqrt

from .packing import bounds, chains
from .site import approach_face


def reserve_work_arrivals(m, p, o, ports, ext):
    """Reserve actual exposed frontage for a working entrance, including a second door when shared."""
    demands = {}
    for role in ("staff", "waste"):
        key = o[role + "_at"]
        side = approach_face(p, o[role])
        demands[key, side] = demands.get((key, side), 0) + 1
    for (key, side), count in demands.items():
        port = ports[key]
        across = 1 - side % 2
        m.add(port[side] == ext[side])
        m.add(port[across + 2] - port[across] >= count * 21)


def reserve_landing(m, port, intervals, size, *, public=False):
    """Reserve an opening and an outdoor landing. Final exterior routing remains authoritative."""
    sides = []
    for side in range(4):
        normal = side % 2
        along = 1 - normal
        active = m.new_bool_var("")
        sides.append(active)
        start = m.new_int_var(-12, size[normal], "landing")
        offset = m.new_int_var(0, size[along], "frontage")
        m.add(offset >= port[along]).only_enforce_if(active)
        width = 30 if public else 22
        m.add(offset + width <= port[along + 2]).only_enforce_if(active)
        if public:
            # Face a clear exterior approach even when the department is recessed.
            length = m.new_int_var(12, size[normal] + 12, "approach")
            m.add(start == port[side]).only_enforce_if(active)
            origin, end = (-12, start) if side < 2 else (start, size[normal] + 12)
            span = m.new_optional_interval_var(origin, length, end, active, "")
        else:
            m.add(start == port[side] - (12 if side < 2 else 0)).only_enforce_if(active)
            span = m.new_optional_fixed_size_interval_var(start, 12, active, "")
        intervals[normal].append(span)
        intervals[along].append(m.new_optional_fixed_size_interval_var(offset, width, active, ""))
    m.add_exactly_one(sides)


def ranges(rooms, keys):
    # Intersect permissible depths. Standard opening clearance is reserved on the serving face.
    lo = max(ceil(10 * rooms[k]["short"]) + 2 for k in keys)
    hi = min(int(10 * sqrt(2.35 * rooms[k]["cap"])) + 2 for k in keys)
    sizes = []
    for depth in range(lo, hi + 1):
        widths = []
        for k in keys:
            span = bounds(rooms[k], depth)
            if not span:
                break
            w = max(span[0], 36 if rooms[k]["kind"] in {"registration", "pharmacy_counter"} else 19)
            if w > span[1]:
                break
            widths.append(w)
        if len(widths) == len(keys):
            sizes.append((depth, *widths))
    return sizes


def runs(p, o, h):
    rooms = p["rooms"]
    components = chains(h["rooms"], o["direct"])
    limit = 1.1 * sqrt(next(c["area"] for c in o["centres"] if c["id"] == h["name"]))
    if h["name"] == "FOY":
        limit = sqrt(o["programme"]["target"])
    # Order comparable depths together. Preserve requested work chains.
    components.sort(key=lambda ks: -max(rooms[k]["area"] for k in ks))
    run = []
    for keys in components:
        combined = run + keys
        available = ranges(rooms, combined)
        if run and (not available or min(sum(r[1:]) for r in available) > limit * 10):
            yield run
            run = []
        run.extend(keys)
    if run:
        yield run


def couple(m, p, o, direct, ports):
    """All rows can move to any face. No orientation or origin comes from a case."""
    for g in o["groups"]:
        for h in g["hubs"]:
            if h["name"] not in o.get("integrated", []):
                continue
            target = ports[h["name"]]
            for keys in runs(p, o, h):
                bank = ranges(p["rooms"], keys)
                if not bank:
                    continue
                subset = sorted(
                    {
                        bank[0],
                        bank[-1],
                        bank[len(bank) // 2],
                        min(bank, key=lambda r: r[0] * sum(r[1:])),
                        min(bank, key=lambda r: abs(r[0] - sum(r[1:]))),
                    }
                )
                depth = m.new_int_var(bank[0][0], bank[-1][0], "")
                widths = [m.new_int_var(min(a), max(a), "") for a in list(zip(*subset, strict=True))[1:]]
                m.add_allowed_assignments([depth, *widths], subset)
                flags = []
                for side in range(4):
                    i = side % 2
                    j = 1 - i
                    active = m.new_bool_var("")
                    flags.append(active)
                    last = None
                    for key, w in zip(keys, widths, strict=True):
                        r = direct[key]
                        m.add(r[side] == target[(side + 2) % 4]).only_enforce_if(active)
                        m.add(r[i + 2] - r[i] == depth).only_enforce_if(active)
                        m.add(r[j + 2] - r[j] == w).only_enforce_if(active)
                        m.add(r[j] >= target[j]).only_enforce_if(active)
                        m.add(r[j + 2] <= target[j + 2]).only_enforce_if(active)
                        if last is not None:
                            m.add(r[j] == last).only_enforce_if(active)
                        last = r[j + 2]
                m.add_exactly_one(flags)
