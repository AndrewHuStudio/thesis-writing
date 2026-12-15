"""Terminal wings. Orient banks from fixed core faces and their shared transit nodes."""

from shapely import box, union_all
from .program import Unsupported, only, main_piece, snap
from .rails import subset


def even_strip(p, keys, left, right, face, sign=1, vertical=False):
    small = set()
    margin = p.d * (1.06 if vertical else 1.02)
    for _ in keys:
        height = p.cost(keys - small) / (right - left - len(small) * margin)
        add = {k for k in keys if p.A[k] < margin * height}
        if not add - small:
            break
        small |= add
    for k in p.seq(keys):
        width = margin if k in small else p.A[k] / height
        back = face + sign * p.A[k] / width
        if vertical:
            p.put(k, box(face, left, back, left + width))
        else:
            p.put(k, box(left, face, left + width, back))
        left += width


def imaging(p):
    gate = only(p.near(p.links) - {p.outer, p.street}, "pendant interface")
    upper = only(p.near(gate) - {p.links}, "branch spine")
    cross = p.near(upper) - {gate}
    lower = only(set.intersection(*(p.near(k) for k in cross)) - {upper}, "return path")
    first, last = sorted(p.near(upper, p.K), key=lambda k: p.bounds(k)[0])
    west, east = p.bounds(first), p.bounds(last)
    x = west[2] - 1.5 * p.d
    end = east[2]
    top = west[3]
    side = max(y for a, y in p.shell.exterior.coords if a < x and y < p.anchors[p.links][1])
    if side <= top:
        raise Unsupported("side projection")
    finish = side - p.A[lower] / (end - x)
    p.rect(lower, x, finish, end, side)
    p.foothold = lower
    # A short tap serves a recessed lift without demanding identical core levels.
    stub = 2 * p.d
    front = top + (p.A[upper] - (top - east[3]) * stub) / (end - x)
    p.put(upper, union_all([box(x, top, end, front), box(end - stub, east[3], end, top)]))
    depth = finish - front
    empty = only((k for k in cross if not p.leaves(k)), "empty cross passage")
    nested = only((k for k in cross if any(len(p.packs[j]) > 1 for j in p.leaves(k))), "cap branch")
    other = only(cross - {empty, nested}, "side passage")
    border = x - p.A[nested] / (side - top)
    p.rect(nested, border, top, x, side)
    keys = p.leaves(nested)
    head, tail = p.sort(keys)[:1], p.sort(keys)[1:]
    room = head[0]
    adjacent = only(p.near(room, keys), "paired control")
    single = only(keys - {room, adjacent}, "end leaf")
    face = p.shell.bounds[0]
    limit = next(b for a, b in p.shell.exterior.coords if a == face and b > top)
    width = border - face
    limit = top + p.A[room] / width
    p.rect(room, border - width, top, border, limit)
    w = border - min(a for a, b in p.shell.exterior.coords if b == side)
    p.rect(adjacent, border - w, limit, border, limit + p.A[adjacent] / w)
    start = p.bounds(adjacent)[3]
    p.rect(single, border - p.A[single] / (side - start), start, border, side)
    # Dense inner bank. Double-ended subtrees are aligned by combined area.
    all_top = p.leaves(upper)
    back = p.leaves(lower)
    twins = {j for j in back if p.packs[j] & all_top}
    simple = all_top - set().union(*(p.packs[j] for j in twins))
    head_y = max(y for a, y in p.shell.exterior.coords if west[2] <= a <= east[0] and y < top)
    size = top - head_y
    costs = {k: max(p.A[k], p.d * size) for k in simple}
    selected = subset(p, simple, (east[0] - west[2]) * size, costs)
    even_strip(p, selected, west[2], east[0], top, -1)
    pos = x
    for j in p.seq(twins):
        peers = p.packs[j] - {j}
        nxt = pos + p.weight(j) / depth
        h = p.cost(peers) / (nxt - pos)
        p.strip(p.seq(peers), pos, front, front + h)
        p.rect(j, pos, front + h, nxt, finish)
        pos = nxt
    nxt = pos + p.A[empty] / depth
    p.rect(empty, pos, front, nxt, finish)
    pos = nxt
    side_rooms = p.leaves(other)
    right = end - (p.A[other] + p.cost(side_rooms) * 1.07) / depth
    p.rect(other, right, front, right + p.A[other] / depth, finish)
    even_strip(p, side_rooms, front, finish, p.bounds(other)[2], 1, True)
    even_strip(p, back - twins, pos, right, finish, -1)
    remain = simple - selected
    even_strip(p, remain, pos, min(right, pos + p.cost(remain) / (1.6 * p.d)), front)
    wide = p.A[gate] ** 0.5
    p.rect(gate, end, top, end + wide, top + wide)
    p.log.append(dict(role="loop", spine=upper, opposite=lower, top=top, gate=gate))
    return gate, end


