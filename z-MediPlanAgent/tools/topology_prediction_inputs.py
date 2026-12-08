"""Project a versioned formal brief to prediction instances before publication."""

from core.tools import ToolError, object_schema
from tools.design_brief import IDENTIFIER, by_id, entries
from tools.space_instances import expand_instances
from tools.spatial_topology import check_nodes
from tools.topology_semantics import FIELDS, SEMANTICS, TAXONOMY_VERSION


ROOM_SEMANTICS = entries(object_schema(room_id=IDENTIFIER, semantics=SEMANTICS)) | {"maxItems": 1024}


def brief_prediction_inputs(brief, assignments, previous=None):
    rooms, groups = by_id(brief["rooms"]), by_id(brief["groups"])
    semantic_by_room = {row["room_id"]: row["semantics"] for row in assignments}
    if len(semantic_by_room) != len(assignments) or semantic_by_room.keys() - rooms.keys():
        raise ToolError("invalid_prediction_input", "Provide at most one classification for each formal room ID")
    nodes = {key: {"id": key, "room_id": key, "name": room["name"], "group_id": room["group_id"],
                   "quantity": room["count"]["value"],
                   "semantics": semantic_by_room.get(key, dict.fromkeys(FIELDS, "unknown"))}
             for key, room in rooms.items()}
    occupied = {room["group_id"] for room in rooms.values()}
    check_nodes(nodes, {key: groups[key] for key in occupied}, rooms)
    allocation = expand_instances(list(nodes.values()), previous or {})
    return allocation | {"nodes": list(nodes.values()), "relations": [], "taxonomy_version": TAXONOMY_VERSION}
