"""Service-specific geometry. All sizes below refer to planning axes in metres."""

from collections import defaultdict

from tools.layout12.compose import passage
from tools.layout14.city import move
from tools.layout15.city import assemble as compact
from tools.layout15.city import centre
from tools.layout15.links import prefer_connected
from tools.layout15.partition import room, snap, strip, ward


class Blocks:
    def __init__(self, c):
        self.c = c
        self.parts = defaultdict(list)
        self.depts = defaultdict(list)
        for item in c["schedule"]:
            self.parts[item["sector"]].append(item)
            self.depts[item["group"]].append(item)
        self.rows = []
        self.pins = []
        self.racks = []

    def lane(self, key, name, box, back=False, lobby=False):
        r = passage(key, name, box, "lobby" if lobby else "corridor", "back" if back else "public")
        if lobby:
            r.update(axis=1, sign=1)
        self.rows.append(r)

    def bank(self, sector, box, via, *, vertical=False, back=False):
        x, y, u, v = box
        length, depth = (v - y, u - x) if vertical else (u - x, v - y)
        tasks = self.parts[sector]
        cost, parts = strip(tasks, length, [depth])
        if not parts:
            raise ValueError(f"Frontage {sector}: {length:.2f} x {depth:.2f}")
        self.racks.append({"sector": sector, "loss": round(cost, 4), "bounds": list(box), "access": via})
        for task, (width, _) in zip(tasks, parts, strict=True):
            end = (x, y, u, y + width) if vertical else (x, y, x + width, v)
            self.rows.append(room(task, end, via, back))
            if vertical:
                y += width
            else:
                x += width

    def columns(self, xs, ys):
        self.pins.extend((round(x, 6), round(y, 6)) for x in xs for y in ys)


def west(b, tier):
    # Ambulance hall with two treatment faces. A dedicated transfer lane leads directly to CT.
    c = b.c
    span = [17.55 if c["load"] >= 14 and not c["acute"] else 18.6, 20.4, 24.6, 27.9, 30.6][tier]
    lines = [-span, -span * 0.67, -span * 0.34, 0]
    if c["acute"]:
        b.lane("urgent:door", "急诊接诊厅", (-span, 6.3, -4.8, 10.5))
        b.lane("urgent:route", "急诊转运", (-4.8, 0, 0, 16.8))
        b.bank("urgent", (-span, 0, -4.8, 6.3), "urgent:door")
        b.bank("rescue", (-span + 2.85, 10.5, -4.8, 16.8), "urgent:door")
        b.columns(lines, [0, 6.3, 16.8])
    if c["acute"] or c["imaging"]:
        start = 10.5 if c["acute"] else 16.8
        b.lane(
            "west:back", "医技工作通道", (-span, start, -span + 2.85, 33.6 if c["imaging"] else 16.8), True
        )
    if c["imaging"]:
        b.lane("diagnostic", "影像候检厅", (-span + 2.85, 23.1, 0, 27.3))
        b.lane("imaging:link", "检查接驳", (-4.8, 16.8, 0, 23.1))
        b.bank("scanners", (-span + 2.85, 27.3, 0, 33.6), "diagnostic")
        b.bank("control", (-span + 2.85, 16.8, -4.8, 23.1), "diagnostic")
        b.columns(lines, [16.8, 23.1, 33.6])
    return span


