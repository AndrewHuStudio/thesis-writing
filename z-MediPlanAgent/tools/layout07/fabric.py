"""Synthesize local geometry around a street. Dimensions in metres, coordinates rounded to mm."""

from dataclasses import dataclass, field
from functools import lru_cache

from shapely import box
from .units import PRIOR, build_unit
from .section import section
from .assembly import turn
from .districts import Districts
from tools.layout_network.program import Unsupported


@dataclass
class Fabric:
    zoning: Districts
    shapes: dict = field(default_factory=dict)
    names: dict = field(default_factory=dict)
    edges: set = field(default_factory=set)
    exits: dict = field(default_factory=dict)
    modes: dict = field(default_factory=dict)
    facade: dict = field(default_factory=dict)
    log: dict = field(default_factory=dict)

    def connect(self, a, b):
        self.edges.add(tuple(sorted((a, b))))

    def put(self, key, bounds, name=None):
        if key in self.shapes:
            raise Unsupported("Repeated slot " + key)
        self.shapes[key] = box(*(round(x, 3) for x in bounds))
        if name:
            self.names[key] = name

    def attach(self, r, bounds, host):
        self.put(r.id, bounds)
        self.connect(host, r.node)

    def exit(self, role, x, y, width, length, sign, host):
        identifier = self.zoning.roles[role]["id"]
        key = identifier.split(":")[1]
        self.put(
            key,
            (x - width / 2, y, x + width / 2, y + sign * length),
            {"patient": "门诊入口", "staff": "医护入口", "logistics": "后勤入口"}[role],
        )
        self.connect(key, host)
        self.exits[identifier] = [[round(x + d, 3), round(y + sign * length, 3)] for d in (-0.9, 0.9)]


def frontage(rows, d):
    return sum(round(r.area / d, 3) for r in rows)


def reception(zoning, reverse):
    # Keep the pharmacy interface intact, then choose a cut among remaining whole bundles.
    rows = sorted(
        zoning.plaza, key=lambda r: (r.kind != "registration", r.kind == "pharmacy", r.node, r.id)
    )
    choices = [
        i
        for i in range(len(rows) + 1)
        if not i or i == len(rows) or rows[i - 1].kind == "registration" and rows[i].kind != "registration"
    ]
    cut = min(choices, key=lambda i: abs(frontage(rows[:i], 5) - frontage(rows[i:], 5)))
    sides = [rows[:cut][::-1], rows[cut:]]
    return sides[::-1] if reverse else sides


@lru_cache(512)
def local(hall, members, mode, depth):
    # A service zone can share administrative membership with several other zones.
    from dataclasses import replace

    return build_unit(replace(hall, group=hall.node), list(members), mode, depth, 2.6, PRIOR)


def wing(pod, preference, depth):
    if pod.mandatory and preference == "bypass":
        preference = "gate"
    if preference != "bypass":
        return section(pod.hall, tuple(pod.members), preference, depth)
    return local(pod.hall, tuple(pod.members), preference, depth)


def load_bank(f, bank, span, host, depth, y, sign, offset):
    cur = offset
    for r in bank:
        end = round(cur + sign * round(r.area / depth, 3), 3)
        if abs(end - cur) < 1.75 or max(abs(end), abs(cur)) > span + 0.001:
            raise Unsupported("Frontage insufficient")
        f.attach(r, (cur, y, end, y + depth), host)
        cur = end


def gallery(f, top, left, right, stations):
    """Aggregate shared rear services along a separate controlled edge."""
    staff = "staff" in f.zoning.roles
    logistics = "logistics" in f.zoning.roles
    rooms = sorted(f.zoning.back, key=lambda r: (r.kind == "waste_handling", r.group, r.kind, r.id))
    depth = 5
    width = frontage(rooms, depth)
    extra = 3.6 * (int(staff) + int(logistics))
    mid = (left + right) / 2
    start = round(mid - (width + extra) / 2, 3)
    end = round(start + width + extra, 3)
    y = round(top + 2.8, 3)
    f.put("returnway", (min(start, left), top, max(end, right), y), "后勤廊")
    for key in stations:
        f.connect("returnway", key)

    # Insert entries at weighted medians of the served frontage, keeping waste at the outer end.
    def split_for(target):
        return min(range(len(rooms) + 1), key=lambda i: abs(frontage(rooms[:i], depth) - target))

    entries = {}
    if staff:
        entries.setdefault(split_for(width * (0.32 if logistics else 0.5)), []).append("staff")
    if logistics:
        entries.setdefault(split_for(width * 0.77), []).append("logistics")
    x = start
    for i in range(len(rooms) + 1):
        for role in entries.get(i, []):
            f.exit(role, x + 1.8, y, 3.6, depth, 1, "returnway")
            x = round(x + 3.6, 3)
        if i < len(rooms):
            r = rooms[i]
            x1 = round(x + r.area / depth, 3)
            f.attach(r, (x, y, x1, y + depth), "returnway")
            x = x1


