"""Use only authorised passages, at both publication and physical replay."""
from collections import deque
from dataclasses import dataclass
from itertools import pairwise

from .inputs import ACTORS, DOORS


def _path(graph, start, end, avoid=(), *, indirect=False):
    if start in avoid or end in avoid:
        return []
    queue = deque([start])
    parent = {start: None}
    while queue:
        room = queue.popleft()
        if room == end:
            path = []
            while room is not None:
                path.append(room)
                room = parent[room]
            return path[::-1]
        for neighbor in graph[room]:
            if neighbor in parent or neighbor in avoid:
                continue
            if indirect and room == start and neighbor == end:
                continue
            parent[neighbor] = room
            queue.append(neighbor)
    return []


def _journey(problem, graphs, by_entry, jid, trip):
    actor, stops = trip["actor"], trip["stops"]
    graph = graphs[actor]
    rule = problem.journey_routes.get(jid, {})
    avoid = set(rule.get("avoid", ()))
    avoid.update(row["peer"] for row in trip.get("windows", ()))
    prefix = f"journey_routes[{rule['index']}]" if "index" in rule else None

    def issue(code, field, a, b):
        affected = list(dict.fromkeys([a, b, *(r for r in problem.rooms if r in avoid)]))
        return [], dict(code=code, actor=actor, journey=jid, rooms=affected, path=field)

    approach = []
    if rule.get("entrance"):
        entry = by_entry[rule["entrance"]]
        if entry["role"] == "exit" or actor not in entry["actors"]:
            return issue("arrival_not_authorized", prefix + ".entrance", entry["room"], stops[0])
        approach = [entry["room"], *rule["via"]]

    ordered, offsets = [], []
    for i, (a, b) in enumerate(pairwise([*approach, *stops])):
        leg = _path(graph, a, b, avoid)
        if not leg:
            if i < len(approach):
                field = ".via" if rule["via"] else ".entrance"
                return issue("arrival_no_path", prefix + field, a, b)
            if avoid and _path(graph, a, b):
                field = prefix + ".avoid" if prefix else "links"
                return issue("journey_avoidance", field, a, b)
            return [], dict(code="journey_no_door_path", journey=jid, actor=actor, a=a, b=b)
        if i >= len(approach):
            offsets.append(max(0, len(ordered) - 1))
        ordered.extend(leg[1:] if ordered else leg)
    offsets.append(len(ordered) - 1)
    return (ordered, offsets), None


@dataclass(frozen=True)
class WaitingEvidence:
    paths: dict
    journeys: dict


def _waiting(problem, graph, journeys, offsets, entries):
    public_doors = {e["room"] for e in entries if "patient" in e["actors"]}
    missing = [r for r in problem.required_waiting if r not in problem.waiting_services]
    if missing:
        return None, dict(code="waiting_service_missing", rooms=missing,
                          path="waiting_services", actor="patient")
    paths, sources = {}, {}
    for i, (room, targets) in enumerate(problem.waiting_services.items()):
        by_target = {target: [] for target in targets}
        legs = {}
        for jid, trip in problem.journeys.items():
            stops = trip["stops"]
            if trip["actor"] != "patient" or room not in stops[:-1]:
                continue
            start = stops.index(room)
            following = stops[start+1:]
            served = by_target.keys() & set(following)
            if not served:
                # The verified trip is leaving a served room via the waiting area for
                # a public doorway. Do not count the return leg as a new appointment.
                if (start > 0 and stops[start - 1] in by_target and len(following) == 1
                        and following[0] in public_doors):
                    continue
                return None, dict(code="waiting_service_mismatch", rooms=[room, *following],
                                  journey=jid, path=f"waiting_services[{i}].serves", actor="patient")
            # Keep every journey reference. The first matching trip supplies the displayed
            # segment, including its own exclusions and intermediate clinical stops.
            for target in served:
                by_target[target].append(jid)
                if target not in legs:
                    end = stops.index(target, start+1)
                    legs[target] = journeys[jid][offsets[jid][start]:offsets[jid][end]+1]
        for target in targets:
            if target not in legs:
                legs[target] = _path(graph, room, target)
            if not legs[target]:
                return None, dict(code="waiting_service_no_path", rooms=[room, target],
                                  path=f"waiting_services[{i}].serves", actor="patient")
        paths[room], sources[room] = legs, by_target
    return WaitingEvidence(paths, sources), None


def routes(problem, links, entries):
    graphs = {actor: {rid: set() for rid in problem.rooms} for actor in ACTORS}
    for link in links:
        if link["kind"] in DOORS:
            a, b = link["a"], link["b"]
            for actor in link["actors"]:
                graphs[actor][a].add(b)
                graphs[actor][b].add(a)
    # Equal-length alternatives follow the room schedule, independent of identifier spelling.
    rank = {rid: i for i, rid in enumerate(problem.rooms)}
    graphs = {actor: {r: sorted(neighbors, key=rank.get) for r, neighbors in graph.items()}
              for actor, graph in graphs.items()}
    by_entry = {e["id"]: e for e in entries}
    windows = {frozenset((e["a"], e["b"])) for e in links if e["kind"] == "window" and not e["actors"]}
    doors = {frozenset((e["a"], e["b"])) for e in links if e["kind"] in DOORS}
    journeys, offsets = {}, {}
    for jid, trip in problem.journeys.items():
        for row in trip.get("windows", ()):
            pair = frozenset((row["room"], row["peer"]))
            if pair not in windows or pair in doors:
                return {}, None, dict(code="journey_window_missing" if pair not in windows else "journey_window_as_door",
                                      journey=jid, actor=trip["actor"], rooms=[row["room"], row["peer"]])
        trace, conflict = _journey(problem, graphs, by_entry, jid, trip)
        if conflict:
            return {}, None, conflict
        journeys[jid], offsets[jid] = trace

    waiting, conflict = _waiting(problem, graphs["patient"], journeys, offsets, entries)
    if conflict:
        return {}, None, conflict

    for link in problem.links:
        if link["kind"] != "indirect":
            continue
        a, b, actors = link["a"], link["b"], link["actors"]
        predicate = all if actors else any
        if not predicate(_path(graphs[actor], a, b, indirect=True) for actor in actors or ACTORS):
            return {}, None, dict(code="indirect_no_path", a=a, b=b, actors=actors)

    # Reachability from several doors of one actor needs only one traversal.
    reached = set()
    for actor, graph in graphs.items():
        visited = {e["room"] for e in entries if e["role"] != "exit" and actor in e["actors"]}
        pending = list(visited)
        while pending:
            for room in graph[pending.pop()]:
                if room not in visited:
                    pending.append(room)
                    visited.add(room)
        reached.update(visited)
    if missing := problem.rooms.keys() - reached:
        return {}, None, dict(code="room_without_entry_path", rooms=sorted(missing))
    return journeys, waiting, None