def east(b, start, tier):
    # A public sampling face and a restricted technical face share the specimen counter.
    c = b.c
    end = start + [19.8, 19.8, 20.4, 21, 21][tier]
    if c["inpatient"]:
        b.lane("transfer:door", "住院联系厅", (start, 6.3, end, 10.5))
        b.bank("admit", (start, 0, end, 6.3), "transfer:door")
        b.bank("transfer", (start, 10.5, end, 16.8), "transfer:door")
        b.columns([start, start + 6.6, end - 6.6, end], [0, 6.3, 16.8])
    if c["lab"]:
        b.lane("sample:wait", "采血等候", (start, 16.8, start + 4.8, 33.6))
        b.lane("lab:access", "检验收发", (start + 4.8, 16.8, start + 10.2, 19.2), True)
        b.bank("sampling", (start + 4.8, 19.2, start + 10.2, 33.6), "sample:wait", vertical=True)
        b.lane("lab:back", "检验工作廊", (start + 10.2, 16.8, start + 13.2, 33.6), True)
        b.lane("lab:relay", "标本转运", (start + 13.2, 16.8, end, 19.2), True)
        b.bank("bench", (start + 13.2, 19.2, end, 33.6), "lab:back", vertical=True, back=True)
        b.columns([start, start + 10.2, end], [16.8, 25.2, 33.6])
    if b.parts["support"]:
        low = 10.5 if c["load"] >= 70 else 13.2
        if not c["lab"] and not c["inpatient"]:
            end = start
        b.lane("ops:back", "后勤专廊", (end, low, end + 3, 33.6), True)
        b.bank("support", (end + 3, low, end + 8.1, 33.6), "ops:back", vertical=True, back=True)
        b.columns([end, end + 8.1], [low, (low + 16.8) / 2, 25.2, 33.6] if low < 10 else [low, 23.4, 33.6])
    return end


def public(b, w, org):
    # Two transverse frontages face different public nodes. Garden(s) occupy the residual void.
    c = b.c
    height = snap(max(6.9, min(9, 6 + c["load"] * 0.042)))
    front, pins = centre(c, b.parts, w, height)
    b.rows.extend(front)
    b.pins.extend(pins)
    width = 2 * w
    a = 5.4
    d = width - a
    b.lane("west:walk", "医技街", (0, 0, a, 33.6))
    b.lane("east:walk", "生活服务街", (d, 0, width, 33.6))
    bottom, top = ("family", "central") if org["families_at_entry"] else ("central", "family")
    # Centre service panels must face an uninterrupted corridor, independent of lobby split.
    b.lane("forum", "综合服务廊", (a, 0, d, 3.75))
    b.bank(bottom, (a, 3.75, d, 8.85), "forum")
    b.bank(top, (a, 28.2, d, 33.6), "north:node")
    if org["bridge"]:
        y = 14.1 if org["form"] == "bridge" else 18
        b.lane("garden:walk", "庭院连桥", (a, y, d, y + 3.9))
        b.columns([a, a + (d - a) / 3, d - (d - a) / 3, d], [y, y + 3.9])
    if org["form"] == "court":
        b.lane("garden:side", "内庭步廊", (w - 1.8, 8.85, w + 1.8, 28.2))
        b.lane("garden:foot", "南庭廊", (a, 8.85, w - 1.8, 12.45))
        b.lane("garden:head", "北庭廊", (w + 1.8, 24.6, d, 28.2))
        b.columns([w - 1.8], [8.85, 17.4, 28.2])
    b.columns([0, a, d, width], [0, 8.85, 16.8, 24.6, 33.6])
    b.columns([w], [3.75, 8.85, 28.2, 33.6])


