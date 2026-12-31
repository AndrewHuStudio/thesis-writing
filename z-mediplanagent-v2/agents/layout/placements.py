"""Translate proposed room interfaces into solver constraints and check actual contact lengths."""
from services.geometry.geometry import common, contact_direction
from services.geometry.inputs import mm


def resolve(topology, placements):
    interfaces = {frozenset((link["a"], link["b"])) for link in topology["links"]
                  if link["kind"] != "indirect"}
    seen = set()
    decisions = []
    for i, row in enumerate(placements):
        anchor, room = row["anchor"], row["room"]
        pair = frozenset((anchor, room))
        if pair not in interfaces:
            raise ValueError(f"placements[{i}] 必须选择拓扑中需要共墙的两个不同房间 ID。")
        if pair in seen:
            raise ValueError(f"placements[{i}] 同一对房间只能指定一次方向。")
        seen.add(pair)
        decisions.append(contact_direction(anchor, room, row["side"]))
    return tuple(decisions)


def contacts(candidate, decisions):
    """Measure the realized interfaces a second time from the verified candidate, in request order."""
    boxes = {r["id"]: tuple(map(mm, r["bounds"])) for r in candidate["geometry"]["rooms"]}
    lengths = []
    for lower, upper, axis in decisions:
        a, b = boxes[lower], boxes[upper]
        wall = common(a, b)
        if a[axis + 2] != b[axis] or not wall:
            return None
        lengths.append(wall[3] - wall[2])
    return lengths
