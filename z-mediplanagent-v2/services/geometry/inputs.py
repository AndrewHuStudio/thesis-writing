"""Validate public JSON once, preserving the entire revision in the digest."""
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from hashlib import sha256
from itertools import pairwise
import json

from .geometry import box_test, contains, inside, simple
from ..documents.spatial_program import derive, group_interfaces
from ..documents.journeys import required_avoidance, scenario_issues

ACTORS = frozenset(("patient", "staff", "clean", "dirty", "specimen", "medicine"))
DOORS = frozenset(("door", "controlled_door"))


class Unsupported(ValueError):
    """A well-formed request beyond this solver's representation."""


def require(condition, path):
    if not condition:
        raise ValueError(path)


def supported(row, fields, path):
    extra = row.keys() - fields
    if extra:
        raise Unsupported(f"{path}.unsupported_field.{min(extra)}")


def digest(data):
    try:
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        require(json.loads(encoded) == data, "json")
    except (RecursionError, OverflowError, TypeError, ValueError) as error:
        raise ValueError("json") from error
    return sha256(encoded).hexdigest()


def number(value, path):
    require(type(value) in (float, int), path)
    if abs(value) > 1e100:
        raise Unsupported(path + ".numeric_range")
    return Fraction(str(value))


def survey_mm(value):
    """Site facts retain the exact decimal coordinates accepted by the JSON boundary."""
    result = number(value, "coordinate") * 1000
    if abs(result) > 10**12:  # Same 10^9 m envelope as the V2 application.
        raise Unsupported("coordinate.range")
    return int(result) if result.denominator == 1 else result


def mm(value):
    """Only generated geometry and the prototype grid must use whole millimetres."""
    result = survey_mm(value)
    if not isinstance(result, int):
        raise Unsupported("submillimetre_coordinate")
    return result


def point(value, *, survey=False):
    require(type(value) is list and len(value) == 2, "point")
    return tuple(map(survey_mm if survey else mm, value))


def ring(value, path):
    require(type(value) is list and len(value) >= 3, path)
    if len(value) > 257:
        raise Unsupported("ring_vertex_budget")
    polygon = tuple(point(p, survey=True) for p in value)
    if polygon[0] == polygon[-1]:
        polygon = polygon[:-1]
    if len(polygon) > 256:
        raise Unsupported("ring_vertex_budget")
    require(len(polygon) >= 3 and simple(polygon), path)
    return polygon


def label(value, path):
    require(isinstance(value, str) and value.strip(), path)
    return value


def records(obj, key, *, empty=False):
    values = obj.get(key)
    require(isinstance(values, list) and (values or empty), key)
    require(all(isinstance(row, dict) for row in values), key)
    return values


def keyed(obj, key, *, empty=False):
    values = records(obj, key, empty=empty)
    result = {label(row.get("id"), key + ".id"): row for row in values}
    require(len(result) == len(values), key + ".duplicate")
    return result


def actors(row, key="actors", *, empty=False):
    items = row.get(key)
    require(isinstance(items, list) and (items or empty), key)
    require(all(isinstance(item, str) and item in ACTORS for item in items), key)
    require(len(set(items)) == len(items), key + ".duplicate")
    return frozenset(items)


@dataclass(frozen=True)
class Room:
    minimum: Fraction
    maximum: Fraction
    access: frozenset[str]
    min_side: int = 0


@dataclass(frozen=True)
class Problem:
    revision: str
    redline: tuple
    buildable: tuple
    rooms: dict[str, Room]
    links: list[dict]
    entries: list[dict]
    journeys: dict[str, dict]
    column_size: int
    max_span: int | None
    outdoor: tuple
    gross_targets: tuple
    journey_routes: dict
    waiting_services: dict
    required_waiting: tuple
    circulation_review: tuple
    outdoor_references: tuple = ()
    membership: tuple = ()

    @cached_property
    def covers_box(self):
        return box_test(self.buildable)


