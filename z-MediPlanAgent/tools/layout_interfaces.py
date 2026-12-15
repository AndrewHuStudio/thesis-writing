"""Design service counters separately from openings on the measured common wall."""

from shapely import LineString

from core.artifacts import Artifact, validate_value
from core.tools import ToolError, object_schema
from tools.design_brief import entries, IDENTIFIER
from tools.layout_contract import INSTANCE_ID, ORIGIN, row_index
from tools.layout_network.portals import segment, straight

INTERFACE = object_schema(
    id=IDENTIFIER,
    from_id=INSTANCE_ID,
    to_id=INSTANCE_ID,
    origin=ORIGIN,
    kind={"enum": ["service", "open_passage", "adjacent", "no_direct_access"]},
)
REQUEST = Artifact(entries(INTERFACE))
TRANSIT = Artifact(entries(INSTANCE_ID) | {"uniqueItems": True})


def service_segment(wall, reserved):
    for edge in straight(wall):
        if edge.length < 1:
            continue
        for center in (edge.length / 2, 0.5, edge.length - 0.5):
            proposed = segment(edge, center, 0.9)
            if all(LineString(proposed).distance(other) >= 0.05 - 1e-6 for other in reserved):
                return proposed
    return None


def interfaces(project, rooms, report):
    requested = project.get("layout_interfaces", [])
    blocked = project.get("prohibited_transit", [])
    validate_value("layout_interfaces", REQUEST, requested, lambda _: {})
    validate_value("prohibited_transit", TRANSIT, blocked, lambda _: {})
    if missing := set(blocked) - rooms.keys():
        raise ToolError(
            "unknown_prohibited_transit", "Use active space IDs", affected_entities=sorted(missing)
        )
    results = []
    reserved = [LineString(row["segment_m"]) for row in report["openings"]]
    for request in row_index(requested, "Interface").values():
        a, b = request["from_id"], request["to_id"]
        if a == b or {a, b} - rooms.keys():
            raise ToolError(
                "invalid_interface", "Use two different active instances", affected_entities=[a, b]
            )
        wall = rooms[a].boundary.intersection(rooms[b].boundary)
        access = [
            row
            for row in report["openings"]
            if row["status"] == "valid" and {row["from_id"], row["to_id"]} == {a, b}
        ]
        kind = request["kind"]
        record = request | {"shared_m": wall.length}
        if kind == "service":
            trial = service_segment(wall, reserved)
            valid = False
            if trial:
                line = LineString(trial)
                valid = (
                    wall.covers(line)
                    and abs(line.length - 0.9) < 1e-6
                    and all(line.distance(other) >= 0.05 - 1e-6 for other in reserved)
                )
                record["segment"] = trial
                reserved.append(line)
        elif kind == "open_passage":
            valid = bool(access)
            if access:
                record.update(opening_id=access[0]["id"], segment=access[0]["segment_m"])
        elif kind == "adjacent":
            valid = wall.length > 1e-6
        else:
            valid = not access
        if request["origin"]["kind"] == "test_assumption":
            valid = False
        results.append(record | {"status": "passed" if valid else "failed"})
    return results, set(blocked)
