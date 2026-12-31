"""Check adopted service obligations independently of the trips a designer chose to list."""
from itertools import pairwise
import re

from infrastructure.data import fingerprint
from .access import _graph
from .circulation import routes
from .inputs import DOORS, read


def _reachable(actor, rooms, openings, entrances, roles):
    graph = _graph({"openings": openings}, rooms, actor)
    # A permission to use a room is not itself an entrance or a door.
    seen = {entry["room"] for entry in entrances
            if entry["id"] in roles and roles[entry["id"]] != "exit" and entry.get("role") != "exit"
            and actor in entry["actors"] and actor in rooms[entry["room"]]}
    pending = list(seen)
    while pending:
        for other in graph[pending.pop()]:
            if other not in seen and actor in rooms[other]:
                seen.add(other)
                pending.append(other)
    return seen


def _describes_window(reason):
    # Only the opening described in the leading clause. Other clauses may discuss nearby counters.
    clause = re.split(r"[，,。；;：:]", reason, maxsplit=1)[0].strip()
    if re.search(r"另设|避开|远离|不作|不用|不设|并非|不是|不得|禁止", clause):
        return False
    return bool(re.search(r"(?:窗口|传递窗|传物窗)(?:作|用|供|为|即|允许|可供|可达|通行|$)", clause))


def _service_routes(state, topology, geometry):
    """Compare authorized route traces, without assuming simultaneous use or distinct doors."""
    trips = {trip["id"]: trip["actor"] for trip in state["brief"].get("journeys", [])}
    supply = {"clean", "medicine"}
    actors = set(trips.values())
    if not actors & (supply | {"dirty"}):
        return []
    problem = read(state["site"], state["brief"], topology)
    openings = geometry["openings"] if geometry is not None else problem.links
    entries = geometry["entrances"] if geometry is not None else problem.entries
    paths, _, conflict = routes(problem, openings, entries)
    if conflict:
        return []  # The route validator reports the blocking problem first.
    fixed = state.get("journeys") == state["brief"]["journeys"]
    source = "commission" if fixed else "brief"
    warnings = []
    visits, interiors, legs = {}, set(), {}
    for jid, path in paths.items():
        if trips[jid] not in supply | {"dirty"}:
            continue
        # A planned return may serve a purpose. Flag only a reversal introduced by routing.
        stops = problem.journeys[jid]["stops"]
        rule = problem.journey_routes.get(jid, {})
        if rule.get("entrance"):
            start = next(e["room"] for e in entries if e["id"] == rule["entrance"])
            stops = [start, *rule["via"], *stops]
        # Each leg ends on its first visit to the requested stop. A via and
        # the first stop can name the same room, sharing one path position.
        planned = set()
        position = 0
        for stop in stops:
            position = path.index(stop, position)
            planned.add(position)
        for i, (a, b, c) in enumerate(zip(path, path[1:], path[2:])):
            if a == c and not {i, i + 1, i + 2} <= planned:
                warnings.append(dict(code="service_backtrack", sequence_source=source,
                                     journey=jid, actor=trips[jid], rooms=[a, b, c],
                                     review="相邻站点间的实际通路产生折返。核查站序来源、穿行空间及分流。"))
                break
        for room in path:
            visits.setdefault(room, set()).add(jid)
        interiors.update(path[1:-1])
        for pair in pairwise(path):
            legs.setdefault(tuple(sorted(pair)), set()).add(jid)

    def shared(ids):
        flows = {trips[jid] for jid in ids}
        return "dirty" in flows and bool(flows & supply)

    rooms = sorted(room for room in interiors if shared(visits[room]))
    pairs = sorted(pair for pair, ids in legs.items() if shared(ids))
    if not rooms and not pairs:
        return warnings
    involved = set().union(*(visits[k] for k in rooms), *(legs[k] for k in pairs))
    note = ("按委托固定站序核查可调整的实际路径。" if fixed else
            "站序来自 Analyst 房表，需对照委托原句，可退修组织或站序。")
    shared_issue = dict(
        code="shared_supply_waste", sequence_source=source, rooms=rooms[:8], pairs=[list(p) for p in pairs[:8]],
        journeys=sorted(involved)[:12], counts=dict(rooms=len(rooms), pairs=len(pairs), journeys=len(involved)),
        review=note + "洁物或药品与污物路径共用中间空间或相邻房间对。核查隔离和时序，未判定实际交叉。")
    return [shared_issue, *warnings]


def assess(state, topology, *, geometry=None):
    """Use proposed links at publication and independently replayed openings at Lead review."""
    brief = state["brief"]
    current = fingerprint(brief)
    rooms = {row["id"]: row["access"] for row in brief["rooms"]}
    roles = {row["id"]: row["role"] for row in state["site"]["entrances"]}
    openings = topology["links"] if geometry is None else geometry["openings"]
    entrances = (topology if geometry is None else geometry)["entrances"]
    reachable = {actor: _reachable(actor, rooms, openings, entrances, roles)
                 for actor in {a for group in rooms.values() for a in group}}
    windows = {frozenset((row["a"], row["b"])) for row in openings
               if row["kind"] == "window" and not row["actors"]}
    doors = {frozenset((row["a"], row["b"])) for row in openings if row["kind"] in DOORS}

    errors, warnings = [], []
    required = set()
    for row in state.get("decisions") or []:
        if row.get("status") != "adopt" or row.get("brief_digest") != current:
            continue
        effect, target = row.get("effect"), row.get("target")
        issue = dict(code=effect, target=target)
        if row.get("id"):
            issue["decision"] = row["id"]
        if effect == "required_access":
            actor = row.get("actor")
            required.add((target, actor))
            if target not in reachable.get(actor, ()):
                errors.append(dict(issue, actor=actor))
        elif effect == "service_window":
            peer = row.get("peer")
            pair = frozenset((target, peer))
            if pair not in windows or pair in doors:
                errors.append(dict(issue, peer=peer))

    warnings.extend(_service_routes(state, topology, geometry))
    for target, actors in rooms.items():
        for actor in actors:
            if target not in reachable[actor] and (target, actor) not in required:
                warnings.append(dict(code="unreachable_access", target=target, actor=actor))
    # Text can flag a mismatch for the designer, never establish a mandatory opening.
    for link in topology["links"]:
        if link["kind"] in DOORS and _describes_window(link["reason"]):
            warnings.append(dict(code="window_as_door", target=link["a"], peer=link["b"]))
    return dict(errors=errors, warnings=warnings)
