"""Check entrance and room reachability without inventing clinical journeys."""
from .circulation import _path
from .inputs import ACTORS, DOORS, actors, keyed, records, require


def _graph(geometry, rooms, actor):
    graph = {rid: [] for rid in rooms}
    for opening in records(geometry, "openings", empty=True):
        if opening["kind"] not in DOORS or actor not in actors(opening):
            continue
        a, b = opening["a"], opening["b"]
        graph[a].append(b)
        graph[b].append(a)
    return graph


def _arrival(entries, graph, actor, start, avoid, requested):
    """An explicit entrance must open into start. Otherwise trace an authorised approach."""
    options = []
    for eid, entry in entries.items():
        if entry.get("role") == "exit" or actor not in actors(entry):
            continue
        if requested is not None and (eid != requested or entry["room"] != start):
            continue
        path = _path(graph, entry["room"], start, avoid - {start})
        if path:
            options.append((len(path), eid, path))
    if options:
        _, eid, path = min(options)
        return eid, path
    return requested, []


def _check_rule(geometry, rooms, entries, rule, index, result):
    require(isinstance(rule, dict) and
            rule.keys() <= {"actor", "from", "to", "avoid_transit", "entrance"}, "access_rule")
    actor, start, targets = rule["actor"], rule["from"], rule["to"]
    avoid = rule.get("avoid_transit", [])
    require(actor in ACTORS and start in rooms, "access_start")
    require(isinstance(targets, list) and targets and isinstance(avoid, list), "access_rooms")
    require(all(rid in rooms for rid in targets + avoid), "access_room_id")
    require("entrance" not in rule or rule["entrance"] in entries, "access_entrance")
    graph = _graph(geometry, rooms, actor)
    excluded = set(avoid) - {start}
    entrance, approach = _arrival(entries, graph, actor, start, excluded, rule.get("entrance"))
    for target in targets:
        item = {"rule": index, "actor": actor, "from": start, "to": target, "entrance": entrance}
        path = _path(graph, start, target, excluded - {target})
        if not approach:
            result["failed"].append(dict(item, code="no_authorized_entrance"))
        elif not path:
            code = "forbidden_transit" if _path(graph, start, target) else "no_authorized_path"
            result["failed"].append(dict(item, code=code))
        else:
            result["passed"].append(item)
            result["paths"].append(dict(item, rooms=approach[:-1] + path))


def check_access(candidate, access_rules):
    """Use physical openings after geometry replay, never assumed adjacency or windows."""
    result = dict(passed=[], failed=[], paths=[])
    try:
        require(isinstance(access_rules, list), "access_rules")
        geometry = candidate["geometry"]
        rooms = keyed(geometry, "rooms")
        entries = keyed(geometry, "entrances")
    except (ValueError, TypeError, KeyError, AttributeError):
        result["failed"].append(dict(code="invalid_access_input"))
        return dict(ok=False, **result)
    for i, rule in enumerate(access_rules):
        try:
            _check_rule(geometry, rooms, entries, rule, i, result)
        except (ValueError, TypeError, KeyError):
            result["failed"].append(dict(rule=i, code="invalid_access_rule_or_door"))
    return dict(ok=not result["failed"], **result)
