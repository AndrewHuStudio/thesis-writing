"""Both preflight and physical replay use only explicitly authorised doors."""
from collections import deque
from itertools import pairwise

from .inputs import ACTORS, DOORS


def routes(problem, links, entries):
    graphs = {actor: {rid: set() for rid in problem.rooms} for actor in ACTORS}
    for link in links:
        if link["kind"] in DOORS:
            a, b = link["a"], link["b"]
            for actor in link["actors"]:
                graphs[actor][a].add(b)
                graphs[actor][b].add(a)

    def path(actor, start, end, *, indirect=False):
        queue = deque([[start]])
        seen = {start}
        while queue:
            chain = queue.popleft()
            if chain[-1] == end:
                return chain
            for neighbor in sorted(graphs[actor][chain[-1]] - seen):
                if indirect and chain[-1] == start and neighbor == end:
                    continue
                seen.add(neighbor)
                queue.append([*chain, neighbor])
        return []

    journeys = {}
    for jid, trip in problem.journeys.items():
        actor, stops = trip["actor"], trip["stops"]
        ordered = [stops[0]]
        for a, b in pairwise(stops):
            leg = path(actor, a, b)
            if not leg:
                return {}, dict(code="journey_no_door_path", journey=jid, actor=actor, a=a, b=b)
            ordered.extend(leg[1:])
        journeys[jid] = ordered

    for link in problem.links:
        if link["kind"] != "indirect":
            continue
        a, b, actors = link["a"], link["b"], link["actors"]
        predicate = all if actors else any
        valid = predicate(path(actor, a, b, indirect=True) for actor in actors or ACTORS)
        if not valid:
            return {}, dict(code="indirect_no_path", a=a, b=b, actors=actors)

    reached = set()
    for entry in entries:
        for actor in entry["actors"]:
            graph = graphs[actor]
            pending = [entry["room"]]
            visited = set(pending)
            while pending:
                more = graph[pending.pop()] - visited
                visited.update(more)
                pending.extend(more)
            reached.update(visited)
    if missing := problem.rooms.keys() - reached:
        return {}, dict(code="room_without_entry_path", rooms=sorted(missing))
    return journeys, None
