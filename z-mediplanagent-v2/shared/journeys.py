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
