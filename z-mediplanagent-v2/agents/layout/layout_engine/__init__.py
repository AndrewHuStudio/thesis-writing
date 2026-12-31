"""Layout owns the search. The shared verifier independently replays the result."""
from services.geometry.fabric import DOOR_WIDTH
from services.geometry.inputs import Unsupported, read
from services.geometry.precheck import check_area, organization_conflict
from services.geometry.verification import inspect
from .search import can_descend, search as find_witness

__all__ = ("solve",)


def solve(*, site: dict, brief: dict, topology: dict, decisions=()) -> dict:
    """Negative proofs are scoped to area, the declared door graph, or required box contacts."""
    measurements = {}

    def reject(status, code, owner="Layout", **details):
        conflict = dict(code=code, owner=owner, **details)
        return dict(status=status, candidates=[], conflicts=[conflict], measurements=measurements)

    try:
        problem = read(site, brief, topology)
    except Unsupported as exc:
        return reject("unknown", str(exc), category="representation")
    except ValueError as exc:
        return reject("invalid", str(exc))

    measurements, conflict = check_area(problem)
    if conflict:
        return reject("infeasible", **conflict)
    if not can_descend(len(problem.rooms)):
        return reject("unknown", "room_budget")
    conflict = organization_conflict(problem)
    if conflict:
        return reject("infeasible", **conflict)
    if problem.outdoor:
        return reject("unknown", "outdoor_geometry", category="representation")
    if problem.max_span is not None and problem.max_span <= DOOR_WIDTH + problem.column_size:
        return reject("unknown", "span_opening_conflict", max_span=problem.max_span / 1000,
                      prototype_door_width=DOOR_WIDTH / 1000, column_size=problem.column_size / 1000)

    geometry = find_witness(problem, measurements, decisions=decisions)
    measurements["rejected"] = dict(measurements["rejected"])
    if geometry is None:
        if measurements.get("work_exhausted"):
            return reject("unknown", "room_budget")
        exhausted = measurements["attempts"] >= measurements["attempt_limit"]
        return reject("unknown", "attempt_limit" if exhausted else "no_verified_placement")
    try:
        receipt, values = inspect(problem, geometry)
    except ValueError as exc:
        return reject("unknown", "verification_failed", check=str(exc))
    measurements.update(values)
    candidate = dict(id=receipt["candidate_id"], geometry=geometry, receipt=receipt)
    return dict(status="feasible", candidates=[candidate], conflicts=[], measurements=measurements)