def valid_windows(trip, rooms):
    """The front room is a real stop. The service room is outside this trip."""
    if "windows" not in trip:
        return True
    windows, stops = trip["windows"], trip["stops"]
    if not isinstance(windows, list) or not windows:
        return False
    pairs = set()
    for row in windows:
        if not isinstance(row, dict) or set(row) != {"room", "peer"}:
            return False
        front, back = row["room"], row["peer"]
        if (not isinstance(front, str) or front not in stops or not isinstance(back, str)
                or (rooms is not None and back not in rooms) or back in stops or (front, back) in pairs):
            return False
        pairs.add((front, back))
    return True


def _service_scopes(brief, topology, rooms, journeys, connections, program):
    rules = brief.get("audit", {}).get("requirements", {}).get("hard", ())
    exclusions = required_avoidance(rules, brief["rooms"], journeys)

    def members(row, key):
        items = row[key]
        require(type(items) is list and items and all(type(r) is str and r in rooms for r in items)
                and len(set(items)) == len(items), key)
        return items

    plans = {}
    for i, row in enumerate(records(topology, "journey_routes") if "journey_routes" in topology else ()):
        require({"journey"} < row.keys() <= {"journey", "entrance", "via", "avoid"}, "journey_routes")
        jid = label(row["journey"], "journey")
        require(jid in journeys and jid not in plans, "journey_routes.journey")
        if "entrance" in row:
            require(label(row["entrance"], "entrance") in connections, "journey_routes.entrance")
        require("via" not in row or "entrance" in row, "journey_routes.via")
        if "avoid" in row:
            exclusions.setdefault(jid, set()).update(members(row, "avoid"))
        plans[jid] = dict(index=i, entrance=row.get("entrance"), via=members(row, "via") if "via" in row else [])
    for jid, skipped in exclusions.items():
        plans.setdefault(jid, {})["avoid"] = skipped

    services = {}
    for row in records(topology, "waiting_services") if "waiting_services" in topology else ():
        require(row.keys() == {"room", "serves"}, "waiting_services")
        key = label(row["room"], "waiting_services.room")
        require(key in rooms and key not in services, "waiting_services.room")
        targets = members(row, "serves")
        require(key not in targets, "waiting_services.serves")
        services[key] = targets
    scope = (program or {}).get("circulation", {})
    required = tuple(brief["rooms"][i]["id"] for row in scope.get("waiting", ()) for i in row["room_indices"])
    return plans, services, required, tuple(scope.get("review_sources", ()))


