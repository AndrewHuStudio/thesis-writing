"""Necessary contact lengths under single-box, corner-post construction."""
from collections import Counter, defaultdict

from .fabric import DOOR_WIDTH, opening_lengths


# These limits bound proof work only. Incomplete checks leave search unchanged.
MAX_CONTACTS = 16
MAX_NODES = 20_000


def _area_bound(room, contacts, budget):
    """Minimise the area of four walls packed with relaxed contact intervals.

    A neighbour occupies its full projected width unless it extends past a
    corner. Two neighbours extending past the same corner on perpendicular
    sides would overlap. Allow up to two discounts per wall and four in all,
    even when their corner choices would not actually be compatible.
    """
    contacts.sort(key=lambda item: item[0] - item[1], reverse=True)
    side = room.min_side
    # Putting all full widths on one wall is a witness for this relaxation.
    best = side * max(side, sum(full for full, _ in contacts))
    seen = set()

    def pack(index, walls):
        nonlocal best
        # Opposite walls form sorted pairs. Swapping axes or reversing a pair
        # preserves the area bound and the remaining overhang allowance.
        x, y = max(side, walls[1][0]), max(side, walls[3][0])
        if x * y >= best or best <= room.maximum or len(seen) >= budget:
            return
        key = (index, walls)
        if key in seen:
            return
        seen.add(key)
        if index == len(contacts):
            best = x * y
            return

        free = 4 - sum(used for _, used in walls)
        # Spend remaining discounts on the largest savings, ignoring the wall
        # assignments. For area < best, the largest possible perimeter occurs
        # with one dimension at its lower bound (convexity of t + A/t).
        demand = sum(length for length, _ in walls)
        demand += sum(short if i < free else full
                      for i, (full, short) in enumerate(contacts[index:]))
        if demand > 2 * max(x + (best - 1) // x, y + (best - 1) // y):
            return

        full, short = contacts[index]
        for discount in (1, 0):
            if discount and (not free or full == short):
                continue
            for j, (length, used) in enumerate(walls):
                if discount and used == 2:
                    continue
                if j % 2 and walls[j - 1] == walls[j]:
                    continue
                if j >= 2 and walls[:2] == walls[2:]:
                    continue
                trial = list(walls)
                trial[j] = (length + (short if discount else full), used + discount)
                a, b = tuple(sorted(trial[:2])), tuple(sorted(trial[2:]))
                pack(index + 1, min(a, b) + max(a, b))

    pack(0, ((0, 0),) * 4)
    nodes = len(seen)
    return (best if nodes < budget and best > room.maximum else None), nodes


def _neighbor_widths(problem):
    neighbors = defaultdict(dict)
    for pair, width in opening_lengths(problem).items():
        a, b = pair
        neighbors[a][b] = neighbors[b][a] = width
    return neighbors


def perimeter_shortages(problem):
    """Cheap advisory for any fan size. Ignore external doors and discount up to four corners."""
    neighbors = _neighbor_widths(problem)
    shortages = []
    for rid, room in problem.rooms.items():
        side, peers = room.min_side, neighbors[rid]
        if not side or not peers or side ** 2 > room.maximum:
            continue
        extra = sorted((max(0, (problem.rooms[key].min_side or 0) - width)
                        for key, width in peers.items()), reverse=True)
        # A contact shorter than the neighbour's projection requires crossing a corner.
        # For dimensions x,y >= side, xy >= side * (x+y-side).
        perimeter = sum(peers.values()) + sum(extra[4:])
        lower = side * ((perimeter + 1) // 2 - side)
        if lower > room.maximum:
            shortages.append(dict(room=rid, neighbors=len(peers), min_perimeter_mm=perimeter,
                                  area_lower_m2=lower / 1_000_000,
                                  max_area_m2=float(room.maximum / 1_000_000)))
    return shortages


def contact_shortage(problem):
    """Report only proven area shortages for the rectangular Layout representation."""
    neighbors = _neighbor_widths(problem)
    entrances = Counter(entry["room"] for entry in problem.entries)
    budget = MAX_NODES
    for rid, room in problem.rooms.items():
        peers = neighbors[rid]
        count = entrances[rid]
        if not peers or len(peers) + count > MAX_CONTACTS or not budget:
            continue
        if not room.min_side or room.min_side ** 2 > room.maximum:
            continue
        if any(not problem.rooms[key].min_side for key in peers):
            continue
        contacts = [(max(width, problem.rooms[key].min_side), width)
                    for key, width in peers.items()]
        if count:
            # At least one exposed interval has a post at both ends. Other
            # exterior doors may share that interval and its endpoint margins.
            span = DOOR_WIDTH + 2 * ((problem.column_size + 1) // 2 + 1)
            contacts.append((span, span))
            contacts.extend([(DOOR_WIDTH, DOOR_WIDTH)] * (count - 1))
        bound, nodes = _area_bound(room, contacts, budget)
        budget -= nodes
        if bound is not None:
            return dict(code="rectangle_face_capacity", owner="Topology",
                        scope="single_axis_aligned_box_corner_posts", room=rid,
                        neighbors=sorted(peers), interface_count=len(peers), entrance_count=count,
                        min_side_mm=room.min_side, column_size_mm=problem.column_size,
                        opening_mm=sorted({short for _, short in contacts}),
                        area_lower_m2=bound / 1_000_000, max_area_m2=float(room.maximum / 1_000_000),
                        explanation="仅限每房一个轴对齐矩形、房角设柱的当前求解方式。邻房接面至少占其短边，"
                                    "跨角时可缩至开口所需长度，每侧最多两处、全房最多四处。"
                                    "计入外门后，四面分配的面积下界超过本房上限，需复核整体接面。")
    return None
