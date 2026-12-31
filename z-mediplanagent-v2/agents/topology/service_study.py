"""Offline service decisions. Only an authorised physical face can become a door."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from itertools import pairwise
import re

from services.geometry.circulation import routes
from services.geometry.fabric import DOOR_WIDTH
from services.geometry.inputs import Problem, require


def _pair(a, b):
    return frozenset((a, b))


def _role(row, problem, carriers):
    k, name = row["id"], row["function"]
    if k in problem.waiting_services:
        return "waiting"
    if any(e["room"] == k for e in problem.entries):
        return "entry"
    if k in carriers:
        return "circulation"
    if re.search("诊室|诊疗室|咨询室", name):
        return "consultation"
    if re.search("接待|分诊|导医", name):
        return "reception"


def unserved_patients(problem, links, shared):
    """Only shared circulation may connect unrelated patient destinations."""
    graph = defaultdict(set)
    for edge in links:
        if "patient" in edge["actors"] and edge["kind"] in ("door", "controlled_door"):
            a, b = edge["a"], edge["b"]
            graph[a].add(b)
            graph[b].add(a)
    seen = {e["room"] for e in problem.entries if "patient" in e["actors"] and e["role"] != "exit"}
    queue = list(seen)
    for key in queue:
        for k in graph[key] - seen:
            seen.add(k)
            if k in shared:
                queue.append(k)
    for hall, targets in problem.waiting_services.items():
        if hall in seen:
            seen.update(graph[hall].intersection(targets))
    return [k for k, r in problem.rooms.items() if "patient" in r.access and k not in seen]


def _quality(problem, links, shared):
    """Do not trade a new detour on one itinerary for a shorter unrelated one."""
    paths, waiting, conflict = routes(problem, links, problem.entries)
    if conflict:
        return None
    # Preserve every entrance's reach over the carrier graph, without using an
    # exam room as a shortcut. A patient door cannot replace the staff access.
    values = []
    for actor in ("patient", "staff"):
        graph = defaultdict(set)
        for edge in links:
            if actor in edge["actors"] and edge["kind"] in ("door", "controlled_door"):
                a, b = edge["a"], edge["b"]
                graph[a].add(b)
                graph[b].add(a)
        for entry in problem.entries:
            if actor not in entry["actors"] or entry["role"] == "exit":
                continue
            visited = {entry["room"]}
            queue = list(visited)
            for key in queue:
                for other in graph[key] - visited:
                    visited.add(other)
                    if other in shared:
                        queue.append(other)
            values.append(-len(visited & shared))
        if actor == "staff":
            values.append(-sum(bool(graph[k] & shared) for k in problem.rooms if k not in shared))
    crossings = 0
    arrivals = {e["id"]: e["room"] for e in problem.entries}
    for jid, path in paths.items():
        spec = problem.journey_routes.get(jid, {})
        requested = []
        if spec.get("entrance"):
            requested = [arrivals[spec["entrance"]], *spec["via"]]
        requested.extend(problem.journeys[jid]["stops"])
        # Match occurrences, not just a set: consultation -> waiting -> consultation
        # uses the first consultation as a corridor, even though it is also a stop.
        pos = 0
        for key in path:
            if pos < len(requested) and key == requested[pos]:
                while pos < len(requested) and key == requested[pos]:
                    pos += 1
            elif key not in shared:
                crossings += 1
        traversed = {_pair(a, b) for a, b in pairwise(path)}
        values.extend((len(path), len(path) - 1 - len(traversed),
                       sum(k in arrivals.values() and k not in requested for k in path[1:-1])))
    for hall, targets in waiting.paths.items():
        for target, path in targets.items():
            # Ordered visits were checked above. Unlisted service pairs still need
            # a route that doesn't use another clinic or waiting area for transit.
            if not waiting.journeys[hall][target]:
                crossings += sum(k not in shared for k in path[1:-1])
            values.append(len(path))
    return crossings + len(unserved_patients(problem, links, shared)), values


def _improves(new, old, *, equivalent=False):
    if new is None:
        return False
    if old is None or new[0] != old[0]:
        return old is None or new[0] < old[0]
    return (equivalent or new != old) and all(a <= b for a, b in zip(new[1], old[1]))


def _reconsider(problem, links, offered, options, shared):
    """Reassign a terminal to another real wall without changing its access policy."""
    score = _quality(problem, links, shared)
    relevant = {k for j in problem.journeys.values() for k in j["stops"]}
    for waiting, targets in problem.waiting_services.items():
        relevant.update([waiting, *targets])
    for edge in offered:
        key = edge["a"]
        if key not in relevant or edge["b"] not in shared:
            continue
        for _, carrier, actors in options[key]:
            if carrier == edge["b"] or not set(edge["actors"]) <= actors:
                continue
            new = dict(edge, b=carrier, reason="按完整行程调整接面")
            score2 = _quality(problem, [new if e is edge else e for e in links], shared)
            if _improves(score2, score):
                edge.update(new)
                score = score2
    return score


@dataclass(frozen=True)
class ServicePlan:
    problem: Problem
    affinities: dict
    movements: dict
    constrained: dict
    preference: dict
    service: frozenset

    def realize(self, brief, intent, carriers, contacts):
        """Select accessible faces, then replay whole itineraries before removing a door."""
        p = self.problem
        org = deepcopy(intent)
        links = org["links"]
        fixed = {_pair(e["a"], e["b"]) for e in links if e["kind"] != "indirect"}
        shared = set(carriers)
        options = defaultdict(list)
        offered = []
        group = dict(p.membership)

        def offer(a, b, actors, reason):
            edge = dict(a=a, b=b, kind="door" if "patient" in actors else "controlled_door",
                        actors=sorted(actors), reason=reason)
            links.append(edge)
            offered.append(edge)

        for a, b, length in contacts:
            pair = _pair(a, b)
            if pair in fixed or length < DOOR_WIDTH:
                continue
            common = p.rooms[a].access & p.rooms[b].access
            requested = self.movements.get(pair, set())
            if a in shared or b in shared:
                actors = common & ({"patient", "staff"} | requested)
                if not actors:
                    continue
                if a in shared and b in shared:
                    offer(a, b, actors, "交通接面，经行程复核")
                else:
                    key, spine = (b, a) if a in shared else (a, b)
                    rank = (bool(requested), pair in self.service,
                            "patient" in actors, group[key] == group[spine],
                            self.preference.get(pair, 0), length)
                    options[key].append((rank, spine, actors))
            elif pair in self.service and "patient" in common:
                offer(a, b, {"patient"}, "候诊服务对象与实际共墙")
            elif requested - {"patient", "staff"}:
                offer(a, b, common & requested - {"patient", "staff"}, "限定主体的受控交接")

        for key in p.rooms:
            if options[key]:
                _, target, actors = max(options[key], key=lambda item: item[0])
                offer(key, target, actors, "按服务对象、权限和可用接面选门")
        # Optional edges can be discarded only when the original obligations still hold.
        quality = _reconsider(p, links, offered, options, shared)
        if quality is not None:
            for edge in sorted(offered, key=lambda e: self.preference.get(_pair(e["a"], e["b"]), 0)):
                if any(k not in shared and sum(k in (l["a"], l["b"]) for l in links) == 1
                       for k in (edge["a"], edge["b"])):
                    continue
                remaining = [e for e in links if e is not edge]
                score = _quality(p, remaining, shared)
                if _improves(score, quality, equivalent=True):
                    links[:] = remaining
                    quality = score
            missing = unserved_patients(p, links, shared)
            if missing:
                raise ValueError("patient_frontage." + ",".join(missing))
            require(not quality[0], "clinical_through_route")
        return org


def service_plan(problem, brief, carriers, *, predictions=(), evidence=()):
    """Combine case support and relative model rank, subordinate to explicit service and access."""
    affinity = {r: defaultdict(float) for r in problem.rooms}
    movements = defaultdict(set)
    constrained = {r: set() for r in problem.rooms}
    service = set()
    blocked = {_pair(e["a"], e["b"]) for e in problem.links if e["kind"] in {"window", "wall"}}
    roles = {r["id"]: _role(r, problem, carriers) for r in brief["rooms"]}
    support = {_pair(row["left"], row["right"]): row["cases"] / row["eligible"]
               for row in evidence if row["eligible"]}
    preference = {}
    order = sorted({row["score"] for row in predictions})
    ranks = {s: i / len(order) for i, s in enumerate(order, 1)}
    for row in predictions:
        a, b = row["a"], row["b"]
        require(a != b and a in affinity and b in affinity, "prediction_identity")
        if problem.rooms[a].access & problem.rooms[b].access and _pair(a, b) not in blocked:
            preference[_pair(a, b)] = ranks[row["score"]]

    def relate(a, b, strength):
        if a != b:
            affinity[a][b] += strength
            affinity[b][a] += strength

    for a, targets in problem.waiting_services.items():
        for b in targets:
            service.add(_pair(a, b))
            relate(a, b, 1)
    entries = {e["id"]: e["room"] for e in problem.entries}
    for jid, trip in problem.journeys.items():
        actor = trip["actor"]
        spec = problem.journey_routes.get(jid, {})
        via = [entries[spec["entrance"]], *spec["via"]] if spec.get("entrance") else []
        allowed = {k for k, r in problem.rooms.items() if actor in r.access} - set(spec.get("avoid", ()))
        for a, b in pairwise([*via, *trip["stops"]]):
            if a == b:
                continue
            movements[_pair(a, b)].add(actor)
            relate(a, b, 1)
            # With only two authorised spaces no intermediate can legally host this actor.
            if allowed == {a, b}:
                constrained[a].add(b)
                constrained[b].add(a)
    keys = list(roles)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            pair = _pair(a, b)
            if pair in blocked or not problem.rooms[a].access & problem.rooms[b].access:
                continue
            if (a in carriers or b in carriers or pair in service or pair in movements):
                prior = support.get(_pair(roles[a], roles[b]), 0)
                value = prior + preference.get(pair, 0)
                if value:
                    preference[pair] = value
                    relate(a, b, value)
    return ServicePlan(problem, affinity, movements, constrained, preference, frozenset(service))
