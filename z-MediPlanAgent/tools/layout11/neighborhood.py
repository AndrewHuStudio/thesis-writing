"""Inverse sizing of waiting catchments, service rooms and local circulation."""

from collections import defaultdict
from dataclasses import dataclass
from math import ceil
from random import Random

from tools.layout10.doors import COUNTERS, STAFF
from tools.layout10.partition import bundles, corridor


@dataclass
class Block:
    rooms: list
    width: float
    depth: float
    group: str
    cost: float

    def orient(self, side, mirror):
        # local y=0 is an accessible edge, orientation is selected at docking
        def box(row):
            x, y, a, b = row["box"]
            if mirror:
                x, a = self.width - a, self.width - x
            if side >= 2:
                y, b = self.depth - b, self.depth - y
            return (y, x, b, a) if side % 2 else (x, y, a, b)

        return [r | {"box": box(r)} for r in self.rooms]


def programs(rooms, required, project):
    """Reserve actual mandatory suites and required neighbours before spatial subdivision."""
    assigned = {k: u["hall"] for u in project.get("waiting_units", []) for k in u["serves"]}
    halls = {r["id"]: r for r in rooms if r["kind"] == "hall"}
    clinics = defaultdict(list)
    other = []
    for r in rooms:
        if r["kind"] == "hall":
            continue
        if r["kind"] == "consultation":
            key = r["id"].split(":")[1] if r["id"].startswith("brief:") else r["id"]
            match = assigned.get(key)
            if not match:
                options = [k for k, h in halls.items() if h["group"] == r["group"]] or list(halls)
                if not options:
                    return []
                match = min(options, key=lambda k: len(clinics[k]))
            if match not in halls:
                return []
            clinics[match].append(r)
        else:
            other.append(r)
    annex = defaultdict(list)
    if not halls:
        return []
    for unit in bundles(other, required):
        k = min(halls, key=lambda k: (halls[k]["group"] != unit[0]["group"], len(annex[k])))
        annex[k].append(unit)
    mandatory = project.get("joint_program", {}).get("mandatory_halls", [])
    return [(h, clinics[k], annex[k], k in mandatory) for k, h in halls.items()]


def fit(row, span, t):
    """All clear areas close exactly on one shared face after wall allowance."""
    usable = span - t * len(row)
    if usable <= 0:
        return
    width = sum(r["target"] for r in row) / usable
    if not 2.8 <= width <= 7.8:
        return
    cost = 0
    for r in row:
        front = r["target"] / width
        short = 2.85 if r["kind"] in COUNTERS | {"consultation"} else 2.35
        if front < short or max(front / width, width / front) > 2.6:
            return
        cost += abs(width - front) * 0.23
    return width + t, cost


def stack(data, x, y, row, width, t, horizontal=False):
    for r in row:
        end = y + t + r["target"] / (width - t)
        bounds = [y, x, end, x + width] if horizontal else [x, y, x + width, end]
        data.append(r | {"box": bounds})
        y = end


def distribute(units, count, rng):
    if count <= 0 or not units or count > len(units):
        return
    result = [[] for _ in range(count)]
    rng.shuffle(units)

    def weight(row):
        return sum(r["target"] for r in row)

    for unit in sorted(units, key=weight, reverse=True):
        idx = min(range(count), key=lambda i: weight(result[i]))
        result[idx].extend(unit)
    # Keep service pairs intact when moving all counter-containing runs forward.
    return result


