"""Bind named uses and ordered route requirements identically at planning and replay."""


def room_uses(hard, rooms):
    joint = {}
    for item in hard:
        if "joint" in item:
            joint.setdefault(item["joint"], set()).add(item["name"])
    return {r["id"]: {r["function"]}.union(joint.get(r["function"], ())) for r in rooms}


def matches(rule, trip, uses):
    if rule["actor"] != trip["actor"]:
        return False
    if "scenario_source" in rule and rule["scenario_source"] != trip.get("scenario_source"):
        return False
    actual = iter(uses[key] for key in trip["stops"])
    return all(any(stop in names for names in actual) for stop in rule["stops"])


def required_avoidance(hard, rooms, journeys):
    rules = [r for r in hard if r["kind"] == "route" and r.get("avoid")]
    if not rules:
        return {}
    uses = room_uses(hard, rooms)
    skipped = {}
    for rule in rules:
        excluded = {key for key, names in uses.items() if names.intersection(rule["avoid"])}
        for jid, trip in journeys.items():
            if matches(rule, trip, uses):
                skipped.setdefault(jid, set()).update(excluded)
    return skipped


def scenario_issues(scenarios, journeys):
    """A row can require multiple branches. Count paths, never renamed copies.

    This checks attribution and actor coverage. It cannot certify clinical
    suitability, clearance, separation or the meaning of a narrative route.
    """
    required = {row["source"]: row for row in scenarios}
    paths = {key: set() for key in required}
    for i, trip in enumerate(journeys):
        if "scenario_source" not in trip:
            continue
        key = trip["scenario_source"]
        if type(key) is not int or key not in required or trip["actor"] not in required[key]["actors"]:
            yield dict(path=f"journeys[{i}].scenario_source", code="unavailable_station")
            continue
        paths[key].add((trip["actor"], tuple(trip["stops"])))
    for i, (key, row) in enumerate(required.items()):
        if len(paths[key]) < row["count"] or set(row["actors"]) != {actor for actor, _ in paths[key]}:
            yield dict(path=f"journeys[{i}].scenario_source", code="missing")
