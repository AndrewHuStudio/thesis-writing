"""Check adopted service obligations independently of the trips a designer chose to list."""
import re

from infrastructure.data import fingerprint
from .access import _graph
from .inputs import DOORS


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

    for target, actors in rooms.items():
        for actor in actors:
            if target not in reachable[actor] and (target, actor) not in required:
                warnings.append(dict(code="unreachable_access", target=target, actor=actor))
    # Text can flag a mismatch for the designer, never establish a mandatory opening.
    for link in topology["links"]:
        if link["kind"] in DOORS and _describes_window(link["reason"]):
            warnings.append(dict(code="window_as_door", target=link["a"], peer=link["b"]))
    return dict(errors=errors, warnings=warnings)