def compose(h, sides, rows, cap, d, inner, split, dual, link, index, end=None):
    t = inner
    clear = (h["target"] + (end["target"] if end else 0)) / (d - t * (2 if end else 1))
    length = h["target"] / clear + t
    if end and (not 2.95 <= d - length - t <= 7.8 or not (link or cap or rows)):
        return
    if clear < 3.26 or clear > 10.5 or int((length - t - 3) / 0.68) < max(1, h.get("minimum_seats", 0)):
        return
    output = []
    cost = 0
    x = 0
    front = 3.6
    count = 0

    def passage(rect, name="工作通廊"):
        nonlocal count
        count += 1
        output.append(corridor(f"M{index}_{count}", rect, name))

    def wing(row):
        nonlocal cost, x
        size = fit(row, d, t)
        if not size:
            return False
        w, p = size
        stack(output, x, front, row, w, t)
        x += w
        cost += p
        return True

    # Compose variable runs. A service aisle can serve one or two support flanks.
    left, right = rows[:split], rows[split:]

    def supports(bank, reverse):
        nonlocal x
        for i, row in enumerate(bank):
            ix = i if reverse else len(bank) - 1 - i
            if ix % 2 == 0 and not reverse:
                passage([x, front, x + 2.95, front + d])
                x += 2.95
            if not wing(row):
                return False
            if ix % 2 == 0 and reverse:
                passage([x, front, x + 2.95, front + d])
                x += 2.95
        return True

    # Reverse left: the first (nearest) column must face a real aisle.
    if not supports(left, True):
        return
    turned = []
    for i, side in enumerate(sides):
        if i:
            output.append(h | {"box": [x, front, x + clear + t, front + length], "through": True})
            if end:
                output.append(
                    end | {"via": h["id"], "box": [x, front + length, x + clear + t, front + d]}
                )
            x += clear + t
        if not side:
            continue
        if end and len(side) >= 2:
            size = fit(side, d, t)
            if not size or length - (d - sum(r["target"] / (size[0] - t) + t for r in side[-2:])) < 3.02:
                return
        if end:
            turned.append(side[-1]["id"])
        if not wing([r | {"via": h["id"]} for r in side]):
            return
    if not supports(right, False):
        return
    passage([0, 0, x, front], "公共门厅")
    next(r for r in output if r["id"] == h["id"])["via"] = output[-1]["id"]
    y = front + d
    if link or cap or end:
        passage([0, y, x, y + 3.0], "联络廊")
        for r in output:
            if r["id"] in turned:
                r["via"] = output[-1]["id"]
        y += 3.0
    if cap:
        size = fit(cap, x, t)
        if not size:
            return
        w, p = size
        stack(output, y, 0, cap, w, t, True)
        cost += p
        y += w
    return Block(output, x, y, h["group"], cost + abs(x - y) * 0.4 + (0 if dual else 0.8))


def options(program, index, seed, inner):
    """A failed depth request triggers another split, including single-sided waiting."""
    hall, clinical, ancillary, mandatory = program
    rng = Random(seed + index * 291)
    n = len(clinical)
    pool = {}
    if not n:
        return []
    for attempt in range(200):
        rest = list(ancillary)
        members = clinical[:]
        if not mandatory and n >= 5:
            for _ in range(rng.choice([0, 0, 1, 2, min(4, n - 3)])):
                rest.append([members.pop()])
        end = None
        if not mandatory and attempt % 4 == 1 and len(members) >= 5:
            end = members.pop()
        middle = len(members) // 2
        sides = [members[:middle], members[middle:]]
        if len(sides[1]) > len(sides[0]) and not mandatory:
            nurse = next((u for u in rest if len(u) == 1 and u[0]["kind"] == "nurse_station"), None)
            if nurse and rng.random() < 0.7:
                rest.remove(nurse)
                sides[0] = nurse + sides[0]
        if not end and len(members) <= 4 and rng.random() < 0.4:
            sides = [sides[0] + sides[1], []]
        target = max(len(s) for s in sides)
        d = max(8.2, min(17.6, target * rng.choice([3.36, 3.65, 3.96, 4.28, 4.68, 5.08])))
        if mandatory and target <= 3:
            d = max(d, 9.4)
        if not all(fit(s, d, inner) for s in sides if s):
            continue
        rng.shuffle(rest)
        rest.sort(key=lambda u: (not any(r["kind"] in COUNTERS for r in u), u[0]["kind"] in STAFF))
        cap = []
        if len(rest) >= 7 and attempt % 3:
            while rest and sum(r["target"] for r in cap) < rng.choice([74, 94, 110]):
                cap.extend(rest.pop())
        net = sum(r["target"] for u in rest for r in u)
        number = max(1, ceil(net / (d * rng.choice([4.1, 5.0, 5.8]))))
        banks = distribute(rest, number, rng)
        if not banks:
            if rest:
                continue
            banks = []
        split = rng.randrange(len(banks) + 1)
        dual = bool(split and split < len(banks))
        link = bool(dual and rng.random() < 0.65)
        block = compose(hall, sides, banks, cap, d, inner, split, dual, link, index, end)
        if block:
            key = round(block.width / 2), round(block.depth / 2), len(members), dual, bool(end)
            if key not in pool or pool[key].cost > block.cost:
                pool[key] = block
    return sorted(pool.values(), key=lambda z: z.cost)
