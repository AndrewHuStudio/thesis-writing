"""Stateless V2 floor geometry. solve proposes a witness, verify replays it."""
from fractions import Fraction

from .circulation import routes
from .fabric import DOOR_WIDTH
from .geometry import twice_area
from .inputs import Unsupported, digest, read, require
from .search import search as find_witness
from .verification import inspect

__all__ = ("solve", "verify")


def solve(*, site: dict, brief: dict, topology: dict) -> dict:
    """A negative proof is scoped to this area's lower bound or this exact door graph."""
    measurements = {}

    def reject(status, code, owner="Layout", **details):
        conflict = dict(code=code, owner=owner, **details)
        return dict(status=status, candidates=[], conflicts=[conflict], measurements=measurements)

    try:
        problem = read(site, brief, topology)
    except Unsupported as exc:
        return reject("unknown", str(exc))
    except ValueError as exc:
        return reject("invalid", str(exc))

    area = Fraction(abs(twice_area(problem.buildable)), 2)
    minimum = sum(room.minimum for room in problem.rooms.values())
    measurements.update(buildable_area=float(area / 1_000_000), minimum_area=float(minimum / 1_000_000))
    if minimum > area:
        return reject("infeasible", "minimum_exceeds_buildable", "Analyst", rooms=sorted(problem.rooms))
    if len(problem.rooms) > 100:
        return reject("unknown", "room_budget")
    _, conflict = routes(problem, problem.links, problem.entries)
    if conflict:
        return reject("infeasible", owner="Topology", **conflict, scope="declared_doors")
    if problem.max_span is not None and problem.max_span <= DOOR_WIDTH + problem.column_size:
        return reject("unknown", "span_opening_conflict", max_span=problem.max_span / 1000,
                      prototype_door_width=DOOR_WIDTH / 1000, column_size=problem.column_size / 1000)

    geometry = find_witness(problem, measurements)
    measurements["rejected"] = dict(measurements["rejected"])
    if geometry is None:
        exhausted = measurements["attempts"] >= measurements["attempt_limit"]
        return reject("unknown", "attempt_limit" if exhausted else "no_verified_placement")
    try:
        receipt, values = inspect(problem, geometry)
    except ValueError as exc:
        return reject("unknown", "verification_failed", check=str(exc))
    measurements.update(values)
    candidate = dict(id=receipt["candidate_id"], geometry=geometry, receipt=receipt)
    return dict(status="feasible", candidates=[candidate], conflicts=[], measurements=measurements)


def verify(*, candidate: dict, site: dict, brief: dict, topology: dict) -> dict:
    """Return a fresh receipt, raising ValueError for stale or modified witnesses."""
    require(isinstance(candidate, dict) and set(candidate) == {"id", "geometry", "receipt"}, "candidate")
    problem = read(site, brief, topology)
    receipt, _ = inspect(problem, candidate["geometry"])
    require(candidate["id"] == receipt["candidate_id"], "candidate_id")
    require(digest(candidate["receipt"]) == digest(receipt), "receipt")
    return receipt