def transfer(p, gate, left):
    a, b, c, d = p.bounds(p.lift)
    bottom = p.shell.bounds[3]
    x, y = p.anchors[p.links]
    leaf = only(p.leaves(p.links), "transfer leaf")
    # Keep a clear return at the shared lift. The vestibule is taken from the outline.
    cap = 2 * p.d
    mouth = main_piece(p.shell & box(x, p.bounds(p.foothold)[3], left, bottom))
    desired = p.A[p.links] + p.A[leaf] + p.A[gate]
    depth = (desired - mouth.area - (a - left) * cap) / (bottom - b - cap)
    end = left + depth
    path = union_all([mouth, box(left, b, a, b + cap), box(left, b + cap, end, bottom)])
    w = p.A[leaf] ** 0.5
    p.rect(leaf, end - w, bottom - w, end, bottom)
    p.put(p.links, main_piece(snap(path - union_all([p.cells[gate], p.cells[leaf]]))))
    return end


def terminal(p, left):
    # Folded terminal access chain with a shared room and an independent rear approach.
    hub = p.outer
    bend = only(p.near(hub) - {p.links}, "return")
    turn = only(p.near(bend) - {hub}, "turn")
    rear = only(p.near(turn) - {bend}, "rear")
    common = only(p.leaves(bend) & p.leaves(hub), "two fronts")
    stub = only(p.leaves(bend) - {common}, "terminal service")
    x = p.bounds(p.lift)[2]
    right, entry = p.anchors[hub]
    base = p.base
    end = p.edge
    foot = p.bounds(p.foot)
    span = right - x
    reach = span * 0.31
    join = right - reach
    mid = join - 1.6 * p.d
    last = base + p.A[stub] / reach
    p.rect(stub, join, base, right, last)
    elbow = last + p.A[bend] / reach
    p.rect(bend, join, last, right, elbow)
    deep = base + max(
        p.cost(p.leaves(rear)) / (mid - x),
        (p.cost(p.leaves(rear)) - p.A[p.sort(p.leaves(rear))[-1]]) / (mid - x - 1.02 * p.d),
    )
    even_strip(p, p.leaves(rear), x, mid, deep, -1)
    low = deep + p.A[rear] / (mid - x)
    p.rect(rear, x, deep, mid, low)
    level = low
    p.rect(turn, mid, level - p.A[turn] / (join - mid), join, level)
    lane = right - 1.65 * p.d
    joint = elbow + p.A[common] / (lane - join)
    p.rect(common, join, elbow, lane, joint)
    bottom = p.shell.bounds[3]
    leaves = p.leaves(hub) - {common}
    weights = {k: p.weight(k) for k in leaves}
    upper_depth = (end - low) * 0.78
    narrow = {k for k in leaves if weights[k] / upper_depth < p.d}
    cap = (bottom - end) * (foot[0] - left) * 0.74
    south = narrow | subset(p, leaves - narrow, cap - sum(weights[k] for k in narrow), weights)
    south_top = end
    h = sum(weights[k] for k in south) / (foot[0] - left)
    p.chain(south, left, foot[0], south_top, south_top + h, True)
    top = low + sum(weights[k] for k in leaves - south) / (join - x)
    p.chain(leaves - south, x, join, low, top)
    # Portals to both entries and the lift must touch the contiguous hall.
    stop = entry + 1.2 * p.d
    main = union_all([box(x, top, right, end), box(lane, elbow, right, top), box(lane, end, right, stop)])
    if joint > top:
        main = main - p.cells[common]
    else:
        main = union_all([main, box(join, joint, lane, top)])
    band = (p.A[hub] - main.area) / (x - left)
    if band < p.d or end - band < p.bounds(p.lift)[3]:
        raise Unsupported(f"terminal return depth {band}")
    p.put(hub, snap(union_all([main, box(left, end - band, x, end)])))
