"""Expand only quantities and per-room specifications submitted by Analyst."""
from collections import Counter

from core.schema import TEXT, VERSION, record

# Bound amplification of a single tool argument. This is not a limit on the
# project or on the number of independently versioned additions to the draft.
MAX_EXPANSION = 256


def batch_schema(room):
    fields = {key: value for key, value in room["properties"].items() if key != "id"}
    return record(**fields, source=TEXT, count=VERSION | {"maximum": MAX_EXPANSION},
                  id_prefix=TEXT | {"pattern": "^[A-Za-z][A-Za-z0-9_-]{0,31}$"},
                  optional=("name", "min_side", "group", "observation_places"))


def _group(row):
    return row["department"], row["function"]


def add_batches(draft, batches):
    """Build ordinary scope and room rows. Do not mutate arguments or prior versions."""
    scope = list(draft["basis"].get("scope", ()))
    declared = {_group(item): item for item in scope}
    rooms = list(draft["rooms"])
    ids = {row["id"] for row in rooms}
    counts = Counter(map(_group, rooms))
    additions = {}
    total = 0
    for i, batch in enumerate(batches):
        path = f"room_batches[{i}]."
        n = batch["count"]
        if type(n) is not int or not 1 <= n <= MAX_EXPANSION - total:
            return [dict(path=path + "count", code="numeric_range")]
        total += n
        key = _group(batch)
        source = batch["source"]
        if source != declared.get(key, additions.get(key, batch))["source"]:
            return [dict(path=path + "source", code="source_function_mismatch")]
        if batch["min_area"] > batch["max_area"]:
            return [dict(path=path + "max_area", code="inverted_area")]
        if len(set(batch["access"])) != len(batch["access"]):
            return [dict(path=path + "access", code="duplicate_access")]

        spec = {k: v for k, v in batch.items() if k not in ("source", "count", "id_prefix", "name")}
        label = batch.get("name", batch["function"])
        prefix = batch["id_prefix"]
        # Keep existing numeric labels separate from the generated ordinal.
        if prefix[-1].isdigit() or prefix.endswith("-"):
            prefix += "_"
        for number in range(1, n + 1):
            rid = f"{prefix}{number:03d}"
            if rid in ids:
                return [dict(path=path + "id_prefix", code="duplicate")]
            ids.add(rid)
            name = label if n == 1 else f"{label}（{number}）"
            rooms.append(dict(spec, id=rid, name=name, access=list(batch["access"])))
        counts[key] += n
        if key in declared:
            target = declared[key]["count"]
            if counts[key] > target:
                return [dict(path=path + "count", code="total_mismatch", difference=counts[key] - target)]
        else:
            additions[key] = dict(department=key[0], function=key[1], source=source, count=counts[key])
    draft["basis"] = dict(draft["basis"], scope=[*scope, *additions.values()])
    draft["rooms"] = rooms
    return []
