"""Validate optional structured local requirements before they enter the graph."""
from app.commission import review_text
from infrastructure.data import require
from services.geometry.inputs import valid_windows


def validate(extra):
    def label(value):
        require(isinstance(value, str) and review_text(value) == value, "invalid_label")
        return value

    for key, value in extra.items():
        require(isinstance(value, list) and all(isinstance(row, dict) for row in value), "invalid_" + key)
    rooms = set()
    for room in extra.get("requirements", []):
        require(room.keys() == {"id", "name", "min_area", "max_area", "min_side"}, "invalid_room")
        require(label(room["id"]) not in rooms, "duplicate_room")
        rooms.add(room["id"])
        label(room["name"])
        require(all(type(room[k]) in (int, float) and 0 < room[k] < 1e7
                    for k in ("min_area", "max_area", "min_side"))
                and room["min_area"] <= room["max_area"], "invalid_dimensions")
    for row in extra.get("access_rules", []):
        require({"actor", "from", "to"} <= row.keys() <=
                {"actor", "from", "to", "avoid_transit", "entrance"}, "invalid_access_rule")
        for k in ("from", "actor", "entrance"):
            if k in row:
                label(row[k])
        for k in ("to", "avoid_transit"):
            require(isinstance(row.get(k, []), list), "invalid_targets")
            for value in row.get(k, []):
                label(value)
    for row in extra.get("journeys", []):
        require(row.keys() - {"windows"} == {"id", "actor", "stops"} and isinstance(row["stops"], list),
                "invalid_trip")
        for value in [row["id"], row["actor"], *row["stops"]]:
            label(value)
        require(valid_windows(row, rooms or None), "invalid_trip_window")
        for window in row.get("windows", []):
            label(window["peer"])