def read(site, brief, topology):
    revision = digest(dict(site=site, brief=brief, topology=topology))
    require(all(type(part) is dict for part in (site, brief, topology)), "input")
    supported(site, {"units", "redline", "buildable", "entrances", "column_grid", "version"}, "site")
    supported(brief, {"rooms", "journeys", "project_version", "draft_version", "version",
                      "basis", "assumptions", "audit", "site_items"}, "brief")
    supported(topology, {"links", "entrances", "project_version", "brief_version", "version",
                         "brief_digest", "strategy", "method", "predictions_version", "reviews", "group_interfaces",
                         "journey_routes", "waiting_services"},
              "topology")
    if "brief_digest" in topology:
        require(topology["brief_digest"] == digest(brief), "topology.brief_digest")
    if "project_version" in topology:
        require(type(topology["project_version"]) is int and type(brief.get("project_version")) is int and
                topology["project_version"] == brief.get("project_version"), "project_version")
    require(site.get("units") == "m", "site.units")
    redline = ring(site.get("redline"), "redline")
    buildable = ring(site.get("buildable"), "buildable")
    require(contains(redline, buildable), "buildable.outside_redline")
    grid = site.get("column_grid", {})
    require(isinstance(grid, dict), "column_grid")
    supported(grid, {"column_size", "max_span"}, "column_grid")
    size = mm(grid.get("column_size", 0.3))
    span = mm(grid["max_span"]) if "max_span" in grid else None
    require(size > 0 and (span is None or span > 0), "column_grid")

    rooms = {}
    for rid, row in keyed(brief, "rooms").items():
        supported(row, {"id", "name", "department", "function", "min_area", "max_area",
                        "access", "positions", "min_side", "group", "observation_places"}, f"rooms.{rid}")
        for field in ("name", "department", "function"):
            label(row.get(field), f"rooms.{rid}.{field}")
        low = number(row.get("min_area"), "min_area") * 1_000_000
        high = number(row.get("max_area"), "max_area") * 1_000_000
        require(0 < low <= high, f"rooms.{rid}.area")
        side = mm(row["min_side"]) if "min_side" in row else 0
        require("min_side" not in row or side > 0, f"rooms.{rid}.min_side")
        rooms[rid] = Room(low, high, actors(row, "access"), side)

    def room(rid, path):
        require(isinstance(rid, str) and rid in rooms, path)
        return rooms[rid]

    journeys = keyed(brief, "journeys", empty=True)
    for jid, trip in journeys.items():
        supported(trip, {"id", "actor", "stops", "scenario_source", "windows"}, f"journeys.{jid}")
        actor = label(trip.get("actor"), f"journeys.{jid}.actor")
        stops = trip.get("stops")
        require(isinstance(stops, list) and len(stops) >= 2 and
                all(a != b for a, b in pairwise(stops)), f"journeys.{jid}.stops")
        for rid in stops:
            require(actor in room(rid, jid).access, f"journeys.{jid}.access")

        require(valid_windows(trip, rooms), f"journeys.{jid}.windows")

    links = records(topology, "links", empty=True)
    seen = set()
    for i, link in enumerate(links):
        path = f"links[{i}]"
        supported(link, {"a", "b", "kind", "actors", "reason"}, path)
        a, b = link.get("a"), link.get("b")
        access = room(a, path).access & room(b, path).access
        require(a != b, path)
        kind = label(link.get("kind"), path + ".kind")
        require(kind in DOORS | {"window", "wall", "indirect"}, path + ".kind")
        label(link.get("reason"), path + ".reason")
        allowed = actors(link, empty=kind not in DOORS)
        require(allowed <= access and (kind not in {"window", "wall"} or not allowed),
                path + ".actors")
        key = (frozenset((a, b)), kind)
        require(key not in seen, path + ".duplicate")
        seen.add(key)

    connections = keyed(site, "entrances")
    bindings = keyed(topology, "entrances")
    require(connections.keys() == bindings.keys(), "entrances.coverage")
    entries = []
    for eid, binding in bindings.items():
        connection = connections[eid]
        supported(connection, {"id", "point", "role"}, f"site.entrances.{eid}")
        supported(binding, {"id", "room", "actors"}, f"topology.entrances.{eid}")
        source = point(connection.get("point"), survey=True)
        require(inside(redline, source), f"entrances.{eid}.point")
        role = label(connection.get("role"), f"entrances.{eid}.role")
        allowed = actors(binding)
        require(role not in ACTORS or role in allowed, f"entrances.{eid}.role")
        require(allowed <= room(binding.get("room"), eid).access, f"entrances.{eid}.actors")
        entries.append(dict(id=eid, room=binding["room"], actors=binding["actors"],
                            role=role, source=source))
    audit = brief.get("audit", {})
    require(type(audit) is dict, "brief.audit")
    program = audit.get("spatial_program")
    if program is not None or "requirements" in audit:
        contract = audit.get("requirements")
        require(type(contract) is dict and type(brief.get("basis")) is dict, "brief.audit")
        expected = derive(contract, brief["basis"], brief["rooms"])
        require(digest(program) == digest(expected), "brief.spatial_program")
    scenarios = (program or {}).get("scenarios", ())
    if scenarios:
        version = brief.get("project_version")
        require(type(version) is int and version > 0 and type(contract.get("version")) is int
                and contract["version"] == version, "scenario_source.version")
    require(not any(scenario_issues(scenarios, journeys.values())), "scenario_source")
    interfaces = group_interfaces(brief, topology)
    require(digest(topology.get("group_interfaces", [])) == digest(interfaces), "topology.group_interfaces")
    outdoor = tuple(program["outdoor"]["spaces"]) if program else ()
    gross = tuple(program["floor"]["gross_targets"]) if program else ()
    scopes = _service_scopes(brief, topology, rooms, journeys, connections, program)
    references = tuple(program["outdoor"]["area_references"]) if program else ()
    membership = tuple((r["id"], (r["department"], r.get("group"))) for r in brief["rooms"])
    return Problem(revision, redline, buildable, rooms, links, entries, journeys, size, span,
                   outdoor, gross, *scopes, references, membership)
