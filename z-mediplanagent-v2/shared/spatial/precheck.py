"""Necessary conditions only. No placement, search budget or design changes."""
from fractions import Fraction

from .circulation import routes
from .geometry import twice_area
from .inputs import Problem


def check_area(problem: Problem):
    """Compare exact areas before converting measurements to square metres."""
    area = Fraction(abs(twice_area(problem.buildable)), 2)
    minimum = sum(room.minimum for room in problem.rooms.values())
    measurements = dict(buildable_area=float(area / 1_000_000), minimum_area=float(minimum / 1_000_000))
    if minimum > area:
        return measurements, dict(code="minimum_exceeds_buildable", owner="Analyst",
                                  rooms=sorted(problem.rooms))
    return measurements, None


def conflicting_contacts(links):
    """Find four boxes that would each need a wall segment with all three others.

    Pairwise contact gives intersecting closed intervals on both axes, so all
    four boxes share a point. Disjoint interiors require a different quadrant
    per box there. Opposite quadrants meet only at that point, not along a wall.
    This proof applies only to the verifier's single axis-aligned box per room.
    """
    later = {}
    for link in links:
        if link["kind"] != "indirect":
            a, b = sorted((link["a"], link["b"]))
            later.setdefault(a, set()).add(b)
    for a in sorted(later):
        for b in sorted(later[a]):
            both = later[a].intersection(later.get(b, ()))
            for c in sorted(both):
                last = both.intersection(later.get(c, ()))
                if last:
                    return [a, b, c, min(last)]
    return None


def check_organization_graph(problem: Problem, *, single_box=True):
    """Compare options and validate a publication against the same necessary conditions."""
    journeys, waiting, conflict = routes(problem, problem.links, problem.entries)
    if conflict:
        return {}, None, dict(owner="Topology", **conflict, scope="declared_doors")
    rooms = conflicting_contacts(problem.links) if single_box else None
    if rooms:
        return {}, None, dict(code="rectangle_contact_conflict", owner="Topology",
                              rooms=rooms, scope="single_axis_aligned_box")
    return journeys, waiting, None


def organization_conflict(problem: Problem, *, single_box=True):
    _, _, conflict = check_organization_graph(problem, single_box=single_box)
    return conflict