def clinics(b, w, org):
    names = org["clinical_order"]
    if org["form"] == "cross" and len(names) >= 2:
        for i, g in enumerate(names[:2]):
            x = -w if not i else 2 * w
            key = "porch" + str(i)
            b.lane(key, "门诊前厅", (x, -4.65, x + w, 0))
            b.columns([x, x + w / 2, x + w], [-4.65, 0])
            items, posts = ward(g, b.depts[g], w, False)
            # Both local doors face the public entrance, with rear service along the outer facade.
            if i == 0:
                rows, pins = move(items, posts, x + w, -4.65, turn=2)
            else:
                rows, pins = move(items, posts, x, -4.65, flip=True)
            b.rows.extend(rows)
            b.pins.extend(pins)
        names = names[2:]
    n = len(names)
    # Central transfer node over the courtyard, local landings outside each flank.
    start = -((n - 1) // 2)
    if n % 2 and org["form"] in ("bridge", "twin"):
        start += 1
    if n == 1:
        start = 0
    ymax = 40.2
    upper = [r for r in b.rows if r.get("via") == "north:node"]
    cut = min((r["box"][2] for r in upper), key=lambda x: abs(x - w))
    for r in upper:
        if r["box"][0] >= cut - 1e-5:
            r["via"] = "north:link"
    b.lane("north:node", "分区服务厅", (0, 33.6, cut, ymax), lobby=True)
    b.lane("north:link", "门诊接驳厅", (cut, 33.6, 2 * w, ymax))
    b.columns([0, w * 0.5, w, w * 1.5, 2 * w], [33.6, ymax])
    parts = []
    for j, g in enumerate(names):
        index = start + j
        x = w * index
        y = ymax
        if index < 0 or index > 1:
            key = "node" + str(index)
            deep = (abs(index) % 2 == 0) == (index < 0)
            lo = 33.6 if deep else 35.7
            y = 40.2 if deep else 39.9
            b.lane(key, "分区候诊厅" if deep else "诊区支街", (x, lo, x + w, y), lobby=deep)
            b.columns([x, x + w * 0.5, x + w], [lo, y])
        variant = g in org["internal"]
        items, posts = ward(g, b.depts[g], w, variant)
        rows, pins = move(items, posts, x, y)
        parts.append((index, 1, rows, pins))
    if not parts:
        return
    if b.c["inferred"] and len(parts) > 1:
        parts = synchronize(b, parts, w)
    for rows, pins in prefer_connected(parts, w):
        b.rows.extend(rows)
        b.pins.extend(pins)


def assemble(c, org, pitch):
    if c["compact"]:
        rows, pins = compact(c, pitch, "bay" if org["internal"] else "fold")
        return rows, pins, []
    b = Blocks(c)
    n = c["load"]
    tier = sum(n >= cut for cut in (25, 40, 55, 88))
    w = 2 * pitch
    public(b, w, org)
    west(b, tier)
    east(b, 2 * w, tier)
    clinics(b, w, org)
    if (
        not (c["acute"] or c["inpatient"] or b.parts["support"])
        and not org["bridge"]
        and org["form"] != "court"
    ):
        # No lower clinical wings. Compress the garden and shorten both approach galleries.
        for r in b.rows:
            for j in (1, 3):
                if r["box"][j] >= 16.8:
                    r["box"][j] = round(r["box"][j] - 13.5, 6)
            if r["kind"] == "lobby":
                x, y, u, v = r["box"]
                r["target"] = round((u - x - 0.16) * (v - y - 0.16), 5)
        b.pins = [(x, y - 13.5 if y >= 16.8 else y) for x, y in b.pins]
    pins = []
    for x, y in b.pins:
        # Locate each nominal bay line on the nearest partition of the active face.
        for r in b.rows:
            if r.get("sector") not in {"urgent", "admit", "sampling", "central", "family", "control"}:
                continue
            u, v, i, j = r["box"]
            if r["sector"] == "sampling" and min(abs(x - u), abs(x - i)) < 0.001 and v < y < j:
                y = min((v, j), key=lambda z: abs(z - y))
                break
            if min(abs(y - j), abs(y - v)) < 0.001 and u < x < i:
                x = min((u, i), key=lambda z: abs(z - x))
                break
        if not any(abs(x - u) < 1.65 and abs(y - v) < 1.65 for u, v in pins):
            pins.append((x, y))
    rows = b.rows
    if org["service_edge"] == "east":
        rows, pins = move(rows, pins, 2 * w, 0, turn=2, flip=True)
    return rows, pins, b.racks


def synchronize(b, parts, w):
    # Unequal inferred loads otherwise break the service chain. Span a short difference
    # with a wider turning bay; give a longer difference to the local entrance gallery.
    def rail(rows):
        return next(r for r in rows if r["id"].endswith(":rail"))

    target = max(rail(rows)["box"][1] for _, _, rows, _ in parts)
    connected = []
    for index, sign, rows, pins in parts:
        y = rail(rows)["box"][1]
        delta = round(target - y, 6)
        if delta >= 2.4:
            base = min(r["box"][1] for r in rows)
            b.lane("landing" + str(index), "诊前廊", (index * w, base, (index + 1) * w, base + delta))
            rows, pins = move(rows, pins, 0, delta)
        elif delta > 0.85:
            shift = delta - 0.6
            for r in rows:
                if r.get("sector") == "rear":
                    r["box"][1] += shift
                if r.get("sector") == "rear" or r["id"].endswith(":rail"):
                    r["box"][3] += shift
            pins = [(x, z + shift if z > y + 0.1 else z) for x, z in pins]
        connected.append((index, sign, rows, pins))
    return connected
