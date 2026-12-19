"""Continuous docking along existing passage edges, with local quarter-turn frames."""

from dataclasses import dataclass

from tools.layout12.compose import passage
from tools.layout14.city import move

DIR = ((1, 0), (0, 1), (-1, 0), (0, -1))
W = 4.2


@dataclass(frozen=True, slots=True)
class Pose:
    key: str
    x: float
    y: float
    axis: int
    sign: int
    reach: float
    host: str
    distance: float
    chain: int
    garden: float = 0.0

    def pt(self, x, y):
        a, b = DIR[self.axis]
        return round(self.x + x * a - y * b * self.sign, 5), round(self.y + x * b + y * a * self.sign, 5)

    def rect(self, x, y, u, v):
        a, b = self.pt(x, y)
        c, d = self.pt(u, v)
        return min(a, c), min(b, d), max(a, c), max(b, d)

    def boxes(self, unit):
        if self.key == "entry":
            return (self.rect(0, -unit.depth, unit.length, 0),)
        body = self.rect(0, 0, unit.length, unit.depth)
        if self.garden:
            # Reserve the void as well as the two lateral galleries. No later infill.
            return body, self.rect(0, -self.garden - W, unit.length, 0)
        if self.reach < 0:
            return (body,)
        return body, self.rect(-self.reach, -W, unit.length, 0)

    def endpoints(self, unit):
        if self.reach < 0:
            return []
        dist = self.distance
        extent = unit.length
        if self.key == "entry":
            yield self.pt(0, -W / 2), (self.axis + 2) % 4, 7
        yield self.pt(extent, -W / 2), self.axis, dist + extent / 2
        # Turn around either external corner of a public face without extruding the street.
        for x in (-W / 2, extent + W / 2):
            for j in (-1, 1):
                yield self.pt(x, -W if j > 0 else 0), (self.axis + self.sign * j) % 4, dist + extent / 2
        if self.garden:
            return
        side = 1 if self.key == "entry" else -1
        y = 0 if side == 1 else -W
        for x in (W / 2, extent - W / 2):
            yield self.pt(x, y), (self.axis + self.sign * side) % 4, dist + abs(x - extent / 2)

    def faces(self, unit):
        if self.reach < 0 or self.garden:
            return
        side = 1 if self.key == "entry" else -1
        y = 0 if side == 1 else -W
        for sense, x in [(1, 0), (-1, unit.length)]:
            yield self.pt(x, y), (self.axis + (2 if sense < 0 else 0)) % 4, side * sense * self.sign

    def materialize(self, unit, shared):
        rows = [dict(r, box=list(r["box"])) for r in unit.rows]
        pins = list(unit.pins)
        if self.key != "entry":
            if self.reach >= 0:
                name = {
                    "service": "公共服务廊",
                    "clinic": "诊区支街",
                    "inpatient": "检验接驳",
                    "acute": "医技街",
                }[unit.kind]
                rows.append(passage("walk:" + self.key, name, (-self.reach, -W, unit.length, 0)))
                # Open bays at joints, regular supports along the exposed face.
                count = max(1, round(unit.length / 8.4))
                for i in range(count + 1):
                    pins.append((unit.length * i / count, -W))
                if self.garden:
                    for i, x in enumerate((0, unit.length - 3.6)):
                        rows.append(
                            passage(
                                f"cloister:{self.key}:{i}", "采光庭廊", (x, -W - self.garden, x + 3.6, -W)
                            )
                        )
                        pins.extend([(x, -W - self.garden / 2), (x + 3.6, -W - self.garden / 2)])
                if self.reach > 0:
                    pins.extend([(-self.reach, -W), (-self.reach, 0)])
            elif unit.kind == "service":
                for r in rows:
                    r["via"] = shared
        return move(rows, pins, self.x, self.y, self.axis, self.sign < 0)


def seed_pose(turn):
    _a, _b = DIR[turn]
    return Pose("entry", 0, 0, turn, 1, 0, "", 0, 0)


def attachments(prev, old, new, go_long=False, garden=0.0):
    if prev.reach < 0:
        return
    if old.length >= new.length - 1e-6 and not (prev.key == "entry" and new.apron):
        for pt, turn, sign in prev.faces(old):
            yield Pose(
                new.name,
                *pt,
                turn,
                sign,
                -1,
                prev.key,
                prev.distance + abs(old.length - new.length) / 2,
                prev.chain,
            )
    if garden and old.length >= new.length and new.length > 14:
        for pt, axis, sign in prev.faces(old):
            a, b = DIR[axis]
            x, y = pt[0] - b * sign * (garden + W), pt[1] + a * sign * (garden + W)
            yield Pose(
                new.name,
                round(x, 5),
                round(y, 5),
                axis,
                sign,
                0,
                prev.key,
                prev.distance + garden + W + new.length * 0.5,
                prev.chain + 1,
                garden,
            )
    for pt, turn, distance in prev.endpoints(old):
        a, b = DIR[turn]
        for sign in (1, -1):
            for lead in (0, W) if go_long else (0,):
                x = pt[0] + lead * a - b * W * 0.5 * sign
                y = pt[1] + lead * b + a * W * 0.5 * sign
                yield Pose(
                    new.name,
                    round(x, 5),
                    round(y, 5),
                    turn,
                    sign,
                    lead,
                    prev.key,
                    distance + lead + new.length / 2,
                    prev.chain + 1,
                )