def weave(zoning, order, split, modes, depth, gap, flip, rear, lateral=0):
    """Insert actual local envelopes, plus the front functions in a gap between opposite wings."""
    f = Fabric(zoning)
    south = []
    north = []
    arms = []
    for j, i in enumerate(order):
        p = zoning.pods[i]
        u = wing(p, modes[i], depth)
        if j < split:
            north.append(u)
        elif j < split + lateral:
            arms.append(u)
        else:
            south.append(u)
        f.modes[u.key] = u.mode
    front = reception(zoning, flip)
    limits = [round(frontage(rooms, 5) + 2.4, 3) for rooms in front]
    # Choose which side of the entrance can take each opposing clinic.
    lower = []
    for u in south:
        j = int(limits[1] < limits[0])
        sign = 1 if j else -1
        lower.append((u, sign * (limits[j] + gap + u.width / 2)))
        limits[j] += gap + u.width
    span = sum(u.width for u in north) + gap * (len(north) - 1)
    center = round((limits[1] - limits[0]) / 2, 3)
    left = round(center - span / 2, 3)
    height = round(3.8 + min(1.6, len(order) * 0.2), 3)
    right = round(left + span, 3)
    edges = (min(left, -limits[0]), max(right, limits[1]))
    f.put("street", (edges[0], 0, edges[1], height), "门诊街")
    f.exit("patient", 0, 0, 4.8, 5 if zoning.plaza else 3.6, -1, "street")
    for j, bank in enumerate(front):
        s = 1 if j else -1
        load_bank(f, bank, limits[j], "street", 5, -5, s, s * 2.4)
    cursor = left
    ends = []
    for u in north:
        ends.append((u, cursor + u.width / 2))
        cursor = round(cursor + u.width + gap, 3)
    top = round(height + max(u.length for u in north), 3)
    stations = []
    for sign, blocks in ((1, ends), (-1, lower)):
        for u, x in blocks:
            width, length = u.width, u.length
            origin = (x - sign * width / 2, height if sign == 1 else 0)
            local_key = "branch_" + u.key
            key = "pod" + str(next(i for i, p in enumerate(zoning.pods) if p.hall.node == u.key))
            f.names[key] = "区廊"
            if u.mode == "team":
                f.names["work_" + u.key] = "医护前室"
            f.facade[u.key] = [sign, round(x, 3), round(width, 3), length]
            rename = {"main": "street", local_key: key}
            for k, rect in u.rects.items():
                b = turn(rect, origin, (0, sign)).bounds
                if k == local_key and sign == 1 and rear:
                    b = (*b[:3], top)
                    stations.append(key)
                f.put(rename.get(k, k), b)
            for a, b in u.links:
                f.connect(rename.get(a, a), rename.get(b, b))
    if rear:
        gallery(f, top, left, right, stations)
    for i, u in enumerate(arms):
        # Use the side with the larger unoccupied return. Side wings cannot cross the gallery.
        sign = 1 if i == int(flip) else -1
        edge = edges[int(sign == 1)]
        origin = (edge, round((height + sign * u.width) / 2, 3))
        local_key = "branch_" + u.key
        key = "pod" + str(order[split + i])
        f.names[key] = "区廊"
        if u.mode == "team":
            f.names["work_" + u.key] = "医护前室"
        f.facade[u.key] = [sign * 2, edge, u.width, u.length]
        rename = {"main": "street", local_key: key}
        for k, rect in u.rects.items():
            f.put(rename.get(k, k), turn(rect, origin, (sign, 0)).bounds)
        for a, b in u.links:
            f.connect(rename.get(a, a), rename.get(b, b))
    f.log = dict(
        order=list(order), split=split, depth=depth, gap=gap, flip=flip, rear=rear, lateral=lateral
    )
    return f
