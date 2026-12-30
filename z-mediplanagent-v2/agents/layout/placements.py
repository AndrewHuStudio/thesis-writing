"""Resolve a Layout decision to an existing interface in the approved room schedule."""
from core.contracts import Result
from core.schema import array, record
from shared.spatial.geometry import common
from shared.spatial.inputs import mm


INDEX = {"type": "integer", "minimum": 0}
SIDES = ("x_min", "x_max", "y_min", "y_max")
PLACEMENTS = array(record(anchor=INDEX, room=INDEX, side={"type": "string", "enum": list(SIDES)})) | {
    "maxItems": 32,
}


def issue(code="geometry_input", path="placements"):
    return Result(dict(owner="Layout", issues=[dict(path=path, code=code)]), error="invalid_input")


def resolve(problem, placements):
    """Represent one decision as (lower room, higher room, axis), independent of search order."""
    rooms = problem["brief"]["rooms"]
    interfaces = {frozenset((link["a"], link["b"])) for link in problem["topology"]["links"]
                  if link["kind"] != "indirect"}
    seen = set()
    decisions = []
    for i, row in enumerate(placements):
        indices = row["anchor"], row["room"]
        path = f"placements[{i}]"
        if any(type(k) is not int or not 0 <= k < len(rooms) for k in indices):
            return issue("invalid_pair", path)
        anchor, room = (rooms[k]["id"] for k in indices)
        pair = frozenset((anchor, room))
        if anchor == room or pair not in interfaces:
            return issue("invalid_pair", path)
        if pair in seen:
            return issue("duplicate", path)
        seen.add(pair)
        axis, edge = divmod(SIDES.index(row["side"]), 2)
        decisions.append((anchor, room, axis) if edge else (room, anchor, axis))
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
